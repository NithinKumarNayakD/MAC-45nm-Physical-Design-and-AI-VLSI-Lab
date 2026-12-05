"""Local Windows VLSI EDA Agent (FastAPI, localhost-only, token-authenticated).

Run on the user's Windows PC so the AI VLSI LAB web backend can:
- Detect local EDA tools (Icarus Verilog, Xilinx Vivado, optional Cadence tools)
- Compile/simulate Verilog safely
- Execute Vivado Tcl batch flows
- Launch the REAL interactive Xilinx Vivado desktop GUI on validated `.xpr` projects
- Scan & program physical FPGA hardware upon explicit confirmation
"""

from __future__ import annotations

import hmac
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from agent.config import (
    DESIGNATED_WORKSPACE,
    get_or_create_agent_token,
    load_agent_settings,
    save_agent_settings,
    validate_manual_vivado_path,
    validate_workspace_path,
)
from src.verilog_runner import (
    compile_rtl,
    detect_iverilog_toolchain,
    simulate_rtl_and_testbench,
)
from src.vivado_runner import (
    detect_hardware_targets,
    detect_vivado_toolchain,
    ensure_fpga_output_dirs,
    program_fpga_device,
    run_vivado_flow,
    run_vivado_simulation,
)

AGENT_HOST = "127.0.0.1"
AGENT_PORT = int(os.environ.get("VLSI_AGENT_PORT", "8765"))

app = FastAPI(
    title="AI VLSI LAB — Local EDA Agent",
    version="1.0.0",
    description="Localhost-only token-secured Windows agent for real EDA tool and Vivado GUI execution.",
)


def _require_token(x_agent_token: Optional[str] = Header(default=None, alias="X-Agent-Token")) -> str:
    expected = get_or_create_agent_token()
    if not x_agent_token or not hmac.compare_digest(x_agent_token, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing X-Agent-Token.")
    return x_agent_token


def _detect_cadence_tools(custom_bin_dir: Optional[str] = None) -> Dict[str, Any]:
    """Honest detection of Cadence ASIC tools (never fakes installation)."""
    tool_names = ["genus", "innovus", "xrun", "xcelium"]
    found: Dict[str, str] = {}
    for name in tool_names:
        hit = shutil.which(name)
        if hit and os.path.isfile(hit):
            found[name] = hit
        elif custom_bin_dir:
            cand = Path(custom_bin_dir) / (f"{name}.exe" if os.name == "nt" else name)
            if cand.is_file():
                found[name] = str(cand)
    return {
        "available": len(found) > 0,
        "tools": found,
        "message": (
            f"Detected Cadence tool(s): {', '.join(found.keys())}"
            if found
            else "Cadence tools (Genus / Innovus / Xcelium) are not installed or not detected on this Windows host."
        ),
    }


def _detect_verilator() -> Dict[str, Any]:
    """Honest detection of Verilator linter/simulator if installed."""
    hit = shutil.which("verilator") or shutil.which("verilator_bin")
    return {
        "available": bool(hit and os.path.isfile(hit)),
        "path": hit if hit and os.path.isfile(hit) else None,
        "message": f"Verilator ready ({hit})" if (hit and os.path.isfile(hit)) else "Verilator not installed on PATH.",
    }


def _active_vivado_status(query_version: bool = True):
    settings = load_agent_settings()
    return detect_vivado_toolchain(
        query_version=query_version,
        custom_vivado_path=settings.manual_vivado_path,
    )


def _discover_xpr_projects() -> List[Dict[str, str]]:
    ensure_fpga_output_dirs(DESIGNATED_WORKSPACE)
    projects: List[Dict[str, str]] = []
    for xpr in sorted(DESIGNATED_WORKSPACE.rglob("*.xpr")):
        proj_dir = xpr.parent
        projects.append(
            {
                "name": xpr.stem,
                "xpr_path": str(xpr.resolve()),
                "project_dir": str(proj_dir.resolve()),
                "has_synth_dcp": str((proj_dir / "synth.dcp").is_file()),
                "has_impl_dcp": str((proj_dir / "impl.dcp").is_file()),
            }
        )
    return projects


class VivadoPathConfigRequest(BaseModel):
    vivado_path: Optional[str] = None
    cadence_bin_dir: Optional[str] = None


class CompileRequest(BaseModel):
    rtl_code: str
    rtl_filename: str = "design.v"
    extra_rtl_files: List[List[str]] = []
    top_module: Optional[str] = None


class SimulateRequest(BaseModel):
    rtl_code: str
    tb_code: str
    rtl_filename: str = "design.v"
    tb_filename: str = "testbench.v"
    extra_rtl_files: List[List[str]] = []


class VivadoRunRequest(BaseModel):
    rtl_sources: List[List[str]]  # [[filename, code], ...]
    sim_sources: List[List[str]] = []  # [[tb_filename, tb_code], ...]
    xdc_text: str
    project_name: str
    part_name: str
    top_module: str
    sim_top_module: Optional[str] = None
    run_mode: Literal["project_only", "synth_only", "impl_only", "full_bitstream"] = "full_bitstream"
    timeout_sec: int = Field(default=300, ge=10, le=900)


class VivadoSimulateRequest(BaseModel):
    rtl_sources: List[List[str]]
    sim_sources: List[List[str]]
    xdc_text: str = ""
    project_name: str
    part_name: str
    top_module: str
    sim_top_module: str
    timeout_sec: int = Field(default=300, ge=10, le=900)


class VivadoGuiLaunchRequest(BaseModel):
    action: Literal[
        "open_vivado",
        "open_project",
        "open_synth",
        "open_impl",
        "open_device",
        "open_hw_manager",
        "open_project_folder",
        "open_reports_folder",
    ]
    xpr_path: Optional[str] = None


class HwProgramRequest(BaseModel):
    bitstream_path: str
    confirmed: bool = False


@app.get("/health")
def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "agent": "AI VLSI LAB Local EDA Agent",
        "host": AGENT_HOST,
        "workspace": str(DESIGNATED_WORKSPACE),
    }


@app.get("/tools", dependencies=[Depends(_require_token)])
def get_tools_status() -> Dict[str, Any]:
    settings = load_agent_settings()
    iv = detect_iverilog_toolchain()
    viv = _active_vivado_status(query_version=True)
    cad = _detect_cadence_tools(settings.cadence_bin_dir)
    return {
        "iverilog": {
            "available": iv.is_ready,
            "iverilog_path": iv.iverilog_path,
            "vvp_path": iv.vvp_path,
            "version": iv.iverilog_version,
            "error": iv.error_message,
        },
        "vivado": {
            "available": viv.available,
            "vivado_path": viv.vivado_path,
            "manual_vivado_path": settings.manual_vivado_path,
            "version": viv.version,
            "install_dir": viv.install_dir,
            "error": viv.error_message,
        },
        "cadence": cad,
        "verilator": _detect_verilator(),
        "workspace_dir": str(DESIGNATED_WORKSPACE),
    }


@app.post("/config/vivado-path", dependencies=[Depends(_require_token)])
def set_vivado_path(req: VivadoPathConfigRequest) -> Dict[str, Any]:
    settings = load_agent_settings()
    if req.vivado_path is not None:
        if req.vivado_path.strip() == "":
            settings.manual_vivado_path = None
        else:
            try:
                validated = validate_manual_vivado_path(req.vivado_path)
            except (ValueError, FileNotFoundError) as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            settings.manual_vivado_path = str(validated) if validated else None
    if req.cadence_bin_dir is not None:
        settings.cadence_bin_dir = req.cadence_bin_dir.strip() or None
    save_agent_settings(settings)
    viv = _active_vivado_status(query_version=True)
    return {
        "saved": True,
        "manual_vivado_path": settings.manual_vivado_path,
        "vivado_available": viv.available,
        "vivado_path": viv.vivado_path,
        "version": viv.version,
        "error": viv.error_message,
    }


@app.get("/vivado/projects", dependencies=[Depends(_require_token)])
def list_vivado_projects() -> Dict[str, Any]:
    return {"workspace": str(DESIGNATED_WORKSPACE), "projects": _discover_xpr_projects()}


@app.post("/eda/compile", dependencies=[Depends(_require_token)])
def api_compile(req: CompileRequest) -> Dict[str, Any]:
    iv = detect_iverilog_toolchain()
    extras = [(item[0], item[1]) for item in req.extra_rtl_files if len(item) == 2 and item[1].strip()]
    res = compile_rtl(
        req.rtl_code,
        req.rtl_filename,
        toolchain=iv,
        extra_sources=extras or None,
        top_module=req.top_module or None,
    )
    return {
        "success": res.success,
        "return_code": res.return_code,
        "stdout": res.stdout,
        "stderr": res.stderr,
        "duration_ms": res.duration_ms,
        "timed_out": res.timed_out,
        "toolchain_missing": res.toolchain_missing,
        "warnings": res.warnings,
        "safety_blocked": res.safety_blocked,
    }


@app.post("/eda/simulate", dependencies=[Depends(_require_token)])
def api_simulate(req: SimulateRequest) -> Dict[str, Any]:
    iv = detect_iverilog_toolchain()
    extras = [(item[0], item[1]) for item in req.extra_rtl_files if len(item) == 2 and item[1].strip()]
    res = simulate_rtl_and_testbench(
        req.rtl_code,
        req.tb_code,
        req.rtl_filename,
        req.tb_filename,
        toolchain=iv,
        extra_sources=extras or None,
    )
    return {
        "success": res.success,
        "return_code": res.return_code,
        "stdout": res.stdout,
        "stderr": res.stderr,
        "duration_ms": res.duration_ms,
        "timed_out": res.timed_out,
        "vcd_content": res.vcd_content,
        "compile_result": {
            "success": res.compile_result.success,
            "return_code": res.compile_result.return_code,
            "stdout": res.compile_result.stdout,
            "stderr": res.compile_result.stderr,
            "duration_ms": res.compile_result.duration_ms,
            "warnings": res.compile_result.warnings,
            "toolchain_missing": res.compile_result.toolchain_missing,
            "safety_blocked": res.compile_result.safety_blocked,
        },
    }


@app.post("/vivado/run", dependencies=[Depends(_require_token)])
def api_vivado_run(req: VivadoRunRequest) -> Dict[str, Any]:
    viv = _active_vivado_status(query_version=False)
    sources = [(item[0], item[1]) for item in req.rtl_sources if len(item) == 2]
    sim_srcs = [(item[0], item[1]) for item in req.sim_sources if len(item) == 2]
    if not sources:
        raise HTTPException(status_code=400, detail="At least one RTL source file is required.")
    res = run_vivado_flow(
        rtl_sources=sources,
        xdc_text=req.xdc_text,
        project_name=req.project_name,
        part_name=req.part_name,
        top_module=req.top_module,
        run_mode=req.run_mode,
        timeout_sec=req.timeout_sec,
        base_dir=DESIGNATED_WORKSPACE,
        vivado_status=viv,
        sim_sources=sim_srcs or None,
        sim_top_module=req.sim_top_module,
    )
    return {
        "success": res.success,
        "stage_reached": res.stage_reached,
        "stages": [{"key": s.key, "label": s.label, "status": s.status.value, "message": s.message} for s in res.stages],
        "return_code": res.return_code,
        "stdout": res.stdout,
        "stderr": res.stderr,
        "log_path": res.log_path,
        "project_file_path": res.project_file_path,
        "script_path": res.script_path,
        "bitstream_path": res.bitstream_path,
        "bitstream_exists": res.bitstream_exists,
        "warnings": res.warnings,
        "errors": res.errors,
        "duration_sec": res.duration_sec,
        "timed_out": res.timed_out,
        "utilization_synth": res.utilization_synth.__dict__ if res.utilization_synth else None,
        "utilization_impl": res.utilization_impl.__dict__ if res.utilization_impl else None,
        "timing": res.timing.__dict__ if res.timing else None,
        "power": res.power.__dict__ if res.power else None,
    }


@app.post("/vivado/simulate", dependencies=[Depends(_require_token)])
def api_vivado_simulate(req: VivadoSimulateRequest) -> Dict[str, Any]:
    viv = _active_vivado_status(query_version=False)
    rtl_srcs = [(item[0], item[1]) for item in req.rtl_sources if len(item) == 2]
    sim_srcs = [(item[0], item[1]) for item in req.sim_sources if len(item) == 2]
    if not rtl_srcs or not sim_srcs:
        raise HTTPException(status_code=400, detail="Both RTL sources and simulation testbench sources are required.")
    return run_vivado_simulation(
        rtl_sources=rtl_srcs,
        sim_sources=sim_srcs,
        project_name=req.project_name,
        part_name=req.part_name,
        top_module=req.top_module,
        sim_top_module=req.sim_top_module,
        xdc_text=req.xdc_text,
        timeout_sec=req.timeout_sec,
        base_dir=DESIGNATED_WORKSPACE,
        vivado_status=viv,
    )


def _build_gui_startup_tcl(action: str, xpr_file: Optional[Path]) -> Path:
    """Generate a validated Vivado GUI startup Tcl script inside `fpga_output/scripts/`."""
    dirs = ensure_fpga_output_dirs(DESIGNATED_WORKSPACE)
    tcl_path = dirs["scripts"] / f"launch_gui_{action}.tcl"
    lines: List[str] = [f"# AI VLSI LAB Vivado GUI Launch Script ({action})"]

    if action == "open_hw_manager":
        lines += [
            "if {[catch {open_hw_manager}]} { open_hw }",
            "catch {connect_hw_server}",
            "catch {open_hw_target}",
        ]
    elif xpr_file is not None:
        proj_dir = xpr_file.parent
        xpr_posix = xpr_file.as_posix()
        synth_dcp = proj_dir / "synth.dcp"
        impl_dcp = proj_dir / "impl.dcp"

        lines.append(f"open_project {{{xpr_posix}}}")
        if action == "open_synth":
            if synth_dcp.is_file():
                lines.append(f"open_checkpoint {{{synth_dcp.as_posix()}}}")
            else:
                lines.append("catch {open_run synth_1}")
        elif action in {"open_impl", "open_device"}:
            if impl_dcp.is_file():
                lines.append(f"open_checkpoint {{{impl_dcp.as_posix()}}}")
            else:
                lines.append("catch {open_run impl_1}")
            if action == "open_device":
                lines.append("catch {show_objects -name device_cells [get_cells -quiet]}")

    lines.append("start_gui")
    tcl_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return tcl_path


@app.post("/vivado/launch-gui", dependencies=[Depends(_require_token)])
def launch_vivado_gui(req: VivadoGuiLaunchRequest) -> Dict[str, Any]:
    """Launch the real Xilinx Vivado desktop GUI or open validated workspace folders."""
    dirs = ensure_fpga_output_dirs(DESIGNATED_WORKSPACE)

    # Folder shortcuts (Windows Explorer strictly on designated subdirectories)
    if req.action in {"open_project_folder", "open_reports_folder"}:
        target_dir = dirs["vivado_project"] if req.action == "open_project_folder" else dirs["reports"]
        if req.action == "open_project_folder" and req.xpr_path:
            try:
                xpr = validate_workspace_path(req.xpr_path, must_exist=True, expected_suffix=".xpr")
                target_dir = xpr.parent
            except (PermissionError, ValueError, FileNotFoundError) as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        try:
            proc = subprocess.Popen(["explorer.exe", str(target_dir)], shell=False)
            return {
                "launched": True,
                "action": req.action,
                "pid": proc.pid,
                "target": str(target_dir),
                "message": f"Opened folder `{target_dir}` in Windows Explorer.",
            }
        except OSError as exc:
            return {"launched": False, "action": req.action, "error": f"Failed to open folder: {exc}"}

    viv = _active_vivado_status(query_version=False)
    if not viv.available or not viv.vivado_path:
        return {
            "launched": False,
            "action": req.action,
            "vivado_available": False,
            "error": "Vivado is not installed or its location could not be detected.",
        }

    xpr_file: Optional[Path] = None
    if req.action in {"open_project", "open_synth", "open_impl", "open_device"}:
        if not req.xpr_path:
            discovered = _discover_xpr_projects()
            if not discovered:
                return {
                    "launched": False,
                    "action": req.action,
                    "vivado_available": True,
                    "error": "No `.xpr` Vivado project found inside `fpga_output/vivado_project/`. Generate or synthesize a project first.",
                }
            req.xpr_path = discovered[0]["xpr_path"]

    if req.xpr_path:
        try:
            xpr_file = validate_workspace_path(req.xpr_path, must_exist=True, expected_suffix=".xpr")
        except (PermissionError, ValueError, FileNotFoundError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    tcl_script = _build_gui_startup_tcl(req.action, xpr_file)
    log_path = dirs["logs"] / f"vivado_gui_{req.action}.log"
    jou_path = dirs["logs"] / f"vivado_gui_{req.action}.jou"

    cmd = [
        viv.vivado_path,
        "-mode",
        "gui",
        "-journal",
        str(jou_path),
        "-log",
        str(log_path),
        "-source",
        str(tcl_script),
    ]

    try:
        creation_flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
        proc = subprocess.Popen(
            cmd,
            cwd=str(dirs["root"]),
            shell=False,
            creationflags=creation_flags if os.name == "nt" else 0,
        )
        time.sleep(0.4)
        early_rc = proc.poll()
        if early_rc is not None and early_rc != 0:
            return {
                "launched": False,
                "action": req.action,
                "vivado_available": True,
                "error": f"Vivado GUI exited immediately with code {early_rc}. Check log `{log_path}`.",
            }
        return {
            "launched": True,
            "action": req.action,
            "vivado_available": True,
            "pid": proc.pid,
            "project_path": str(xpr_file) if xpr_file else None,
            "script_path": str(tcl_script),
            "message": f"Launched real Xilinx Vivado GUI (PID {proc.pid}) for `{req.action}`.",
        }
    except OSError as exc:
        return {
            "launched": False,
            "action": req.action,
            "vivado_available": True,
            "error": f"Failed to launch Vivado executable: {exc}",
        }


@app.post("/vivado/hw-detect", dependencies=[Depends(_require_token)])
def api_hw_detect() -> Dict[str, Any]:
    viv = _active_vivado_status(query_version=False)
    res = detect_hardware_targets(vivado_status=viv, base_dir=DESIGNATED_WORKSPACE)
    return {
        "success": res.success,
        "targets": res.targets,
        "devices": res.devices,
        "message": res.message,
        "stdout": res.stdout,
        "stderr": res.stderr,
    }


@app.post("/vivado/hw-program", dependencies=[Depends(_require_token)])
def api_hw_program(req: HwProgramRequest) -> Dict[str, Any]:
    if not req.confirmed:
        raise HTTPException(
            status_code=400,
            detail="Explicit confirmation (`confirmed=true`) is required before programming FPGA hardware.",
        )
    try:
        bit_file = validate_workspace_path(req.bitstream_path, must_exist=True, expected_suffix=".bit")
    except (PermissionError, ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    viv = _active_vivado_status(query_version=False)
    res = program_fpga_device(bitstream_path=bit_file, confirmed=True, vivado_status=viv, base_dir=DESIGNATED_WORKSPACE)
    return {
        "success": res.success,
        "programmed": res.programmed,
        "message": res.message,
        "stdout": res.stdout,
        "stderr": res.stderr,
    }


def main() -> None:
    import uvicorn

    get_or_create_agent_token()
    uvicorn.run("agent.main:app", host=AGENT_HOST, port=AGENT_PORT, reload=False)


if __name__ == "__main__":
    main()
