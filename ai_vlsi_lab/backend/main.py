"""Main FastAPI REST API for AI VLSI LAB — Real-Time AI RTL Debugging & FPGA Platform."""

from __future__ import annotations

import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from agent.config import validate_workspace_path
from backend.agent_client import LocalAgentClient
from backend.ai_agent import UniversalVlsiAgent, _snapshot_from_project, parse_iverilog_markers
from backend.hdl_analyzer import validate_testbench_against_rtl
from backend.ai_service import (
    AIDebugInput,
    RealLLMDebugService,
    compute_code_diff,
    extract_expected_output_hint,
    format_module_interface,
    get_public_ai_status,
    save_ai_settings,
    test_ai_connection,
)
from backend.database import VLSIDatabase
from src.debug_assistant import DebugAssistant, RuleBasedDebugBackend
from src.fpga_boards import BOARD_IDENTIFICATION_GUIDE, get_board_map, get_fpga_boards, validate_fpga_part
from src.fpga_debugger import diagnose_vivado_run
from src.fpga_models import (
    BoardPinSpec,
    FPGABoard,
    ImplementationStage,
    PowerMetrics,
    StageStatus,
    TimingMetrics,
    UtilizationMetrics,
    VivadoRunResult,
)
from src.models import CompileResult, DebugContext, SimulationResult
from src.samples import get_sample_map, get_sample_projects
from src.vcd_parser import parse_vcd
from src.verifier import evaluate_verification
from src.verilog_runner import sanitize_verilog_filename
from src.vivado_reports import explain_implementation_results_for_beginners
from src.xdc_manager import (
    auto_assign_board_pins,
    extract_module_names,
    extract_rtl_ports,
    flatten_scalar_ports,
    generate_starter_xdc,
    validate_xdc,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
WORKSPACES_ROOT = PROJECT_ROOT / "workspaces"

app = FastAPI(title="AI VLSI LAB API", version="3.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

db = VLSIDatabase()
agent_client = LocalAgentClient()
real_ai_service = RealLLMDebugService()
universal_agent = UniversalVlsiAgent(db=db, agent_client=agent_client, workspaces_root=WORKSPACES_ROOT)

_parse_iverilog_markers = parse_iverilog_markers


def _project_extra_rtl(proj: Dict[str, Any]) -> List[List[str]]:
    return [
        [ef["filename"], ef["code"]]
        for ef in (proj.get("extra_files") or [])
        if isinstance(ef, dict) and ef.get("role", "rtl") == "rtl" and ef.get("filename") and (ef.get("code") or "").strip()
    ]


def _sync_isolated_workspace(proj: Dict[str, Any], log_line: Optional[str] = None) -> Path:
    """Save sanitized RTL, extra module files & TB files into an isolated per-project directory and append logs."""
    ws_dir = (WORKSPACES_ROOT / f"project_{proj['id']}").resolve()
    ws_dir.mkdir(parents=True, exist_ok=True)
    (ws_dir / "logs").mkdir(exist_ok=True)

    rtl_name = sanitize_verilog_filename(proj.get("rtl_filename") or "design.v", default="design.v")
    tb_name = sanitize_verilog_filename(proj.get("tb_filename") or "testbench.v", default="testbench.v")
    (ws_dir / rtl_name).write_text(proj.get("rtl_code") or "", encoding="utf-8")
    for ef in proj.get("extra_files") or []:
        if isinstance(ef, dict) and ef.get("filename"):
            fname = sanitize_verilog_filename(ef["filename"], default="module.v")
            (ws_dir / fname).write_text(ef.get("code") or "", encoding="utf-8")
    if (proj.get("tb_code") or "").strip():
        (ws_dir / tb_name).write_text(proj.get("tb_code") or "", encoding="utf-8")

    if log_line:
        ts = datetime.now(timezone.utc).isoformat()
        with (ws_dir / "logs" / "eda.log").open("a", encoding="utf-8") as fh:
            fh.write(f"[{ts}] {log_line}\n")
    return ws_dir


def _explain_verilog_code(rtl_code: str, rtl_filename: str) -> Dict[str, Any]:
    modules = extract_module_names(rtl_code)
    top = modules[0] if modules else "Unknown"
    ports = extract_rtl_ports(rtl_code, top_module=top) if modules else []
    always_blocks = len(re.findall(r"\balways\b", rtl_code))
    assign_stmts = len(re.findall(r"\bassign\b", rtl_code))
    has_clock = bool(re.search(r"@\s*\(\s*(?:posedge|negedge)\b", rtl_code))
    has_nonblocking = "<=" in rtl_code

    notes: List[str] = []
    if modules:
        notes.append(f"Defines module(s): {', '.join(f'`{m}`' for m in modules)}.")
    else:
        notes.append("No complete `module ... endmodule` header detected yet.")
    if ports:
        in_ports = [f"{p.name} ({p.width}-bit)" for p in ports if p.direction == "input"]
        out_ports = [f"{p.name} ({p.width}-bit)" for p in ports if p.direction == "output"]
        notes.append(f"Inputs: {', '.join(in_ports) or 'None'} | Outputs: {', '.join(out_ports) or 'None'}.")
    if has_clock:
        notes.append(
            f"Sequential logic detected (`always @(posedge/negedge ...)` across {always_blocks} block(s)); "
            + ("uses non-blocking `<=` assignments." if has_nonblocking else "check if non-blocking `<=` is needed.")
        )
    elif assign_stmts > 0 or always_blocks > 0:
        notes.append(
            f"Combinational logic detected ({assign_stmts} continuous `assign` statement(s), {always_blocks} `always` block(s))."
        )
    return {
        "rtl_filename": rtl_filename,
        "modules": modules,
        "ports": [{"name": p.name, "direction": p.direction, "width": p.width} for p in ports],
        "logic_type": "Sequential" if has_clock else "Combinational",
        "explanation_points": notes,
    }


def _run_sim_for_project(proj: Dict[str, Any]) -> Dict[str, Any]:
    _sync_isolated_workspace(proj, log_line="Starting real iverilog + vvp simulation")
    extras = _project_extra_rtl(proj)
    sim_raw = agent_client.simulate(
        proj["rtl_code"],
        proj["tb_code"],
        proj["rtl_filename"],
        proj["tb_filename"],
        extra_rtl_files=extras,
    )
    comp_raw = sim_raw["compile_result"]
    comp_obj = CompileResult(
        success=comp_raw["success"],
        return_code=comp_raw["return_code"],
        stdout=comp_raw["stdout"],
        stderr=comp_raw["stderr"],
        duration_ms=comp_raw["duration_ms"],
        warnings=comp_raw.get("warnings", []),
        toolchain_missing=comp_raw.get("toolchain_missing", False),
        safety_blocked=comp_raw.get("safety_blocked", False),
    )
    sim_obj = SimulationResult(
        success=sim_raw["success"],
        compile_result=comp_obj,
        return_code=sim_raw["return_code"],
        stdout=sim_raw["stdout"],
        stderr=sim_raw["stderr"],
        duration_ms=sim_raw["duration_ms"],
        timed_out=sim_raw.get("timed_out", False),
        vcd_content=sim_raw.get("vcd_content"),
    )
    ver = evaluate_verification(comp_obj, sim_obj)
    saved_run = db.record_simulation_run(
        project_id=proj["id"],
        compile_passed=comp_obj.success,
        sim_passed=sim_obj.success,
        verification_status=ver.status.value,
        passed_count=ver.passed_count,
        failed_count=ver.failed_count,
        stdout=sim_obj.stdout,
        stderr=sim_obj.stderr or comp_obj.stderr,
        vcd_content=sim_obj.vcd_content,
        duration_ms=sim_obj.duration_ms,
    )
    markers = parse_iverilog_markers(
        comp_obj.stderr,
        proj["rtl_filename"],
        proj["tb_filename"],
        extra_filenames=[e[0] for e in extras],
    )
    parsed_vcd = parse_vcd(sim_obj.vcd_content) if sim_obj.vcd_content else None
    _sync_isolated_workspace(
        proj,
        log_line=f"Simulation finished: compile={comp_obj.success}, verification={ver.status.value} ({ver.passed_count}/{ver.total_checks})",
    )
    dbg = DebugAssistant(RuleBasedDebugBackend()).analyze(
        DebugContext(
            rtl_code=proj["rtl_code"],
            rtl_filename=proj["rtl_filename"],
            tb_code=proj["tb_code"],
            tb_filename=proj["tb_filename"],
            compile_result=comp_obj,
            simulation_result=sim_obj,
            verification_result=ver,
        )
    )
    return {
        "run": saved_run,
        "compile": comp_raw,
        "markers": markers,
        "verification": {
            "status": ver.status.value,
            "compile_passed": ver.compile_passed,
            "simulation_ran": ver.simulation_ran,
            "functional_verified": ver.functional_verified,
            "passed_count": ver.passed_count,
            "failed_count": ver.failed_count,
            "total_checks": ver.total_checks,
            "details": ver.details,
            "case_results": [c.__dict__ for c in ver.case_results],
        },
        "vcd": {
            "available": bool(parsed_vcd and parsed_vcd.signals),
            "timescale": parsed_vcd.timescale if parsed_vcd else "",
            "signals": parsed_vcd.signals if parsed_vcd else [],
            "rows": parsed_vcd.rows if parsed_vcd else [],
        },
        "debug_report": {
            "summary": dbg.summary,
            "verification_disclaimer": dbg.verification_disclaimer,
            "is_verified_pass": dbg.is_verified_pass,
            "suggested_rtl": dbg.suggested_rtl,
            "suggested_tb": dbg.suggested_tb,
            "findings": [f.__dict__ for f in dbg.findings],
        },
    }


class ProjectCreateRequest(BaseModel):
    name: str
    description: str = ""
    design_requirements: str = ""
    expected_output: str = ""
    rtl_filename: str = "design.v"
    rtl_code: str = ""
    extra_files: Optional[List[Dict[str, str]]] = None
    tb_filename: str = "testbench.v"
    tb_code: str = ""
    top_module: str = ""
    sample_key: Optional[str] = None


class ProjectUpdateRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    design_requirements: Optional[str] = None
    expected_output: Optional[str] = None
    rtl_filename: Optional[str] = None
    rtl_code: Optional[str] = None
    extra_files: Optional[List[Dict[str, str]]] = None
    tb_filename: Optional[str] = None
    tb_code: Optional[str] = None
    xdc_text: Optional[str] = None
    board_key: Optional[str] = None
    part_name: Optional[str] = None
    top_module: Optional[str] = None


class AgentRunRequest(BaseModel):
    mode: str = "autonomous"  # "autonomous" | "interactive"
    max_retries: int = 5
    user_guidance: str = ""
    auto_apply_verified: bool = False
    wait: bool = False


class AgentApplyRequest(BaseModel):
    verify_after: bool = True


class AgentChatRequest(BaseModel):
    message: str


class PromptToRtlRequest(BaseModel):
    prompt: str
    run_auto_debug: bool = True
    max_retries: int = 5
    hdl_standard: str = "auto"
    wait: bool = True


class CustomBoardRequest(BaseModel):
    name: str
    vendor: str = "Custom"
    part: str
    family: str = "Custom"
    default_clock_port: str = "clk"
    default_clock_pin: str = ""
    default_clock_mhz: float = 100.0
    default_iostandard: str = "LVCMOS33"
    reset_pin: str = ""
    input_pins: List[str] = []
    output_pins: List[str] = []
    official_xdc: str = ""
    notes: str = ""


class FpgaAiDiagnoseRequest(BaseModel):
    fpga_run_id: Optional[int] = None


class VivadoTbGenerateRequest(BaseModel):
    force_regenerate: bool = True
    wait: bool = False


class VivadoSimRequest(BaseModel):
    board_key: str = ""
    part_name: str = ""
    top_module: str = ""
    sim_top_module: str = ""
    project_name: str = ""
    xdc_text: Optional[str] = None
    max_retries: int = 5
    wait: bool = False


class AiDiagnoseRequest(BaseModel):
    trigger_type: str = "manual"
    compiler_errors: str = ""
    simulation_output: str = ""
    design_requirements: Optional[str] = None


class AiAcceptRequest(BaseModel):
    session_id: Optional[int] = None
    corrected_rtl: str
    corrected_tb: Optional[str] = None
    verify_after_apply: bool = True


class AiRejectRequest(BaseModel):
    session_id: int


class VersionSaveRequest(BaseModel):
    label: str = "Manual Snapshot"


class DiffRequest(BaseModel):
    original_code: str
    corrected_code: str
    filename: str = "design.v"


class DebugVerifyRequest(BaseModel):
    rtl_code: str
    tb_code: Optional[str] = None


class AutoXdcRequest(BaseModel):
    board_key: str
    custom_part: str = ""
    top_module: str = ""
    pin_assignments: Optional[Dict[str, str]] = None


class FpgaRunRequest(BaseModel):
    board_key: str
    part_name: str = ""
    top_module: str = ""
    xdc_text: Optional[str] = None
    run_mode: str = "full_bitstream"
    project_name: Optional[str] = None


class VivadoGuiRequest(BaseModel):
    action: str
    xpr_path: Optional[str] = None


class VivadoPathRequest(BaseModel):
    vivado_path: Optional[str] = None
    cadence_bin_dir: Optional[str] = None


class AiSettingsRequest(BaseModel):
    provider: str = "unconfigured"
    model_name: str = "gemini-2.5-flash"
    api_key: Optional[str] = None
    ollama_url: str = "http://127.0.0.1:11434"


class HwProgramApiRequest(BaseModel):
    bitstream_path: str
    confirmed: bool = False


@app.get("/api/health")
def api_health() -> Dict[str, Any]:
    return {"status": "ok", "service": "AI VLSI LAB Backend", "agent": agent_client.check_health(), "ai": get_public_ai_status()}


@app.get("/api/settings/ai")
def api_get_ai_settings() -> Dict[str, Any]:
    return get_public_ai_status()


@app.post("/api/settings/ai")
def api_set_ai_settings(req: AiSettingsRequest) -> Dict[str, Any]:
    try:
        return save_ai_settings(
            provider=req.provider,
            model_name=req.model_name,
            api_key=req.api_key,
            ollama_url=req.ollama_url,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/settings/ai/test")
def api_test_ai_settings() -> Dict[str, Any]:
    return test_ai_connection()


@app.get("/api/tools")
def api_tools() -> Dict[str, Any]:
    health = agent_client.check_health()
    if not health.get("connected"):
        return {
            "agent_connected": False,
            "agent_error": health.get("error", "Local EDA Agent is offline."),
            "iverilog": {"available": False, "error": "Start Local EDA Agent to detect Icarus Verilog."},
            "vivado": {"available": False, "error": "Vivado is not installed or its location could not be detected."},
            "cadence": {"available": False, "message": "Cadence tools unavailable (Local EDA Agent offline)."},
        }
    try:
        tools = agent_client.get_tools_status()
        tools["agent_connected"] = True
        return tools
    except Exception as exc:
        return {"agent_connected": False, "agent_error": str(exc)}


@app.post("/api/settings/vivado-path")
def api_set_vivado_path(req: VivadoPathRequest) -> Dict[str, Any]:
    try:
        return agent_client.set_vivado_path(req.vivado_path, req.cadence_bin_dir)
    except ConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/samples")
def api_samples() -> List[Dict[str, Any]]:
    return [
        {
            "key": s.key,
            "name": s.name,
            "category": s.category,
            "difficulty": s.difficulty,
            "description": s.description,
            "rtl_filename": s.rtl_filename,
            "tb_filename": s.tb_filename,
            "expected_outcome": s.expected_outcome,
            "highlight_note": s.highlight_note,
        }
        for s in get_sample_projects()
    ]


def _custom_row_to_board(row: Dict[str, Any]) -> FPGABoard:
    std = row.get("default_iostandard") or "LVCMOS33"
    clk_pin = (row.get("default_clock_pin") or "").strip()
    rst_pin = (row.get("reset_pin") or "").strip()
    in_specs = [BoardPinSpec(pin=p.strip(), iostandard=std, label=f"IN{i}") for i, p in enumerate(row.get("input_pins") or []) if p.strip()]
    out_specs = [BoardPinSpec(pin=p.strip(), iostandard=std, label=f"OUT{i}") for i, p in enumerate(row.get("output_pins") or []) if p.strip()]
    return FPGABoard(
        key=row["board_key"],
        name=row["name"],
        vendor=row.get("vendor") or "Custom",
        part=row["part"],
        family=row.get("family") or "Custom",
        default_clock_port=row.get("default_clock_port") or "clk",
        default_clock_pin=clk_pin,
        default_clock_mhz=float(row.get("default_clock_mhz") or 100.0),
        default_iostandard=std,
        notes=row.get("notes") or "Saved user board configuration",
        clock_spec=BoardPinSpec(pin=clk_pin, iostandard=std, label="SYSCLK") if clk_pin else None,
        reset_spec=BoardPinSpec(pin=rst_pin, iostandard=std, label="RST") if rst_pin else None,
        input_pin_pool=in_specs,
        output_pin_pool=out_specs,
    )


def _resolve_board(board_key: str) -> Optional[FPGABoard]:
    built = get_board_map().get(board_key)
    if built:
        return built
    custom = db.get_custom_board(board_key)
    return _custom_row_to_board(custom) if custom else None


def _all_rtl_text(proj: Dict[str, Any]) -> str:
    parts = [proj.get("rtl_code") or ""]
    for ef in proj.get("extra_files") or []:
        if isinstance(ef, dict) and ef.get("role", "rtl") == "rtl" and ef.get("code"):
            parts.append(ef["code"])
    return "\n\n".join(parts)


@app.get("/api/boards")
def api_boards() -> Dict[str, Any]:
    all_boards = list(get_fpga_boards())
    custom_rows = db.list_custom_boards()
    for row in custom_rows:
        all_boards.insert(-2, _custom_row_to_board(row))
    return {
        "boards": [
            {
                "key": b.key,
                "name": b.name,
                "vendor": b.vendor,
                "part": b.part,
                "family": b.family,
                "default_clock_mhz": b.default_clock_mhz,
                "default_iostandard": b.default_iostandard,
                "notes": b.notes,
                "has_pin_pool": bool(b.input_pin_pool or b.output_pin_pool),
                "is_custom": b.key.startswith("user_"),
            }
            for b in all_boards
        ],
        "identification_guide": BOARD_IDENTIFICATION_GUIDE,
    }


@app.post("/api/boards/custom")
def api_save_custom_board(req: CustomBoardRequest) -> Dict[str, Any]:
    part_err = validate_fpga_part(req.part)
    if part_err:
        raise HTTPException(status_code=400, detail=part_err)
    slug = re.sub(r"[^a-z0-9_]+", "_", req.name.lower()).strip("_") or "custom"
    bkey = f"user_{slug}"
    saved = db.save_custom_board({"board_key": bkey, **req.model_dump()})
    return {"saved": True, "board": saved}


@app.delete("/api/boards/custom/{board_key}")
def api_delete_custom_board(board_key: str) -> Dict[str, bool]:
    return {"deleted": db.delete_custom_board(board_key)}


@app.get("/api/dashboard")
def api_dashboard() -> Dict[str, Any]:
    projects = db.list_projects()
    sim_runs = db.list_simulation_runs(limit=10)
    fpga_runs = db.list_fpga_runs(limit=10)
    tools = api_tools()
    recent_errors = [
        {"project": r.get("project_name"), "status": r["verification_status"], "detail": (r["stderr"] or r["stdout"])[:220], "at": r["created_at"]}
        for r in sim_runs
        if r["verification_status"] in {"FAIL", "COMPILE_FAILED", "SIMULATION_ERROR"}
    ][:5]
    return {
        "project_count": len(projects),
        "recent_projects": projects[:5],
        "recent_simulations": [
            {
                "id": r["id"],
                "project_id": r["project_id"],
                "project_name": r.get("project_name"),
                "verification_status": r["verification_status"],
                "passed_count": r["passed_count"],
                "failed_count": r["failed_count"],
                "duration_ms": r["duration_ms"],
                "created_at": r["created_at"],
            }
            for r in sim_runs
        ],
        "recent_fpga_runs": fpga_runs,
        "recent_errors": recent_errors,
        "tools": tools,
        "ai_status": get_public_ai_status(),
    }


@app.get("/api/projects")
def api_list_projects() -> List[Dict[str, Any]]:
    return db.list_projects()


@app.post("/api/projects")
def api_create_project(req: ProjectCreateRequest) -> Dict[str, Any]:
    if req.sample_key:
        sample = get_sample_map().get(req.sample_key)
        if not sample:
            raise HTTPException(status_code=404, detail=f"Sample `{req.sample_key}` not found.")
        proj = db.create_project(
            name=req.name or sample.name,
            description=req.description or sample.description,
            design_requirements=req.design_requirements or sample.description,
            rtl_filename=sample.rtl_filename,
            rtl_code=sample.rtl_code,
            tb_filename=sample.tb_filename,
            tb_code=sample.tb_code,
        )
    else:
        proj = db.create_project(
            name=req.name,
            description=req.description,
            design_requirements=req.design_requirements,
            expected_output=req.expected_output,
            rtl_filename=req.rtl_filename,
            rtl_code=req.rtl_code,
            extra_files=req.extra_files or [],
            tb_filename=req.tb_filename,
            tb_code=req.tb_code,
            top_module=req.top_module,
        )
    _sync_isolated_workspace(proj, log_line="Project created")
    return proj


@app.get("/api/projects/{project_id}")
def api_get_project(project_id: int) -> Dict[str, Any]:
    proj = db.get_project(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    latest_sim = db.get_latest_simulation_run(project_id)
    fpga_runs = db.list_fpga_runs(project_id=project_id, limit=5)
    versions = db.list_code_versions(project_id, limit=20)
    debug_sessions = db.list_debug_sessions(project_id=project_id, limit=15)
    agent_runs = db.list_agent_runs(project_id=project_id, limit=15)
    chat_messages = db.list_chat_messages(project_id=project_id, limit=40)
    return {
        "project": proj,
        "latest_simulation": latest_sim,
        "fpga_runs": fpga_runs,
        "versions": versions,
        "debug_sessions": debug_sessions,
        "agent_runs": agent_runs,
        "chat_messages": chat_messages,
    }


@app.put("/api/projects/{project_id}")
def api_update_project(project_id: int, req: ProjectUpdateRequest) -> Dict[str, Any]:
    proj = db.update_project(project_id, req.model_dump())
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    _sync_isolated_workspace(proj)
    return proj


@app.delete("/api/projects/{project_id}")
def api_delete_project(project_id: int) -> Dict[str, bool]:
    ok = db.delete_project(project_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Project not found.")
    return {"deleted": True}


@app.post("/api/projects/{project_id}/explain-rtl")
def api_explain_rtl(project_id: int) -> Dict[str, Any]:
    proj = db.get_project(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    return _explain_verilog_code(proj["rtl_code"], proj["rtl_filename"])


@app.post("/api/projects/{project_id}/compile")
def api_compile_project(project_id: int) -> Dict[str, Any]:
    proj = db.get_project(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    _sync_isolated_workspace(proj, log_line="Running real iverilog compilation")
    extras = _project_extra_rtl(proj)
    try:
        comp = agent_client.compile_rtl(
            proj["rtl_code"],
            proj["rtl_filename"],
            extra_rtl_files=extras,
            top_module=proj.get("top_module") or None,
        )
    except ConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    comp_obj = CompileResult(
        success=comp["success"],
        return_code=comp["return_code"],
        stdout=comp["stdout"],
        stderr=comp["stderr"],
        duration_ms=comp["duration_ms"],
        timed_out=comp.get("timed_out", False),
        toolchain_missing=comp.get("toolchain_missing", False),
        warnings=comp.get("warnings", []),
        safety_blocked=comp.get("safety_blocked", False),
    )
    ver = evaluate_verification(compile_result=comp_obj)
    markers = parse_iverilog_markers(
        comp_obj.stderr,
        proj["rtl_filename"],
        proj["tb_filename"],
        extra_filenames=[e[0] for e in extras],
    )
    _sync_isolated_workspace(proj, log_line=f"Compile result: success={comp_obj.success}, markers={len(markers)}")

    dbg = DebugAssistant(RuleBasedDebugBackend()).analyze(
        DebugContext(
            rtl_code=proj["rtl_code"],
            rtl_filename=proj["rtl_filename"],
            tb_code=proj["tb_code"],
            tb_filename=proj["tb_filename"],
            compile_result=comp_obj,
            verification_result=ver,
        )
    )
    return {
        "compile": comp,
        "markers": markers,
        "verification": {"status": ver.status.value, "details": ver.details, "functional_verified": ver.functional_verified},
        "debug_report": {
            "summary": dbg.summary,
            "verification_disclaimer": dbg.verification_disclaimer,
            "is_verified_pass": dbg.is_verified_pass,
            "suggested_rtl": dbg.suggested_rtl,
            "suggested_tb": dbg.suggested_tb,
            "findings": [f.__dict__ for f in dbg.findings],
        },
    }


@app.post("/api/projects/{project_id}/simulate")
def api_simulate_project(project_id: int) -> Dict[str, Any]:
    proj = db.get_project(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    try:
        return _run_sim_for_project(proj)
    except ConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/api/projects/{project_id}/ai-diagnose")
def api_ai_diagnose(project_id: int, req: AiDiagnoseRequest) -> Dict[str, Any]:
    """Invoke the REAL LLM API with all 7 context inputs and persist the session."""
    proj = db.get_project(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")

    latest_sim = db.get_latest_simulation_run(project_id)
    sim_out = req.simulation_output or (latest_sim["stdout"] if latest_sim else "")
    comp_errs = req.compiler_errors or (
        latest_sim["stderr"] if latest_sim and not latest_sim["compile_passed"] else ""
    )
    reqs = req.design_requirements if req.design_requirements is not None else proj.get("design_requirements", "")

    ai_input = AIDebugInput(
        rtl_code=proj["rtl_code"],
        rtl_filename=proj["rtl_filename"],
        compiler_errors=comp_errs,
        tb_code=proj["tb_code"],
        tb_filename=proj["tb_filename"],
        simulation_output=sim_out,
        expected_output=extract_expected_output_hint(proj["tb_code"], sim_out),
        module_interface=format_module_interface(proj["rtl_code"]),
        design_requirements=reqs,
    )
    result = real_ai_service.analyze(ai_input)
    session = db.record_debug_session(
        project_id,
        {
            "trigger_type": req.trigger_type,
            "status": result.status,
            "ai_provider": result.provider,
            "ai_model": result.model_name,
            "error_message": result.error_message,
            "compiler_errors": comp_errs,
            "sim_output": sim_out,
            "root_cause": result.root_cause,
            "simple_explanation": result.simple_explanation,
            "suggested_fix_summary": result.suggested_fix_summary,
            "why_it_works": result.why_it_works,
            "possible_side_effects": result.possible_side_effects,
            "relevant_lines": result.relevant_lines,
            "original_rtl": proj["rtl_code"],
            "corrected_rtl": result.corrected_rtl,
            "corrected_tb": result.corrected_tb,
            "unified_diff": result.unified_diff,
            "decision": "pending" if result.status == "COMPLETED" else "none",
        },
    )
    _sync_isolated_workspace(proj, log_line=f"AI diagnose ({result.provider}): status={result.status}")
    return {
        "session_id": session["id"],
        "status": result.status,
        "provider": result.provider,
        "model_name": result.model_name,
        "error_message": result.error_message,
        "root_cause": result.root_cause,
        "relevant_lines": result.relevant_lines,
        "simple_explanation": result.simple_explanation,
        "suggested_fix_summary": result.suggested_fix_summary,
        "corrected_rtl": result.corrected_rtl,
        "corrected_tb": result.corrected_tb,
        "why_it_works": result.why_it_works,
        "possible_side_effects": result.possible_side_effects,
        "changed_lines": result.changed_lines,
        "unified_diff": result.unified_diff,
        "created_at": session["created_at"],
    }


@app.post("/api/projects/{project_id}/ai-accept")
def api_ai_accept(project_id: int, req: AiAcceptRequest) -> Dict[str, Any]:
    """Backup original code, apply user-confirmed AI correction, and automatically re-verify."""
    proj = db.get_project(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")

    # Save explicit backup snapshot before modifying code
    db.save_code_version(
        project_id,
        proj["rtl_code"],
        proj["tb_code"],
        label="Backup before AI correction",
        source="backup_before_ai",
    )

    update_fields: Dict[str, Any] = {"rtl_code": req.corrected_rtl}
    if req.corrected_tb is not None and req.corrected_tb.strip():
        update_fields["tb_code"] = req.corrected_tb

    updated = db.update_project(project_id, update_fields)
    assert updated is not None
    db.save_code_version(
        project_id,
        updated["rtl_code"],
        updated["tb_code"],
        label="Applied AI correction",
        source="ai_accepted",
    )
    if req.session_id is not None:
        db.update_debug_decision(req.session_id, "accepted")

    verification_bundle = None
    if req.verify_after_apply:
        try:
            verification_bundle = _run_sim_for_project(updated)
        except ConnectionError as exc:
            verification_bundle = {"error": str(exc)}

    return {
        "project": updated,
        "versions": db.list_code_versions(project_id, limit=25),
        "reverification": verification_bundle,
    }


@app.post("/api/projects/{project_id}/ai-reject")
def api_ai_reject(project_id: int, req: AiRejectRequest) -> Dict[str, Any]:
    session = db.update_debug_decision(req.session_id, "rejected")
    if not session:
        raise HTTPException(status_code=404, detail="Debug session not found.")
    return {"rejected": True, "session": session}


@app.get("/api/projects/{project_id}/versions")
def api_list_versions(project_id: int) -> List[Dict[str, Any]]:
    return db.list_code_versions(project_id, limit=30)


@app.post("/api/projects/{project_id}/versions/save")
def api_save_version(project_id: int, req: VersionSaveRequest) -> Dict[str, Any]:
    proj = db.get_project(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    return db.save_code_version(project_id, proj["rtl_code"], proj["tb_code"], label=req.label, source="manual")


@app.post("/api/projects/{project_id}/versions/undo")
def api_undo_version(project_id: int) -> Dict[str, Any]:
    proj = db.restore_previous_version(project_id, to_original=False)
    if not proj:
        raise HTTPException(status_code=404, detail="No previous version found.")
    _sync_isolated_workspace(proj, log_line="Undid to previous version")
    return {"project": proj, "versions": db.list_code_versions(project_id, limit=25)}


@app.post("/api/projects/{project_id}/versions/revert-original")
def api_revert_original(project_id: int) -> Dict[str, Any]:
    proj = db.restore_previous_version(project_id, to_original=True)
    if not proj:
        raise HTTPException(status_code=404, detail="No original version found.")
    _sync_isolated_workspace(proj, log_line="Reverted to original version")
    return {"project": proj, "versions": db.list_code_versions(project_id, limit=25)}


@app.post("/api/projects/{project_id}/versions/{version_id}/restore")
def api_restore_version(project_id: int, version_id: int) -> Dict[str, Any]:
    ver = db.get_code_version(project_id, version_id)
    if not ver:
        raise HTTPException(status_code=404, detail="Version not found.")
    proj = db.update_project(project_id, {"rtl_code": ver["rtl_code"], "tb_code": ver["tb_code"]})
    assert proj is not None
    db.save_code_version(project_id, ver["rtl_code"], ver["tb_code"], label=f"Restored v{ver['version_num']}", source="reverted")
    _sync_isolated_workspace(proj, log_line=f"Restored v{ver['version_num']}")
    return {"project": proj, "versions": db.list_code_versions(project_id, limit=25)}


@app.get("/api/projects/{project_id}/debug-sessions")
def api_list_debug_sessions(project_id: int) -> List[Dict[str, Any]]:
    return db.list_debug_sessions(project_id=project_id, limit=20)


# --- Unified Central Autonomous AI Agent Endpoints ---
@app.post("/api/projects/{project_id}/agent/run")
def api_start_agent_run(project_id: int, req: AgentRunRequest) -> Dict[str, Any]:
    proj = db.get_project(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")

    max_r = max(1, min(int(req.max_retries), 10))
    snap = _snapshot_from_project(proj)
    if req.wait:
        return universal_agent.execute_run(
            project_id=project_id,
            mode=req.mode,
            max_retries=max_r,
            user_guidance=req.user_guidance,
            auto_apply_verified=req.auto_apply_verified,
            override_snapshot=snap,
        )

    run_rec = db.create_agent_run(
        project_id=project_id,
        mode=req.mode,
        max_retries=max_r if req.mode == "autonomous" else 1,
        original_snapshot=snap,
    )
    run_id = run_rec["id"]

    def _worker() -> None:
        try:
            universal_agent.execute_run(
                project_id=project_id,
                mode=req.mode,
                max_retries=max_r,
                user_guidance=req.user_guidance,
                auto_apply_verified=req.auto_apply_verified,
                existing_run_id=run_id,
                override_snapshot=snap,
            )
        except Exception as exc:  # pragma: no cover - defensive guard for background thread
            db.update_agent_run(
                run_id,
                {
                    "status": "Failed",
                    "current_phase": "Failed",
                    "final_report": {"error_message": str(exc), "root_cause": str(exc)},
                },
            )

    threading.Thread(target=_worker, daemon=True).start()
    return run_rec


@app.get("/api/projects/{project_id}/agent/runs")
def api_list_agent_runs(project_id: int) -> List[Dict[str, Any]]:
    return db.list_agent_runs(project_id=project_id, limit=20)


@app.get("/api/projects/{project_id}/agent/runs/{run_id}")
def api_get_agent_run(project_id: int, run_id: int) -> Dict[str, Any]:
    run_rec = db.get_agent_run(run_id)
    if not run_rec or run_rec["project_id"] != project_id:
        raise HTTPException(status_code=404, detail="Agent run not found.")
    return run_rec


@app.post("/api/projects/{project_id}/agent/runs/{run_id}/apply")
def api_apply_agent_run(project_id: int, run_id: int, req: AgentApplyRequest) -> Dict[str, Any]:
    try:
        return universal_agent.apply_run_to_project(project_id, run_id, verify_after=req.verify_after)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/api/projects/{project_id}/agent/runs/{run_id}/reject")
def api_reject_agent_run(project_id: int, run_id: int) -> Dict[str, Any]:
    run_rec = db.get_agent_run(run_id)
    if not run_rec or run_rec["project_id"] != project_id:
        raise HTTPException(status_code=404, detail="Agent run not found.")
    updated = db.update_agent_run(run_id, {"status": "Rejected", "current_phase": "Rejected by user"})
    db.add_chat_message(project_id, "agent", f"Correction proposal from Run #{run_id} was rejected; original RTL preserved.")
    return {"rejected": True, "run": updated}


@app.get("/api/projects/{project_id}/agent/chat")
def api_get_agent_chat(project_id: int) -> List[Dict[str, Any]]:
    return db.list_chat_messages(project_id=project_id, limit=50)


@app.post("/api/projects/{project_id}/agent/chat")
def api_post_agent_chat(project_id: int, req: AgentChatRequest) -> Dict[str, Any]:
    if not req.message.strip():
        raise HTTPException(status_code=400, detail="Message cannot be empty.")
    try:
        return universal_agent.chat(project_id, req.message.strip())
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.delete("/api/projects/{project_id}/agent/chat")
def api_clear_agent_chat(project_id: int) -> Dict[str, bool]:
    db.clear_chat_messages(project_id)
    return {"cleared": True}


@app.post("/api/projects/{project_id}/agent/generate-rtl")
def api_agent_generate_rtl(project_id: int, req: PromptToRtlRequest) -> Dict[str, Any]:
    if not req.prompt.strip():
        raise HTTPException(status_code=400, detail="Design prompt cannot be empty.")
    proj = db.get_project(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")

    max_r = max(1, min(int(req.max_retries), 10))
    if req.wait:
        try:
            return universal_agent.generate_rtl_from_prompt(
                project_id=project_id,
                design_prompt=req.prompt.strip(),
                run_auto_debug=req.run_auto_debug,
                max_retries=max_r,
                hdl_standard=req.hdl_standard,
            )
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    ai_err = universal_agent._validate_ai_ready()
    if ai_err:
        return {"status": "NOT_CONFIGURED", "error_message": ai_err, "project": proj, "run": None}

    snap = _snapshot_from_project(proj)
    run_rec = db.create_agent_run(
        project_id=project_id,
        mode="autonomous",
        max_retries=max_r,
        original_snapshot=snap,
    )
    run_id = run_rec["id"]
    run_rec = db.update_agent_run(
        run_id,
        {"status": "Generating RTL", "current_phase": "Analyzing Requirements & Generating RTL..."},
    ) or run_rec

    def _gen_worker() -> None:
        try:
            universal_agent.generate_rtl_from_prompt(
                project_id=project_id,
                design_prompt=req.prompt.strip(),
                run_auto_debug=req.run_auto_debug,
                max_retries=max_r,
                hdl_standard=req.hdl_standard,
                existing_run_id=run_id,
            )
        except Exception as exc:  # pragma: no cover - defensive guard for background thread
            db.update_agent_run(
                run_id,
                {
                    "status": "Failed",
                    "current_phase": "Failed",
                    "final_report": {"error_message": str(exc), "root_cause": str(exc)},
                },
            )

    threading.Thread(target=_gen_worker, daemon=True).start()
    return {"status": "PENDING", "run": run_rec, "project": proj}


@app.post("/api/projects/{project_id}/diff")
def api_compute_diff(project_id: int, req: DiffRequest) -> Dict[str, Any]:
    udiff, changes = compute_code_diff(req.original_code, req.corrected_code, req.filename)
    return {"unified_diff": udiff, "changed_lines": changes}


@app.post("/api/projects/{project_id}/debug")
def api_debug_project(project_id: int) -> Dict[str, Any]:
    proj = db.get_project(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    latest = db.get_latest_simulation_run(project_id)
    comp_obj = None
    sim_obj = None
    ver_obj = None
    if latest:
        comp_obj = CompileResult(
            success=bool(latest["compile_passed"]),
            return_code=0 if latest["compile_passed"] else 1,
            stdout="",
            stderr=latest["stderr"] if not latest["compile_passed"] else "",
        )
        sim_obj = SimulationResult(
            success=bool(latest["sim_passed"]),
            compile_result=comp_obj,
            return_code=0 if latest["sim_passed"] else 1,
            stdout=latest["stdout"],
            stderr=latest["stderr"],
        )
        ver_obj = evaluate_verification(comp_obj, sim_obj)

    dbg = DebugAssistant(RuleBasedDebugBackend()).analyze(
        DebugContext(
            rtl_code=proj["rtl_code"],
            rtl_filename=proj["rtl_filename"],
            tb_code=proj["tb_code"],
            tb_filename=proj["tb_filename"],
            compile_result=comp_obj,
            simulation_result=sim_obj,
            verification_result=ver_obj,
        )
    )
    return {
        "summary": dbg.summary,
        "verification_disclaimer": dbg.verification_disclaimer,
        "is_verified_pass": dbg.is_verified_pass,
        "suggested_rtl": dbg.suggested_rtl,
        "suggested_tb": dbg.suggested_tb,
        "findings": [f.__dict__ for f in dbg.findings],
    }


@app.post("/api/projects/{project_id}/verify-fix")
def api_verify_fix(project_id: int, req: DebugVerifyRequest) -> Dict[str, Any]:
    proj = db.get_project(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    tb_to_run = req.tb_code if req.tb_code is not None else proj["tb_code"]
    try:
        sim_raw = agent_client.simulate(req.rtl_code, tb_to_run, proj["rtl_filename"], proj["tb_filename"])
    except ConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    comp_raw = sim_raw["compile_result"]
    comp_obj = CompileResult(
        success=comp_raw["success"],
        return_code=comp_raw["return_code"],
        stdout=comp_raw["stdout"],
        stderr=comp_raw["stderr"],
        duration_ms=comp_raw["duration_ms"],
    )
    sim_obj = SimulationResult(
        success=sim_raw["success"],
        compile_result=comp_obj,
        return_code=sim_raw["return_code"],
        stdout=sim_raw["stdout"],
        stderr=sim_raw["stderr"],
        duration_ms=sim_raw["duration_ms"],
    )
    ver = evaluate_verification(comp_obj, sim_obj)
    return {
        "compile_passed": comp_obj.success,
        "markers": _parse_iverilog_markers(comp_obj.stderr, proj["rtl_filename"], proj["tb_filename"]),
        "simulation_stdout": sim_obj.stdout,
        "simulation_stderr": sim_obj.stderr or comp_obj.stderr,
        "verification": {
            "status": ver.status.value,
            "functional_verified": ver.functional_verified,
            "passed_count": ver.passed_count,
            "failed_count": ver.failed_count,
            "details": ver.details,
        },
    }


@app.get("/api/projects/{project_id}/vcd/download")
def api_download_vcd(project_id: int):
    latest = db.get_latest_simulation_run(project_id)
    if not latest or not latest.get("vcd_content"):
        raise HTTPException(status_code=404, detail="No VCD waveform data available for this project.")
    return Response(
        content=latest["vcd_content"],
        media_type="text/plain",
        headers={"Content-Disposition": f'attachment; filename="project_{project_id}_waveform.vcd"'},
    )


@app.post("/api/projects/{project_id}/fpga/auto-xdc")
def api_auto_xdc(project_id: int, req: AutoXdcRequest) -> Dict[str, Any]:
    proj = db.get_project(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    board = _resolve_board(req.board_key)
    if not board:
        raise HTTPException(status_code=404, detail=f"Board `{req.board_key}` not found.")

    part = req.custom_part.strip() if req.board_key in {"custom_board", "unknown_board"} else board.part
    all_rtl = _all_rtl_text(proj)
    modules = extract_module_names(all_rtl)
    candidate_top = req.top_module or proj["top_module"]
    top = candidate_top if (not modules or candidate_top in modules) else modules[0]
    ports = extract_rtl_ports(all_rtl, top_module=top)

    if req.pin_assignments is not None:
        pins = req.pin_assignments
        stds, labels = {}, {}
    else:
        pins, stds, labels = auto_assign_board_pins(ports, board)

    xdc_text = generate_starter_xdc(
        ports=ports,
        board=board,
        pin_assignments=pins,
        pin_iostandards=stds,
        pin_labels=labels,
    )
    xdc_val = validate_xdc(xdc_text, ports)
    db.update_project(
        project_id,
        {"board_key": req.board_key, "part_name": part, "top_module": top, "xdc_text": xdc_text},
    )
    return {
        "board_key": req.board_key,
        "part_name": part,
        "top_module": top,
        "ports": [{"name": sp, "direction": d, "pin": pins.get(sp, ""), "iostandard": stds.get(sp, board.default_iostandard), "label": labels.get(sp, "")} for sp, d in flatten_scalar_ports(ports)],
        "xdc_text": xdc_text,
        "validation": xdc_val.__dict__,
    }


@app.post("/api/projects/{project_id}/fpga/ai-diagnose")
def api_fpga_ai_diagnose(project_id: int, req: FpgaAiDiagnoseRequest) -> Dict[str, Any]:
    proj = db.get_project(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    runs = db.list_fpga_runs(project_id=project_id, limit=10)
    target = next((r for r in runs if r["id"] == req.fpga_run_id), runs[0] if runs else None)
    if not target:
        raise HTTPException(status_code=404, detail="No FPGA Vivado run found yet to diagnose.")
    board = _resolve_board(target.get("board_key") or proj.get("board_key") or "")
    board_meta = {"name": board.name, "part": board.part, "clock_mhz": board.default_clock_mhz} if board else {"part": target.get("part_name", "")}
    return universal_agent.analyze_fpga_run(project_id, target, board_meta)


@app.post("/api/projects/{project_id}/fpga/run")
def api_run_fpga(project_id: int, req: FpgaRunRequest) -> Dict[str, Any]:
    proj = db.get_project(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")

    board = _resolve_board(req.board_key)
    part_name = (req.part_name or (board.part if board else "") or proj["part_name"]).strip()
    part_err = validate_fpga_part(part_name)
    if part_err:
        raise HTTPException(status_code=400, detail=part_err)

    all_rtl = _all_rtl_text(proj)
    modules = extract_module_names(all_rtl)
    candidate_top = req.top_module or proj["top_module"]
    top_module = candidate_top if (not modules or candidate_top in modules) else modules[0]
    if not top_module:
        raise HTTPException(status_code=400, detail="Top module name is required.")

    xdc_text = req.xdc_text if req.xdc_text is not None else proj["xdc_text"]
    ports = extract_rtl_ports(all_rtl, top_module=top_module)
    xdc_val = validate_xdc(xdc_text, ports)
    if xdc_val.safety_blocked:
        raise HTTPException(status_code=400, detail="; ".join(xdc_val.messages))
    if req.run_mode == "full_bitstream" and not xdc_val.is_valid:
        raise HTTPException(
            status_code=400,
            detail="Cannot generate bitstream with incomplete/invalid XDC constraints: " + "; ".join(xdc_val.messages),
        )

    requested_name = (req.project_name or proj["name"]).strip() or proj["name"]
    db.update_project(
        project_id,
        {"name": requested_name, "board_key": req.board_key, "part_name": part_name, "top_module": top_module, "xdc_text": xdc_text},
    )

    proj_slug = re.sub(r"[^A-Za-z0-9_-]", "_", requested_name).strip("_") or f"proj_{project_id}"
    vivado_sources = [[proj["rtl_filename"], proj["rtl_code"]]] + _project_extra_rtl(proj)
    sim_sources = (
        [[proj["tb_filename"], proj["tb_code"]]]
        if (proj.get("tb_code") or "").strip()
        else []
    )
    sim_mods = extract_module_names(proj.get("tb_code") or "")
    sim_top_arg = sim_mods[0] if sim_mods else None
    try:
        raw = agent_client.run_vivado(
            rtl_sources=vivado_sources,
            xdc_text=xdc_text,
            project_name=proj_slug,
            part_name=part_name,
            top_module=top_module,
            run_mode=req.run_mode,
            sim_sources=sim_sources,
            sim_top_module=sim_top_arg,
        )
    except ConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    raw["board_key"] = req.board_key
    raw["part_name"] = part_name
    raw["top_module"] = top_module
    raw["run_mode"] = req.run_mode
    saved_fpga = db.record_fpga_run(project_id, raw)

    util_dict = raw.get("utilization_impl") or raw.get("utilization_synth")
    util_obj = UtilizationMetrics(**util_dict) if util_dict else None
    timing_obj = TimingMetrics(**raw["timing"]) if raw.get("timing") else None
    power_obj = PowerMetrics(**raw["power"]) if raw.get("power") else None
    explanations = explain_implementation_results_for_beginners(util_obj, timing_obj, power_obj)

    run_obj = VivadoRunResult(
        success=raw["success"],
        stage_reached=raw["stage_reached"],
        stages=[ImplementationStage(key=s["key"], label=s["label"], status=StageStatus(s["status"]), message=s.get("message", "")) for s in raw.get("stages", [])],
        return_code=raw["return_code"],
        stdout=raw.get("stdout", ""),
        stderr=raw.get("stderr", ""),
        errors=raw.get("errors", []),
        warnings=raw.get("warnings", []),
        timing=timing_obj,
        timed_out=raw.get("timed_out", False),
    )
    diag = diagnose_vivado_run(run_obj, rtl_code=proj["rtl_code"], top_module=top_module)

    return {
        "fpga_run": saved_fpga,
        "stdout": raw.get("stdout", ""),
        "stderr": raw.get("stderr", ""),
        "explanations": explanations,
        "diagnosis": {
            "summary": diag.summary,
            "recommended_rtl": diag.recommended_rtl,
            "recommended_xdc_note": diag.recommended_xdc_note,
            "findings": [f.__dict__ for f in diag.findings],
        },
    }


@app.post("/api/projects/{project_id}/vivado/testbench/validate")
def api_validate_vivado_testbench(project_id: int) -> Dict[str, Any]:
    proj = db.get_project(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    rtl_pairs = [(proj["rtl_filename"], proj["rtl_code"])] + _project_extra_rtl(proj)
    return validate_testbench_against_rtl(
        rtl_files=rtl_pairs,
        tb_filename=proj["tb_filename"],
        tb_code=proj["tb_code"],
        dut_top_module=proj.get("top_module", ""),
    )


@app.post("/api/projects/{project_id}/vivado/testbench/generate")
def api_generate_vivado_testbench(project_id: int, req: VivadoTbGenerateRequest) -> Dict[str, Any]:
    proj = db.get_project(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    if req.wait:
        return universal_agent.generate_vivado_testbench(project_id, force_regenerate=req.force_regenerate)

    ai_err = universal_agent._validate_ai_ready()
    if ai_err:
        return {"status": "ERROR", "error_message": ai_err, "project": proj}

    run_rec = db.create_agent_run(project_id, mode="autonomous", max_retries=2, original_snapshot=_snapshot_from_project(proj))
    run_id = run_rec["id"]
    run_rec = db.update_agent_run(
        run_id,
        {"status": "Generating RTL", "current_phase": "Generating Vivado Testbench..."},
    ) or run_rec

    def _tb_worker() -> None:
        try:
            universal_agent.generate_vivado_testbench(
                project_id=project_id,
                force_regenerate=req.force_regenerate,
                existing_run_id=run_id,
            )
        except Exception as exc:  # pragma: no cover
            db.update_agent_run(
                run_id,
                {"status": "Failed", "current_phase": "ERROR", "final_report": {"vivado_sim": {"status": "ERROR", "console_log": str(exc)}, "error_message": str(exc)}},
            )

    threading.Thread(target=_tb_worker, daemon=True).start()
    return {"status": "GENERATING", "run": run_rec, "project": proj}


@app.post("/api/projects/{project_id}/vivado/simulate")
def api_run_vivado_sim(project_id: int, req: VivadoSimRequest) -> Dict[str, Any]:
    proj = db.get_project(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")

    board = _resolve_board(req.board_key or proj.get("board_key") or "basys3")
    part_name = (req.part_name or (board.part if board else "") or proj.get("part_name") or "xc7a35tcpg236-1").strip()
    part_err = validate_fpga_part(part_name)
    if part_err:
        raise HTTPException(status_code=400, detail=part_err)

    max_r = max(1, min(int(req.max_retries), 5))
    if req.wait:
        return universal_agent.run_vivado_simulation_loop(
            project_id=project_id,
            part_name=part_name,
            top_module=req.top_module,
            sim_top_module=req.sim_top_module,
            project_name=req.project_name,
            xdc_text=req.xdc_text if req.xdc_text is not None else proj.get("xdc_text", ""),
            max_retries=max_r,
        )

    run_rec = db.create_agent_run(project_id, mode="autonomous", max_retries=max_r, original_snapshot=_snapshot_from_project(proj))
    run_id = run_rec["id"]
    run_rec = db.update_agent_run(
        run_id,
        {
            "status": "Running simulation",
            "current_phase": "SIMULATION RUNNING",
            "final_report": {"vivado_sim": {"status": "SIMULATION RUNNING", "console_log": "Starting Vivado behavioral simulation..."}},
        },
    ) or run_rec

    def _sim_worker() -> None:
        try:
            universal_agent.run_vivado_simulation_loop(
                project_id=project_id,
                part_name=part_name,
                top_module=req.top_module,
                sim_top_module=req.sim_top_module,
                project_name=req.project_name,
                xdc_text=req.xdc_text if req.xdc_text is not None else proj.get("xdc_text", ""),
                max_retries=max_r,
                existing_run_id=run_id,
            )
        except Exception as exc:  # pragma: no cover
            db.update_agent_run(
                run_id,
                {"status": "Failed", "current_phase": "ERROR", "final_report": {"vivado_sim": {"status": "ERROR", "console_log": str(exc)}, "error_message": str(exc)}},
            )

    threading.Thread(target=_sim_worker, daemon=True).start()
    return {"status": "SIMULATION RUNNING", "run": run_rec, "project": proj}


@app.get("/api/vivado/projects")
def api_vivado_projects() -> Dict[str, Any]:
    try:
        return agent_client.list_vivado_projects()
    except ConnectionError as exc:
        return {"projects": [], "agent_error": str(exc)}


@app.post("/api/vivado/launch-gui")
def api_launch_vivado_gui(req: VivadoGuiRequest) -> Dict[str, Any]:
    try:
        return agent_client.launch_vivado_gui(action=req.action, xpr_path=req.xpr_path)
    except ConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/vivado/bitstream/download")
def api_download_bitstream(path: str):
    try:
        bit_file = validate_workspace_path(path, must_exist=True, expected_suffix=".bit")
    except (PermissionError, ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return FileResponse(path=str(bit_file), filename=bit_file.name, media_type="application/octet-stream")


@app.post("/api/vivado/hw-detect")
def api_hw_detect() -> Dict[str, Any]:
    try:
        return agent_client.detect_hw_targets()
    except ConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/api/vivado/hw-program")
def api_hw_program(req: HwProgramApiRequest) -> Dict[str, Any]:
    try:
        return agent_client.program_fpga(req.bitstream_path, req.confirmed)
    except ConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/reports")
def api_reports() -> Dict[str, Any]:
    return {
        "simulation_runs": db.list_simulation_runs(limit=30),
        "fpga_runs": db.list_fpga_runs(limit=30),
    }


if FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")


def main() -> None:
    import uvicorn

    uvicorn.run("backend.main:app", host="127.0.0.1", port=8000, reload=False)


if __name__ == "__main__":
    main()
