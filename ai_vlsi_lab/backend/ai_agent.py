"""Single Central Autonomous AI VLSI Debugging Agent.

Design Guarantees:
- ONE central AI agent (`UniversalVlsiAgent`) controls the entire RTL understanding,
  compilation, functional debugging, testbench generation, iterative correction, and
  verification workflow. No multi-agent handoffs or parallel competing LLMs.
- Uses ONLY the user's real configured LLM API (`gemini`, `openai`, or `ollama`) via
  `backend.ai_service` — ZERO hardcoded or simulated AI fallback responses.
- Verification PASS/FAIL comes strictly from real `iverilog` + `vvp` execution and
  objective assertion evaluation, NEVER from the LLM alone.
"""

from __future__ import annotations

import copy
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import httpx

from backend.ai_service import (
    _extract_json_from_llm_text,
    compute_code_diff,
    extract_expected_output_hint,
    get_public_ai_status,
    load_ai_settings,
)
from backend.hdl_analyzer import analyze_hdl_static, extract_rtl_parameters, validate_testbench_against_rtl
from src.models import CompileResult, SimulationResult, VerificationStatus
from src.vcd_parser import parse_vcd
from src.verifier import evaluate_verification
from src.verilog_runner import sanitize_verilog_filename
from src.xdc_manager import extract_module_names, extract_rtl_ports

VALID_AGENT_STATUSES = [
    "Reading RTL",
    "Understanding design",
    "Compiling RTL",
    "Analyzing compiler errors",
    "Running simulation",
    "Analyzing functional mismatch",
    "Generating correction",
    "Applying correction",
    "Recompiling",
    "Re-running simulation",
    "Verifying",
    "Verified",
    "Failed",
    "Needs User Input",
]

_IVERILOG_MARKER_RE = re.compile(
    r"^([^:\n]+\.s?v):(\d+):\s*(error|warning|syntax error)?\s*:?\s*(.+)$",
    re.IGNORECASE,
)


def parse_iverilog_markers(
    stderr_text: str,
    rtl_filename: str,
    tb_filename: str,
    extra_filenames: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Extract structured line markers across primary RTL, extra RTL modules, and testbench."""
    markers: List[Dict[str, Any]] = []
    rtl_base = sanitize_verilog_filename(rtl_filename, "design.v").lower()
    tb_base = sanitize_verilog_filename(tb_filename, "testbench.v").lower()
    extra_set = {sanitize_verilog_filename(f, f).lower() for f in (extra_filenames or [])}

    for raw in (stderr_text or "").splitlines():
        line_s = raw.strip()
        if not line_s:
            continue
        m = _IVERILOG_MARKER_RE.match(line_s)
        if not m:
            continue
        fname, line_str, sev_raw, msg = m.groups()
        severity = "warning" if (sev_raw and "warning" in sev_raw.lower()) else "error"
        f_low = fname.lower()
        if f_low == tb_base and f_low != rtl_base:
            target = "tb"
        elif f_low in extra_set and f_low != rtl_base:
            target = "rtl"
        else:
            target = "rtl"
        markers.append(
            {
                "file": target,
                "filename": fname,
                "line": max(1, int(line_str)),
                "severity": severity,
                "message": msg.strip(),
                "raw": line_s,
            }
        )
    return markers


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _scrub_secrets(text: str, cfg: Dict[str, Any]) -> str:
    cleaned = str(text)
    for key_field in ("gemini_api_key", "openai_api_key"):
        secret = (cfg.get(key_field) or "").strip()
        if secret:
            cleaned = cleaned.replace(secret, "***REDACTED***")
    return cleaned


def _describe_all_modules(working: Dict[str, Any]) -> Dict[str, Any]:
    """Inspect project files, module declarations, and port interfaces cleanly."""
    rtl_files = [(working["rtl_filename"], working["rtl_code"])]
    for ef in working.get("extra_files", []):
        if ef.get("role", "rtl") == "rtl" and ef.get("filename"):
            rtl_files.append((ef["filename"], ef.get("code", "")))

    modules_info: List[Dict[str, Any]] = []
    all_mod_names: List[str] = []
    for fname, code in rtl_files:
        for mod in extract_module_names(code or ""):
            if mod not in all_mod_names:
                all_mod_names.append(mod)
            ports = extract_rtl_ports(code or "", top_module=mod)
            modules_info.append(
                {
                    "file": fname,
                    "module": mod,
                    "ports": [
                        f"{p.direction} [{p.msb}:{p.lsb}] {p.name}" if p.width > 1 else f"{p.direction} {p.name}"
                        for p in ports
                    ],
                }
            )
    top_mod = working.get("top_module") or (all_mod_names[0] if all_mod_names else "")
    return {
        "files": [f for f, _ in rtl_files] + ([working["tb_filename"]] if working.get("tb_code", "").strip() else []),
        "rtl_files": rtl_files,
        "modules": modules_info,
        "discovered_modules": all_mod_names,
        "top_module": top_mod,
    }


def _snapshot_from_project(proj: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "rtl_filename": proj.get("rtl_filename", "design.v"),
        "rtl_code": proj.get("rtl_code", ""),
        "tb_filename": proj.get("tb_filename", "testbench.v"),
        "tb_code": proj.get("tb_code", ""),
        "extra_files": copy.deepcopy(proj.get("extra_files") or []),
        "top_module": proj.get("top_module", ""),
        "design_requirements": proj.get("design_requirements") or proj.get("description") or "",
        "expected_output": proj.get("expected_output", ""),
    }


class UniversalVlsiAgent:
    """THE single central autonomous AI VLSI agent controlling debugging, tools, and verification."""

    def __init__(self, db: Any, agent_client: Any, workspaces_root: Path) -> None:
        self.db = db
        self.agent_client = agent_client
        self.workspaces_root = Path(workspaces_root)
        self._on_stream_chunk: Optional[Callable[[int], None]] = None

    # ------------------------------------------------------------------
    # Single Real LLM Provider Interface (no secondary agents, no fakes)
    # ------------------------------------------------------------------
    def _call_llm_json(self, provider: str, model_name: str, cfg: Dict[str, Any], prompt: str) -> Dict[str, Any]:
        if provider == "gemini":
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
            }
            with httpx.Client(timeout=60.0) as client:
                r = client.post(url, headers={"x-goog-api-key": cfg["gemini_api_key"]}, json=payload)
                if r.status_code == 429:
                    raise RuntimeError("Rate limit (HTTP 429) exceeded on Gemini API. Wait briefly and retry.")
                r.raise_for_status()
                text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                return _extract_json_from_llm_text(text)

        if provider == "openai":
            url = "https://api.openai.com/v1/chat/completions"
            payload = {
                "model": model_name,
                "response_format": {"type": "json_object"},
                "temperature": 0.1,
                "messages": [{"role": "user", "content": prompt}],
            }
            with httpx.Client(timeout=60.0) as client:
                r = client.post(url, headers={"Authorization": f"Bearer {cfg['openai_api_key']}"}, json=payload)
                if r.status_code == 429:
                    raise RuntimeError("Rate limit (HTTP 429) exceeded on OpenAI API. Wait briefly and retry.")
                r.raise_for_status()
                text = r.json()["choices"][0]["message"]["content"]
                return _extract_json_from_llm_text(text)

        if provider == "ollama":
            url = f"{cfg['ollama_url'].rstrip('/')}/api/chat"
            payload = {
                "model": model_name,
                "stream": True,
                "keep_alive": "15m",
                "options": {
                    "temperature": 0.1,
                    "num_predict": 1600,
                    "num_ctx": 8192,
                    "stop": ["\n\n\n\n", "          \n"],
                },
                "messages": [{"role": "user", "content": prompt}],
            }
            chunks: List[str] = []
            total_chars = 0
            last_report = 0
            ws_streak = 0
            with httpx.Client(timeout=httpx.Timeout(120.0, connect=10.0, read=60.0)) as client:
                with client.stream("POST", url, json=payload) as r:
                    r.raise_for_status()
                    for raw_line in r.iter_lines():
                        if not raw_line:
                            continue
                        obj = json.loads(raw_line)
                        piece = ((obj.get("message") or {}).get("content")) or ""
                        if piece:
                            if not piece.strip():
                                ws_streak += 1
                                if ws_streak > 24:
                                    break
                            else:
                                ws_streak = 0
                            chunks.append(piece)
                            total_chars += len(piece)
                            if self._on_stream_chunk and total_chars - last_report >= 120:
                                last_report = total_chars
                                try:
                                    self._on_stream_chunk(total_chars)
                                except Exception:
                                    pass
                        if obj.get("done") or total_chars > 18000:
                            break
            return _extract_json_from_llm_text("".join(chunks))

        raise ValueError(f"Unsupported AI_PROVIDER `{provider}`")

    def _validate_ai_ready(self) -> Optional[str]:
        status = get_public_ai_status()
        if not status["configured"]:
            return status["message"]
        return None

    def _sync_working_dir(self, project_id: int, working: Dict[str, Any], log_line: str) -> None:
        ws = (self.workspaces_root / f"project_{project_id}" / "working_copy").resolve()
        ws.mkdir(parents=True, exist_ok=True)
        (ws / "logs").mkdir(exist_ok=True)
        (ws / sanitize_verilog_filename(working["rtl_filename"], "design.v")).write_text(
            working.get("rtl_code", ""), encoding="utf-8"
        )
        for ef in working.get("extra_files", []):
            if ef.get("filename"):
                (ws / sanitize_verilog_filename(ef["filename"], "module.v")).write_text(
                    ef.get("code", ""), encoding="utf-8"
                )
        if working.get("tb_code", "").strip():
            (ws / sanitize_verilog_filename(working["tb_filename"], "testbench.v")).write_text(
                working["tb_code"], encoding="utf-8"
            )
        with (ws / "logs" / "agent.log").open("a", encoding="utf-8") as fh:
            fh.write(f"[{_utc_now()}] {log_line}\n")

    # ------------------------------------------------------------------
    # Controlled Engineering Tool Execution
    # ------------------------------------------------------------------
    def _tool_compile_and_simulate(
        self,
        working: Dict[str, Any],
        tool_calls: List[Dict[str, Any]],
        run_sim: bool = True,
    ) -> Dict[str, Any]:
        rtl_fn = working["rtl_filename"]
        rtl_code = working["rtl_code"]
        tb_fn = working["tb_filename"]
        tb_code = working.get("tb_code") or ""
        extra_rtl = [
            [ef["filename"], ef["code"]]
            for ef in working.get("extra_files", [])
            if ef.get("role", "rtl") == "rtl" and (ef.get("code") or "").strip()
        ]
        extra_names = [ef["filename"] for ef in working.get("extra_files", []) if ef.get("filename")]
        top_mod = working.get("top_module") or None

        # Static synthesizability & structural analysis before/alongside compilation
        all_rtl_pairs = [(rtl_fn, rtl_code)] + [(e[0], e[1]) for e in extra_rtl]
        static_report = analyze_hdl_static(all_rtl_pairs)
        static_issues = static_report.get("issues", [])
        static_errors = [i for i in static_issues if i.get("severity") == "error"]
        static_markers = [
            {
                "file": i["file"],
                "line": i["line"],
                "column": 1,
                "severity": i["severity"],
                "message": f"[{i['code']}] {i['message']} Hint: {i['hint']}",
            }
            for i in static_issues
        ]
        static_err_log = "\n".join(
            f"{i['file']}:{i['line']}: error: [{i['code']}] {i['message']} ({i['hint']})"
            for i in static_errors
        )
        tool_calls.append(
            {
                "tool": "run_static_analysis",
                "timestamp": _utc_now(),
                "success": bool(static_report.get("clean", True)),
                "summary": (
                    f"static check: {static_report.get('error_count', 0)} error(s), "
                    f"{static_report.get('warning_count', 0)} warning(s)"
                ),
                "output": (
                    static_err_log
                    or "\n".join(
                        f"{i['file']}:{i['line']}: warning: [{i['code']}] {i['message']}"
                        for i in static_issues
                    )
                    or "No synthesizability hazards detected."
                )[:1200],
            }
        )

        # Compile step
        comp_raw = self.agent_client.compile_rtl(
            rtl_code,
            rtl_fn,
            extra_rtl_files=extra_rtl,
            top_module=None if tb_code.strip() else top_mod,
        )
        comp_obj = CompileResult(
            success=bool(comp_raw["success"]),
            return_code=comp_raw["return_code"],
            stdout=comp_raw.get("stdout", ""),
            stderr=comp_raw.get("stderr", ""),
            duration_ms=comp_raw.get("duration_ms", 0.0),
            timed_out=comp_raw.get("timed_out", False),
            toolchain_missing=comp_raw.get("toolchain_missing", False),
            warnings=comp_raw.get("warnings", []),
            safety_blocked=comp_raw.get("safety_blocked", False),
        )
        markers = parse_iverilog_markers(comp_obj.stderr, rtl_fn, tb_fn, extra_names) + static_markers
        combined_compile_stderr = "\n".join(x for x in (comp_obj.stderr.strip(), static_err_log) if x).strip()
        effective_compile_ok = bool(comp_obj.success) and not static_errors
        tool_calls.append(
            {
                "tool": "run_iverilog_compile",
                "timestamp": _utc_now(),
                "success": comp_obj.success,
                "summary": f"iverilog compile {'PASS' if comp_obj.success else 'FAIL'} ({len(markers)} markers, {comp_obj.duration_ms}ms)",
                "output": (combined_compile_stderr or comp_obj.stdout or "Clean compile.")[:1200],
            }
        )

        if not comp_obj.success or static_errors or not run_sim or not tb_code.strip():
            ver = evaluate_verification(compile_result=comp_obj)
            ver_status_label = (
                "FAILED"
                if (not comp_obj.success or static_errors)
                else "INCOMPLETE"
            )
            detail_msg = ver.details
            if static_errors and comp_obj.success:
                detail_msg = (
                    f"Static synthesizability check found {len(static_errors)} blocking issue(s) "
                    f"(e.g. {static_errors[0]['code']} on {static_errors[0]['file']}:{static_errors[0]['line']})."
                )
            elif comp_obj.success and not tb_code.strip():
                detail_msg = "No testbench provided — add or let the agent generate a testbench to verify functionality."
            return {
                "compile_passed": effective_compile_ok,
                "simulation_passed": False,
                "compilation_label": "PASS" if effective_compile_ok else "FAIL",
                "simulation_label": "NOT_RUN" if (not comp_obj.success or static_errors or not tb_code.strip()) else "FAIL",
                "verification_label": ver_status_label,
                "raw_status": "FAIL" if static_errors else ver.status.value,
                "passed_count": ver.passed_count,
                "failed_count": ver.failed_count,
                "total_checks": ver.total_checks,
                "details": detail_msg,
                "markers": markers,
                "compile_stderr": combined_compile_stderr,
                "sim_stdout": "",
                "sim_stderr": "",
                "vcd": {"available": False, "signals": [], "rows": []},
                "case_results": [],
                "has_testbench": bool(tb_code.strip()),
                "static_analysis": static_report,
            }

        # Run real VVP simulation
        sim_raw = self.agent_client.simulate(
            rtl_code,
            tb_code,
            rtl_fn,
            tb_fn,
            extra_rtl_files=extra_rtl,
        )
        s_comp = sim_raw["compile_result"]
        s_comp_obj = CompileResult(
            success=bool(s_comp["success"]),
            return_code=s_comp["return_code"],
            stdout=s_comp.get("stdout", ""),
            stderr=s_comp.get("stderr", ""),
            duration_ms=s_comp.get("duration_ms", 0.0),
            warnings=s_comp.get("warnings", []),
        )
        sim_obj = SimulationResult(
            success=bool(sim_raw["success"]),
            compile_result=s_comp_obj,
            return_code=sim_raw["return_code"],
            stdout=sim_raw.get("stdout", ""),
            stderr=sim_raw.get("stderr", ""),
            duration_ms=sim_raw.get("duration_ms", 0.0),
            timed_out=sim_raw.get("timed_out", False),
            vcd_content=sim_raw.get("vcd_content"),
        )
        ver = evaluate_verification(s_comp_obj, sim_obj)
        all_markers = parse_iverilog_markers(s_comp_obj.stderr or comp_obj.stderr, rtl_fn, tb_fn, extra_names) + static_markers
        parsed_vcd = parse_vcd(sim_obj.vcd_content) if sim_obj.vcd_content else None

        is_verified = (
            ver.status == VerificationStatus.PASS
            and ver.compile_passed
            and ver.simulation_ran
            and ver.passed_count > 0
            and ver.failed_count == 0
            and not static_errors
        )
        ver_label = (
            "VERIFIED"
            if is_verified
            else ("INCOMPLETE" if ver.status == VerificationStatus.INCONCLUSIVE else "FAILED")
        )
        tool_calls.append(
            {
                "tool": "run_vvp_simulation",
                "timestamp": _utc_now(),
                "success": is_verified,
                "summary": (
                    f"vvp sim compile={'PASS' if s_comp_obj.success else 'FAIL'}, "
                    f"verdict={ver_label} ({ver.passed_count} passed, {ver.failed_count} failed)"
                ),
                "output": (sim_obj.stdout or sim_obj.stderr or s_comp_obj.stderr or "")[:1500],
            }
        )
        return {
            "compile_passed": s_comp_obj.success and not static_errors,
            "simulation_passed": bool(sim_obj.success),
            "compilation_label": "PASS" if (s_comp_obj.success and not static_errors) else "FAIL",
            "simulation_label": "PASS" if (s_comp_obj.success and sim_obj.success) else "FAIL",
            "verification_label": ver_label,
            "raw_status": ver.status.value,
            "passed_count": ver.passed_count,
            "failed_count": ver.failed_count,
            "total_checks": ver.total_checks,
            "details": ver.details,
            "markers": all_markers,
            "compile_stderr": "\n".join(x for x in ((s_comp_obj.stderr or comp_obj.stderr).strip(), static_err_log) if x).strip(),
            "sim_stdout": sim_obj.stdout,
            "sim_stderr": sim_obj.stderr,
            "vcd": {
                "available": bool(parsed_vcd and parsed_vcd.signals),
                "timescale": parsed_vcd.timescale if parsed_vcd else "",
                "signals": parsed_vcd.signals if parsed_vcd else [],
                "rows": parsed_vcd.rows if parsed_vcd else [],
            },
            "case_results": [c.__dict__ for c in ver.case_results],
            "has_testbench": True,
            "static_analysis": static_report,
        }

    # ------------------------------------------------------------------
    # Build Single-Agent Reasoning Prompt with Complete Context & History
    # ------------------------------------------------------------------
    def _build_agent_prompt(
        self,
        working: Dict[str, Any],
        struct_info: Dict[str, Any],
        obs: Dict[str, Any],
        attempt: int,
        max_retries: int,
        prior_attempts: List[Dict[str, Any]],
        user_guidance: str = "",
        mode: str = "autonomous",
    ) -> str:
        # Relevant-context trimming: send full numbered code for primary RTL, files with markers,
        # or small projects (<= 2 RTL files); send concise module/port outline for clean secondary files
        marker_files = {str(m.get("file") or "") for m in obs.get("markers", []) if m.get("file")}
        rtl_list = struct_info["rtl_files"]
        primary_fn = rtl_list[0][0] if rtl_list else ""
        rtl_blocks = []
        for fname, code in rtl_list:
            code_str = code or ""
            include_full = (len(rtl_list) <= 2) or (fname == primary_fn) or (fname in marker_files) or (len(code_str.splitlines()) <= 90)
            if include_full:
                numbered = "\n".join(f"{i:4d}: {ln}" for i, ln in enumerate(code_str.splitlines(), start=1))
                rtl_blocks.append(f"--- FILE: {fname} ---\n```verilog\n{numbered}\n```")
            else:
                mod_summaries = [m for m in struct_info.get("modules", []) if m.get("file") == fname]
                rtl_blocks.append(
                    f"--- FILE (interface summary, no compile markers): {fname} ({len(code_str.splitlines())} lines) ---\n"
                    f"{json.dumps(mod_summaries, indent=2)}"
                )

        tb_numbered = "\n".join(
            f"{i:4d}: {ln}" for i, ln in enumerate((working.get("tb_code") or "").splitlines(), start=1)
        )
        exp_hint = working.get("expected_output") or extract_expected_output_hint(
            working.get("tb_code", ""), obs.get("sim_stdout", "")
        )
        prior_text = "\n".join(
            f"- Attempt {p['attempt']}: action={p.get('action')}, summary={p.get('summary')}, result={p.get('result_verdict')}"
            for p in prior_attempts[-4:]
        )
        static_rep = obs.get("static_analysis") or {}
        static_issues = static_rep.get("issues") or []
        static_text = "\n".join(
            f"- [{i['severity'].upper()}][{i['code']}] {i['file']}:{i['line']} — {i['message']} (Fix hint: {i['hint']})"
            for i in static_issues[:12]
        ) or "(No static synthesizability warnings/errors)"

        return (
            "You are ONE single central AI VLSI Verification & Debugging Agent operating inside AI VLSI LAB.\n"
            "You directly control the RTL static analyzer, compilation (Icarus Verilog -g2012), simulation (VVP), testbench verification, and code repair workflow.\n"
            "Analyze ANY user Verilog or SystemVerilog RTL (combinational, sequential, FSMs, ALUs, MAC, UART, SPI, I2C, FIFO/LIFO, RAM/ROM, DSP/filters, pipelined/systolic/RISC-V/crypto, multi-module).\n"
            "Do NOT assume a 4-bit adder or fixed template; reason strictly from the actual files, interfaces, requirements, static checks, and real compiler/simulation outputs below.\n"
            "Synthesizability rules you MUST enforce: never put non-reset data/enable signals inside `always @(posedge clk or ...)`; keep combinational `always @(*)` / `always_comb` free of unintended latches (assign defaults or add `default:` in `case`); use `<=` in clocked blocks and `=` in combinational blocks; ensure signal widths and signed/unsigned arithmetic avoid accidental truncation.\n"
            "Never declare verification PASS yourself; actual static analyzer + `iverilog` + `vvp` decides PASS/FAIL after your edit.\n"
            "Preserve design intent, make minimal surgical edits, avoid changing unrelated modules, and preserve/fix testbench vs RTL appropriately.\n\n"
            "If requirements are contradictory/missing OR the design uses an unsupported construct or hardware issue that CANNOT be auto-fixed cleanly, set:\n"
            '  `action`: "request_user_input" (if clarifying specs/expected outputs are needed) or "cannot_fix" (if unfixable), and explain truthfully.\n'
            "If no testbench exists and you have enough requirements/ports/expected behavior, generate a clean independent-oracle self-checking Verilog testbench (`PASS` / `FAIL` per vector + `VERIFICATION: PASS/FAIL`) via `tb_update` and `action`: \"generate_testbench\".\n\n"
            "Return ONLY valid JSON with this exact schema:\n"
            "{\n"
            '  "bug_location": "rtl | testbench | both | missing_testbench | requirements_needed | unfixable",\n'
            '  "action": "modify_code | generate_testbench | request_user_input | cannot_fix",\n'
            '  "root_cause": "precise technical diagnosis",\n'
            '  "simple_explanation": "clear explanation in plain English",\n'
            '  "suggested_fix_summary": "concise summary of the changes made",\n'
            '  "relevant_lines": [1, 2],\n'
            '  "rtl_updates": { "filename.v": "COMPLETE corrected file content" },\n'
            '  "tb_update": null or "COMPLETE corrected/generated testbench content",\n'
            '  "why_it_works": "technical rationale",\n'
            '  "possible_side_effects": "side effects, bit-width or port compatibility notes",\n'
            '  "question_for_user": "question if action is request_user_input, else empty string"\n'
            "}\n\n"
            f"MODE: {mode} (Attempt {attempt + 1} of {max_retries + 1})\n"
            f"TOP MODULE: {struct_info['top_module']}\n"
            f"DETECTED MODULES & PORTS:\n{json.dumps(struct_info['modules'], indent=2)}\n\n"
            f"USER DESIGN DESCRIPTION & REQUIREMENTS:\n{working.get('design_requirements') or 'Not provided'}\n\n"
            f"USER EXPECTED OUTPUTS:\n{exp_hint}\n\n"
            f"ADDITIONAL USER GUIDANCE / QUESTION:\n{user_guidance or '(None)'}\n\n"
            + "\n\n".join(rtl_blocks)
            + f"\n\n--- TESTBENCH: {working['tb_filename']} ---\n"
            + (f"```verilog\n{tb_numbered}\n```\n" if tb_numbered.strip() else "(None provided)\n")
            + f"\nSTATIC SYNTHESIZABILITY CHECKS:\n{static_text}\n"
            + f"\nACTUAL TOOL RESULTS:\n"
            + f"- Compilation: {obs['compilation_label']}\n"
            + f"- Compiler Logs (iverilog + static):\n```text\n{obs.get('compile_stderr') or '(Clean)'}\n```\n"
            + f"- Simulation: {obs['simulation_label']} (Verdict={obs['verification_label']}, passed={obs['passed_count']}, failed={obs['failed_count']})\n"
            + f"- Simulation Output (vvp):\n```text\n{obs.get('sim_stdout') or obs.get('sim_stderr') or '(Not run / empty)'}\n```\n"
            + (f"\nPREVIOUS ATTEMPTS IN THIS SESSION:\n{prior_text}\n" if prior_text else "")
        )

    # ------------------------------------------------------------------
    # Main Autonomous / Single-Step Debugging Loop
    # ------------------------------------------------------------------
    def execute_run(
        self,
        project_id: int,
        mode: str = "autonomous",
        max_retries: int = 5,
        user_guidance: str = "",
        auto_apply_verified: bool = False,
        existing_run_id: Optional[int] = None,
        override_snapshot: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        proj = self.db.get_project(project_id)
        if not proj:
            raise ValueError(f"Project {project_id} not found.")

        orig = copy.deepcopy(override_snapshot) if override_snapshot else _snapshot_from_project(proj)
        working = copy.deepcopy(orig)

        max_retries = max(1, min(int(max_retries), 10))
        if mode == "interactive":
            effective_retries = 1
        else:
            effective_retries = max_retries

        run_rec = (
            self.db.get_agent_run(existing_run_id)
            if existing_run_id
            else self.db.create_agent_run(project_id, mode=mode, max_retries=effective_retries, original_snapshot=orig)
        )
        assert run_rec is not None
        run_id = run_rec["id"]

        steps: List[Dict[str, Any]] = []
        tool_calls: List[Dict[str, Any]] = []

        def _set_phase(phase: str, note: str = "") -> None:
            self.db.update_agent_run(
                run_id,
                {
                    "status": phase,
                    "current_phase": phase,
                    "steps": steps,
                    "tool_calls": tool_calls,
                    "working_snapshot": working,
                },
            )
            if note:
                self._sync_working_dir(project_id, working, f"[{phase}] {note}")

        # STEP 1: Reading RTL
        _set_phase("Reading RTL", "Reading RTL and testbench files")
        struct_info = _describe_all_modules(working)
        tool_calls.append(
            {
                "tool": "inspect_project_structure",
                "timestamp": _utc_now(),
                "success": True,
                "summary": f"Files={struct_info['files']}, Modules={struct_info['discovered_modules']}, Top={struct_info['top_module']}",
                "output": json.dumps(struct_info["modules"], indent=2)[:1000],
            }
        )

        # STEP 2: Understanding design
        _set_phase("Understanding design", f"Top module `{struct_info['top_module']}` across {len(struct_info['rtl_files'])} RTL file(s)")

        # Check LLM availability early only when needed (still run real compile & sim first!)
        cfg = load_ai_settings()
        ai_err = self._validate_ai_ready()

        last_obs: Dict[str, Any] = {}
        last_diagnosis: Dict[str, Any] = {}
        attempt_history: List[Dict[str, Any]] = []
        final_status = "Failed"

        for attempt in range(effective_retries + 1):
            is_retry = attempt > 0
            # STEP 3 / 11: Compile with real Icarus Verilog
            _set_phase("Recompiling" if is_retry else "Compiling RTL", f"Attempt {attempt}")
            try:
                obs = self._tool_compile_and_simulate(working, tool_calls, run_sim=False)
            except ConnectionError as exc:
                msg = f"Local EDA Agent offline: {exc}"
                steps.append({"attempt": attempt, "phase": "Compiling RTL", "status": "Failed", "summary": msg})
                final_status = "Failed"
                last_diagnosis = {"error_message": msg, "root_cause": msg}
                break

            last_obs = obs
            if not obs["compile_passed"]:
                _set_phase("Analyzing compiler errors", f"{len(obs['markers'])} compiler diagnostic(s)")
            else:
                # STEP 6 / 12: Run simulation if testbench is present
                if working.get("tb_code", "").strip():
                    _set_phase("Re-running simulation" if is_retry else "Running simulation", "Executing VVP simulation")
                    obs = self._tool_compile_and_simulate(working, tool_calls, run_sim=True)
                    last_obs = obs
                    _set_phase("Verifying", f"Verdict={obs['verification_label']} ({obs['passed_count']} passed, {obs['failed_count']} failed)")
                    if obs["verification_label"] == "VERIFIED":
                        final_status = "Verified"
                        steps.append(
                            {
                                "attempt": attempt,
                                "phase": "Verified",
                                "action": "verified",
                                "summary": f"Verified by Icarus Verilog + VVP ({obs['passed_count']} passed, 0 failed).",
                                "result_verdict": "VERIFIED",
                                "verification": {
                                    "compilation": obs["compilation_label"],
                                    "simulation": obs["simulation_label"],
                                    "passed_count": obs["passed_count"],
                                    "failed_count": obs["failed_count"],
                                    "verification": obs["verification_label"],
                                },
                            }
                        )
                        break
                    _set_phase("Analyzing functional mismatch", obs["details"])
                else:
                    _set_phase("Understanding design", "Compilation clean, no testbench present yet")

            # Stop if we reached max retries without passing
            if attempt >= effective_retries:
                final_status = "Failed"
                steps.append(
                    {
                        "attempt": attempt,
                        "phase": "Failed",
                        "action": "retry_limit_reached",
                        "summary": f"Reached retry limit ({effective_retries} repair attempt(s)) without passing verification.",
                        "result_verdict": obs.get("verification_label", "FAILED"),
                    }
                )
                break

            # Cannot proceed to AI repair without configured LLM
            if ai_err:
                final_status = "Failed"
                last_diagnosis = {
                    "error_message": ai_err,
                    "root_cause": ai_err,
                    "simple_explanation": "AI Agent Disconnected — connect a valid Gemini, OpenAI, or Ollama provider.",
                }
                steps.append(
                    {
                        "attempt": attempt,
                        "phase": "Failed",
                        "action": "ai_not_configured",
                        "summary": ai_err,
                        "result_verdict": obs.get("verification_label", "FAILED"),
                    }
                )
                break

            # Single Interactive Compile/Verify mode: if mode == "interactive", we invoke AI ONCE to propose fix without mutating or looping blindly, OR in autonomous we iterate!
            _set_phase("Generating correction", f"Calling {cfg['provider']} ({cfg['model_name']})")
            prompt = self._build_agent_prompt(
                working=working,
                struct_info=struct_info,
                obs=obs,
                attempt=attempt,
                max_retries=effective_retries,
                prior_attempts=attempt_history,
                user_guidance=user_guidance,
                mode=mode,
            )
            try:
                llm_out = self._call_llm_json(cfg["provider"], cfg["model_name"], cfg, prompt)
            except Exception as exc:
                safe_err = _scrub_secrets(str(exc), cfg)
                err_txt = f"Real AI API call failed ({cfg['provider']}): {safe_err}"
                last_diagnosis = {"error_message": err_txt, "root_cause": err_txt}
                final_status = "Failed"
                steps.append(
                    {
                        "attempt": attempt,
                        "phase": "Failed",
                        "action": "llm_api_error",
                        "summary": err_txt,
                        "result_verdict": obs.get("verification_label", "FAILED"),
                    }
                )
                break

            action = str(llm_out.get("action") or "modify_code").strip()
            question = str(llm_out.get("question_for_user") or "").strip()
            rtl_updates = llm_out.get("rtl_updates") if isinstance(llm_out.get("rtl_updates"), dict) else {}
            tb_update = llm_out.get("tb_update") if isinstance(llm_out.get("tb_update"), str) and llm_out.get("tb_update", "").strip() else None

            last_diagnosis = {
                "bug_location": str(llm_out.get("bug_location") or "rtl"),
                "action": action,
                "root_cause": str(llm_out.get("root_cause") or ""),
                "simple_explanation": str(llm_out.get("simple_explanation") or ""),
                "suggested_fix_summary": str(llm_out.get("suggested_fix_summary") or ""),
                "relevant_lines": [int(x) for x in llm_out.get("relevant_lines", []) if isinstance(x, int)],
                "why_it_works": str(llm_out.get("why_it_works") or ""),
                "possible_side_effects": str(llm_out.get("possible_side_effects") or ""),
                "question_for_user": question,
                "rtl_updates": rtl_updates,
                "tb_update": tb_update,
            }

            if action == "request_user_input" or (not rtl_updates and not tb_update and question):
                final_status = "Needs User Input"
                steps.append(
                    {
                        "attempt": attempt,
                        "phase": "Needs User Input",
                        "action": "request_user_input",
                        "summary": question or last_diagnosis["root_cause"] or "Additional requirements needed from user.",
                        "result_verdict": obs.get("verification_label", "INCOMPLETE"),
                    }
                )
                break

            if action == "cannot_fix" or (not rtl_updates and not tb_update):
                final_status = "Failed"
                steps.append(
                    {
                        "attempt": attempt,
                        "phase": "Failed",
                        "action": "cannot_fix",
                        "summary": last_diagnosis["root_cause"] or "Design could not be repaired automatically.",
                        "result_verdict": obs.get("verification_label", "FAILED"),
                    }
                )
                break

            # Guided interactive mode proposes fix in working_snapshot for review (or autonomous applies to working copy and continues loop)
            _set_phase("Applying correction", last_diagnosis["suggested_fix_summary"] or "Updating working copy")

            modified_files: List[str] = []
            for fname, new_code in rtl_updates.items():
                if not isinstance(new_code, str) or not new_code.strip():
                    continue
                if fname == working["rtl_filename"] or len(struct_info["rtl_files"]) == 1:
                    working["rtl_code"] = new_code
                    modified_files.append(working["rtl_filename"])
                else:
                    matched = False
                    for ef in working["extra_files"]:
                        if ef.get("filename") == fname:
                            ef["code"] = new_code
                            modified_files.append(fname)
                            matched = True
                            break
                    if not matched:
                        working["extra_files"].append({"filename": fname, "code": new_code, "role": "rtl"})
                        modified_files.append(fname)
                tool_calls.append(
                    {
                        "tool": "modify_rtl_file",
                        "timestamp": _utc_now(),
                        "success": True,
                        "summary": f"Updated `{fname}` in isolated working copy",
                        "output": "",
                    }
                )

            if tb_update:
                working["tb_code"] = tb_update
                tool_calls.append(
                    {
                        "tool": "generate_testbench" if not orig.get("tb_code", "").strip() else "run_additional_test_cases",
                        "timestamp": _utc_now(),
                        "success": True,
                        "summary": f"Updated testbench `{working['tb_filename']}` in working copy",
                        "output": "",
                    }
                )

            struct_info = _describe_all_modules(working)
            udiff, changes = compute_code_diff(orig["rtl_code"], working["rtl_code"], working["rtl_filename"])
            attempt_entry = {
                "attempt": attempt + 1,
                "phase": "Applying correction",
                "action": action,
                "summary": last_diagnosis["suggested_fix_summary"] or last_diagnosis["root_cause"],
                "root_cause": last_diagnosis["root_cause"],
                "modified_files": modified_files,
                "unified_diff": udiff,
                "result_verdict": "PENDING_REVERIFY",
            }
            steps.append(attempt_entry)
            attempt_history.append(attempt_entry)
            self.db.update_agent_run(run_id, {"attempts_used": attempt + 1})

            if mode == "interactive":
                # Propose & compute verify preview without altering loop forever
                _set_phase("Verifying", "Running one-shot verification on proposed working copy")
                try:
                    preview_obs = self._tool_compile_and_simulate(working, tool_calls, run_sim=bool(working.get("tb_code", "").strip()))
                    last_obs = preview_obs
                except ConnectionError:
                    pass
                final_status = "Verified" if last_obs.get("verification_label") == "VERIFIED" else "Needs User Input"
                if last_obs.get("verification_label") != "VERIFIED":
                    final_status = "Failed" if not last_obs.get("compile_passed") else "Correction Ready"
                break

        # Finalize diffs across original vs working copy
        udiff, changes = compute_code_diff(orig["rtl_code"], working["rtl_code"], working["rtl_filename"])
        tb_diff, tb_changes = compute_code_diff(orig.get("tb_code", ""), working.get("tb_code", ""), working["tb_filename"])

        verification_summary = {
            "compilation": last_obs.get("compilation_label", "FAIL" if not last_obs.get("compile_passed") else "PASS"),
            "simulation": last_obs.get("simulation_label", "NOT_RUN"),
            "passed_count": int(last_obs.get("passed_count", 0)),
            "failed_count": int(last_obs.get("failed_count", 0)),
            "total_checks": int(last_obs.get("total_checks", 0)),
            "verification": last_obs.get("verification_label", "FAILED"),
            "details": last_obs.get("details", ""),
            "compile_stderr": last_obs.get("compile_stderr", ""),
            "sim_stdout": last_obs.get("sim_stdout", ""),
            "markers": last_obs.get("markers", []),
            "vcd": last_obs.get("vcd", {"available": False, "signals": [], "rows": []}),
            "case_results": last_obs.get("case_results", []),
        }

        final_report = {
            "provider": cfg["provider"],
            "model_name": cfg["model_name"],
            "error_message": last_diagnosis.get("error_message", ""),
            "root_cause": last_diagnosis.get("root_cause", ""),
            "simple_explanation": last_diagnosis.get("simple_explanation", ""),
            "suggested_fix_summary": last_diagnosis.get("suggested_fix_summary", ""),
            "relevant_lines": last_diagnosis.get("relevant_lines", []),
            "why_it_works": last_diagnosis.get("why_it_works", ""),
            "possible_side_effects": last_diagnosis.get("possible_side_effects", ""),
            "question_for_user": last_diagnosis.get("question_for_user", ""),
            "unified_diff": udiff,
            "changed_lines": changes,
            "tb_unified_diff": tb_diff,
            "has_changes": bool(
                working["rtl_code"] != orig["rtl_code"]
                or working.get("tb_code", "") != orig.get("tb_code", "")
                or working.get("extra_files", []) != orig.get("extra_files", [])
            ),
            "vivado_ready": verification_summary["verification"] == "VERIFIED",
        }

        updated_run = self.db.update_agent_run(
            run_id,
            {
                "status": final_status,
                "current_phase": final_status,
                "working_snapshot": working,
                "steps": steps,
                "tool_calls": tool_calls,
                "final_report": final_report,
                "verification": verification_summary,
            },
        )
        assert updated_run is not None

        # If explicitly authorized AND verified/modified, save a recoverable backup first and apply working copy
        if auto_apply_verified and final_status == "Verified" and final_report["has_changes"]:
            self.apply_run_to_project(project_id, run_id, verify_after=False)
            updated_run = self.db.get_agent_run(run_id) or updated_run

        # Record summary message in single-agent chat history so agent retains full context
        summary_msg = (
            f"[{final_status}] {final_report['root_cause'] or verification_summary['details'] or final_report['error_message']}\n"
            f"Verification: Compilation={verification_summary['compilation']} | "
            f"Simulation={verification_summary['simulation']} | "
            f"Passed={verification_summary['passed_count']} | Failed={verification_summary['failed_count']} | "
            f"Verdict={verification_summary['verification']}"
        )
        if final_status == "Needs User Input" and final_report.get("question_for_user"):
            summary_msg = f"[Needs User Input] {final_report['question_for_user']}"
        self.db.add_chat_message(project_id, "agent", summary_msg, {"run_id": run_id, "status": final_status})
        return updated_run

    def apply_run_to_project(self, project_id: int, run_id: int, verify_after: bool = False) -> Dict[str, Any]:
        """Backup original project into `code_versions`, apply working copy fixes, optionally re-verify."""
        proj = self.db.get_project(project_id)
        run_rec = self.db.get_agent_run(run_id)
        if not proj or not run_rec:
            raise ValueError("Project or agent run not found.")

        self.db.save_code_version(
            project_id,
            proj["rtl_code"],
            proj["tb_code"],
            label="Backup before Universal AI Fix",
            source="backup_before_ai",
            extra_files=proj.get("extra_files", []),
        )
        ws = run_rec["working_snapshot"]
        updated_proj = self.db.update_project(
            project_id,
            {
                "rtl_code": ws.get("rtl_code", proj["rtl_code"]),
                "tb_code": ws.get("tb_code", proj["tb_code"]),
                "extra_files": ws.get("extra_files", proj.get("extra_files", [])),
                "top_module": ws.get("top_module", proj.get("top_module", "")),
            },
        )
        assert updated_proj is not None
        self.db.save_code_version(
            project_id,
            updated_proj["rtl_code"],
            updated_proj["tb_code"],
            label=f"Applied Universal AI Fix (Run #{run_id})",
            source="ai_accepted",
            extra_files=updated_proj.get("extra_files", []),
        )
        ver_bundle = None
        if verify_after:
            calls: List[Dict[str, Any]] = []
            ver_bundle = self._tool_compile_and_simulate(_snapshot_from_project(updated_proj), calls, run_sim=True)
        return {
            "project": updated_proj,
            "versions": self.db.list_code_versions(project_id, limit=25),
            "verification": ver_bundle,
        }

    # ------------------------------------------------------------------
    # Interactive Conversational Q&A on Current Design (Same Single Agent)
    # ------------------------------------------------------------------
    def chat(self, project_id: int, user_message: str) -> Dict[str, Any]:
        proj = self.db.get_project(project_id)
        if not proj:
            raise ValueError(f"Project {project_id} not found.")
        self.db.add_chat_message(project_id, "user", user_message)

        ai_err = self._validate_ai_ready()
        if ai_err:
            reply = self.db.add_chat_message(project_id, "agent", ai_err, {"status": "NOT_CONFIGURED"})
            return {"status": "NOT_CONFIGURED", "reply": reply, "proposed_patch": None}

        cfg = load_ai_settings()
        snap = _snapshot_from_project(proj)
        struct_info = _describe_all_modules(snap)
        latest_sim = self.db.get_latest_simulation_run(project_id)
        history = self.db.list_chat_messages(project_id, limit=12)[:-1]
        history_txt = "\n".join(f"{m['role'].upper()}: {m['content']}" for m in history)

        rtl_blocks = "\n\n".join(f"--- {fn} ---\n```verilog\n{code}\n```" for fn, code in struct_info["rtl_files"])
        prompt = (
            "You are ONE single central AI VLSI Engineering Agent integrated inside AI VLSI LAB.\n"
            "Answer the engineer's question using ONLY the actual RTL, testbench, tools output, and conversation below.\n"
            "Return ONLY valid JSON:\n"
            "{\n"
            '  "answer": "clear, accurate engineering response",\n'
            '  "proposed_rtl": null or "complete updated primary RTL only if the user asked for a code change/fix",\n'
            '  "proposed_tb": null or "complete updated/generated testbench only if requested or needed"\n'
            "}\n\n"
            f"TOP MODULE: {struct_info['top_module']}\n"
            f"MODULES: {json.dumps(struct_info['modules'])}\n"
            f"DESIGN REQUIREMENTS: {snap['design_requirements']}\n"
            f"EXPECTED OUTPUT: {snap['expected_output']}\n"
            f"{rtl_blocks}\n"
            f"TESTBENCH ({snap['tb_filename']}):\n```verilog\n{snap['tb_code']}\n```\n"
            f"LATEST SIMULATION VERDICT: {latest_sim['verification_status'] if latest_sim else 'NOT_RUN'}\n"
            f"LATEST SIMULATION OUTPUT:\n{(latest_sim['stdout'] or latest_sim['stderr']) if latest_sim else '(none)'}\n\n"
            f"CONVERSATION HISTORY:\n{history_txt}\n\n"
            f"USER QUESTION: {user_message}\n"
        )
        try:
            raw = self._call_llm_json(cfg["provider"], cfg["model_name"], cfg, prompt)
        except Exception as exc:
            err = f"Real AI API call failed ({cfg['provider']}): {_scrub_secrets(str(exc), cfg)}"
            reply = self.db.add_chat_message(project_id, "agent", err, {"status": "FAILED"})
            return {"status": "FAILED", "reply": reply, "proposed_patch": None}

        answer = str(raw.get("answer") or "").strip() or "No answer returned."
        prop_rtl = raw.get("proposed_rtl") if isinstance(raw.get("proposed_rtl"), str) and raw["proposed_rtl"].strip() else None
        prop_tb = raw.get("proposed_tb") if isinstance(raw.get("proposed_tb"), str) and raw["proposed_tb"].strip() else None
        udiff = ""
        if prop_rtl:
            udiff, _ = compute_code_diff(snap["rtl_code"], prop_rtl, snap["rtl_filename"])

        patch = {"corrected_rtl": prop_rtl, "corrected_tb": prop_tb, "unified_diff": udiff} if (prop_rtl or prop_tb) else None
        reply = self.db.add_chat_message(project_id, "agent", answer, {"status": "COMPLETED", "has_patch": bool(patch)})
        return {"status": "COMPLETED", "reply": reply, "proposed_patch": patch}

    # ------------------------------------------------------------------
    # Prompt-to-RTL Generation + Autonomous Verification (Same Single Agent)
    # ------------------------------------------------------------------
    def generate_rtl_from_prompt(
        self,
        project_id: int,
        design_prompt: str,
        run_auto_debug: bool = True,
        max_retries: int = 5,
        hdl_standard: str = "auto",
        existing_run_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        proj = self.db.get_project(project_id)
        if not proj:
            raise ValueError(f"Project {project_id} not found.")

        def _update_gen_phase(phase: str, status: Optional[str] = None, extra_fields: Optional[Dict[str, Any]] = None) -> None:
            if not existing_run_id:
                return
            patch: Dict[str, Any] = {"current_phase": phase}
            if status:
                patch["status"] = status
            if extra_fields:
                patch.update(extra_fields)
            self.db.update_agent_run(existing_run_id, patch)

        ai_err = self._validate_ai_ready()
        if ai_err:
            _update_gen_phase("Disconnected", status="Failed", extra_fields={"error_message": ai_err})
            return {"status": "NOT_CONFIGURED", "error_message": ai_err, "project": proj, "run": None}

        std_clean = (hdl_standard or "auto").strip().lower()
        if std_clean in ("sv", "systemverilog", "ieee1800"):
            std_instruction = "Generate clean, synthesizable SystemVerilog (`logic`, `always_comb`, `always_ff`, `.sv` files)."
        elif std_clean in ("verilog", "v2001", "verilog-2001"):
            std_instruction = "Generate clean, synthesizable Verilog-2001 (`.v` files, strict IEEE 1364-2001, no SV-only keywords)."
        else:
            std_instruction = (
                "Choose Verilog-2001 (`.v`) by default, or SystemVerilog (`.sv`) ONLY if the user requested SystemVerilog constructs."
            )

        cfg = load_ai_settings()
        prompt = (
            "You are ONE single central AI VLSI Engineering Agent inside AI VLSI LAB.\n"
            "Analyze the user's hardware design specification deeply BEFORE writing RTL:\n"
            "1. Identify circuit purpose, ports, bit widths, signed/unsigned behavior, clock/reset polarity, pipeline/latency, FSM states, or module hierarchy.\n"
            "2. If critical requirements are genuinely missing or contradictory such that guessing would be unsafe (e.g. completely ambiguous prompt with no circuit functionality or undefined protocol details), set `status`: \"needs_clarification\" and fill `clarification_question` with the concise missing details.\n"
            "3. Otherwise set `status`: \"ready\" and generate complete synthesizable RTL (splitting complex multi-module architectures into clean files inside `rtl_files` when appropriate, with exact port matching) AND an independent-oracle self-checking testbench.\n"
            f"4. HDL Standard: {std_instruction}\n"
            "5. Strict synthesizability rules: NEVER put non-reset data/enable signals in `always @(posedge clk or ...)`; avoid latches (`default:` in `case` and pre-assign combinational outputs); use `<=` in sequential blocks and `=` in combinational blocks.\n"
            "6. Testbench rules: cover normal, zero, max/min boundary, signed extremes (if signed), reset, and corner cases; print `PASS: ...` or `FAIL: ...` per check; end with `$display(\"VERIFICATION: PASS (%0d/%0d passed)\", passed, total);` or `VERIFICATION: FAIL` + `$finish;`.\n\n"
            "Return ONLY valid JSON with this exact schema:\n"
            "{\n"
            '  "status": "ready | needs_clarification",\n'
            '  "clarification_question": "",\n'
            '  "top_module": "top_module_name",\n'
            '  "rtl_filename": "top_module_name.v",\n'
            '  "rtl_code": "COMPLETE primary/top synthesizable RTL code",\n'
            '  "rtl_files": [\n'
            '    {"filename": "top_module_name.v", "code": "..."}\n'
            "  ],\n"
            '  "tb_filename": "top_module_name_tb.v",\n'
            '  "tb_code": "COMPLETE self-checking Verilog testbench code",\n'
            '  "design_requirements": "concise formal spec (ports, widths, signedness, clock/reset, behavior)",\n'
            '  "expected_output": "expected test vectors & verification coverage",\n'
            '  "summary": "short architectural explanation"\n'
            "}\n\n"
            f"USER DESIGN PROMPT:\n{design_prompt}\n"
        )

        _update_gen_phase("Analyzing Requirements & Generating RTL...", status="Generating RTL")
        last_char_report = 0

        def _on_chunk(n_chars: int) -> None:
            nonlocal last_char_report
            if existing_run_id and (n_chars - last_char_report >= 120 or last_char_report == 0):
                last_char_report = n_chars
                self.db.update_agent_run(
                    existing_run_id,
                    {"status": "Generating RTL", "current_phase": f"Streaming RTL ({n_chars} chars)..."},
                )

        self._on_stream_chunk = _on_chunk
        try:
            raw = self._call_llm_json(cfg["provider"], cfg["model_name"], cfg, prompt)
        except Exception as exc:
            err = f"Real AI API call failed ({cfg['provider']}): {_scrub_secrets(str(exc), cfg)}"
            _update_gen_phase("Failed", status="Failed", extra_fields={"error_message": err})
            return {"status": "FAILED", "error_message": err, "project": proj, "run": None}
        finally:
            self._on_stream_chunk = None

        if str(raw.get("status") or "").strip().lower() == "needs_clarification":
            question = str(raw.get("clarification_question") or "Please clarify missing port widths, clocking, or functional requirements.").strip()
            self.db.add_chat_message(project_id, "user", f"[Prompt-to-RTL] {design_prompt}")
            self.db.add_chat_message(project_id, "agent", question, {"status": "NEEDS_CLARIFICATION"})
            _update_gen_phase(
                "Needs User Input",
                status="Needs User Input",
                extra_fields={
                    "final_report": {
                        "bug_location": "requirements_needed",
                        "root_cause": "Specification requires clarification before generating hardware.",
                        "simple_explanation": question,
                        "question_for_user": question,
                        "action": "request_user_input",
                        "has_changes": False,
                    }
                },
            )
            return {
                "status": "NEEDS_CLARIFICATION",
                "question": question,
                "error_message": "",
                "project": proj,
                "run": self.db.get_agent_run(existing_run_id) if existing_run_id else None,
            }

        # Normalize single or multi-file RTL output
        raw_files_in = raw.get("rtl_files") if isinstance(raw.get("rtl_files"), list) else []
        parsed_files: List[Dict[str, Any]] = []
        seen_names: set[str] = set()
        for item in raw_files_in:
            if not isinstance(item, dict):
                continue
            code_txt = item.get("code")
            if not isinstance(code_txt, str) or not code_txt.strip():
                continue
            fn = sanitize_verilog_filename(str(item.get("filename") or "module.v"), default="module.v")
            if fn in seen_names:
                continue
            seen_names.add(fn)
            parsed_files.append({"filename": fn, "code": code_txt})

        primary_code = raw.get("rtl_code") if isinstance(raw.get("rtl_code"), str) else ""
        primary_fn = sanitize_verilog_filename(
            str(raw.get("rtl_filename") or (parsed_files[0]["filename"] if parsed_files else proj["rtl_filename"])),
            default="design.v",
        )
        if primary_code.strip():
            if primary_fn not in seen_names:
                parsed_files.insert(0, {"filename": primary_fn, "code": primary_code})
        elif parsed_files:
            primary_fn = parsed_files[0]["filename"]
            primary_code = parsed_files[0]["code"]

        tb_code = raw.get("tb_code")
        if not primary_code.strip():
            err = "AI response did not include valid RTL code."
            _update_gen_phase("Failed", status="Failed", extra_fields={"error_message": err})
            return {"status": "FAILED", "error_message": err, "project": proj, "run": None}

        # Ensure primary_fn is first and remaining files become project `extra_files`
        primary_entry = next((f for f in parsed_files if f["filename"] == primary_fn), parsed_files[0])
        rtl_fn = primary_entry["filename"]
        rtl_code = primary_entry["code"]
        extra_files = [
            {"filename": f["filename"], "code": f["code"], "role": "rtl"}
            for f in parsed_files
            if f["filename"] != rtl_fn
        ]

        # Save backup of current manual code before loading generated RTL into the same editor
        self.db.save_code_version(
            project_id,
            proj["rtl_code"],
            proj["tb_code"],
            label="Backup before Prompt-to-RTL generation",
            source="backup_before_ai",
            extra_files=proj.get("extra_files", []),
        )

        tb_fn = sanitize_verilog_filename(str(raw.get("tb_filename") or proj["tb_filename"]), default="testbench.v")
        all_rtl_concat = "\n".join(f["code"] for f in parsed_files)
        mods = extract_module_names(all_rtl_concat)
        top_mod = str(raw.get("top_module") or (mods[0] if mods else proj.get("top_module", ""))).strip()
        summary = str(raw.get("summary") or "Generated RTL & self-checking testbench from prompt.")

        updated = self.db.update_project(
            project_id,
            {
                "rtl_filename": rtl_fn,
                "rtl_code": rtl_code,
                "extra_files": extra_files,
                "tb_filename": tb_fn,
                "tb_code": tb_code if isinstance(tb_code, str) else proj["tb_code"],
                "top_module": top_mod,
                "design_requirements": str(raw.get("design_requirements") or design_prompt),
                "expected_output": str(raw.get("expected_output") or ""),
            },
        )
        assert updated is not None
        self.db.save_code_version(
            project_id,
            updated["rtl_code"],
            updated["tb_code"],
            label=f"Prompt-to-RTL generated ({len(parsed_files)} RTL file(s))",
            source="ai_generated",
            extra_files=updated.get("extra_files", []),
        )
        self.db.add_chat_message(project_id, "user", f"[Prompt-to-RTL] {design_prompt}")
        self.db.add_chat_message(project_id, "agent", summary, {"status": "GENERATED", "files": [f["filename"] for f in parsed_files]})

        run_res = None
        if run_auto_debug:
            run_res = self.execute_run(
                project_id=project_id,
                mode="autonomous",
                max_retries=max_retries,
                user_guidance=design_prompt,
                auto_apply_verified=True,
                existing_run_id=existing_run_id,
            )
            updated = self.db.get_project(project_id) or updated
        elif existing_run_id:
            snap = _snapshot_from_project(updated)
            obs = self._tool_compile_and_simulate(snap, [], run_sim=bool(snap.get("tb_code", "").strip()))
            self.db.update_agent_run(
                existing_run_id,
                {
                    "status": "Verified" if obs.get("verification_label") == "VERIFIED" else "Correction Ready",
                    "current_phase": "Generated RTL Ready",
                    "working_snapshot": snap,
                    "verification": {
                        "compilation": obs.get("compilation_label"),
                        "simulation": obs.get("simulation_label"),
                        "verification": obs.get("verification_label"),
                        "passed_count": obs.get("passed_count", 0),
                        "failed_count": obs.get("failed_count", 0),
                        "details": obs.get("details", ""),
                        "compile_stderr": obs.get("compile_stderr", ""),
                        "sim_stdout": obs.get("sim_stdout", ""),
                        "markers": obs.get("markers", []),
                        "case_results": obs.get("case_results", []),
                    },
                    "final_report": {"summary": summary, "action": "generated_rtl", "has_changes": True},
                },
            )
            run_res = self.db.get_agent_run(existing_run_id)

        return {
            "status": "COMPLETED",
            "summary": summary,
            "project": updated,
            "run": run_res,
        }

    # ------------------------------------------------------------------
    # Single-Agent Vivado FPGA Error, Timing & Constraint Diagnosis
    # ------------------------------------------------------------------
    def analyze_fpga_run(self, project_id: int, fpga_run: Dict[str, Any], board_info: Dict[str, Any]) -> Dict[str, Any]:
        proj = self.db.get_project(project_id)
        if not proj:
            raise ValueError(f"Project {project_id} not found.")

        ai_err = self._validate_ai_ready()
        if ai_err:
            return {"status": "NOT_CONFIGURED", "error_message": ai_err}

        cfg = load_ai_settings()
        all_rtl = [(proj["rtl_filename"], proj["rtl_code"])] + [
            (ef["filename"], ef["code"])
            for ef in (proj.get("extra_files") or [])
            if (ef.get("role") or "rtl").lower() == "rtl"
        ]
        static_report = analyze_hdl_static(all_rtl)
        prompt = (
            "You are ONE single central AI VLSI & FPGA Engineering Agent inside AI VLSI LAB.\n"
            "Analyze the real Xilinx Vivado synthesis/implementation log, static synthesizability report, XDC constraints, and RTL below.\n"
            "Distinguish clearly between RTL synthesizability bugs (e.g. `[Synth 8-91] ambiguous clock in event control`, latch inference, width mismatch), XDC pin/clock/IOSTANDARD errors, timing closure failures (negative WNS), tool limits, or device limits.\n"
            "NEVER invent fake board pins; only suggest valid RTL fixes or XDC constraint fixes consistent with the selected board.\n"
            "Return ONLY valid JSON:\n"
            "{\n"
            '  "issue_category": "rtl_error | constraint_error | timing_failure | device_limit | tool_error",\n'
            '  "root_cause": "exact root cause from the Vivado log",\n'
            '  "explanation": "clear engineering explanation",\n'
            '  "proposed_rtl": null or "complete updated primary RTL if RTL change fixes the issue",\n'
            '  "proposed_xdc": null or "complete updated XDC if constraint syntax/clock period/IOSTANDARD needs fixing",\n'
            '  "recommended_steps": ["action 1", "action 2"]\n'
            "}\n\n"
            f"BOARD: {json.dumps(board_info)}\n"
            f"TOP MODULE: {proj.get('top_module', '')}\n"
            f"STAGE REACHED: {fpga_run.get('stage_reached')} | SUCCESS: {fpga_run.get('success')}\n"
            f"STATIC SYNTHESIZABILITY FINDINGS:\n{json.dumps(static_report.get('issues', []), indent=2)}\n"
            f"ERRORS:\n{json.dumps(fpga_run.get('errors', []), indent=2)}\n"
            f"WARNINGS:\n{json.dumps(fpga_run.get('warnings', [])[:20], indent=2)}\n"
            f"TIMING:\n{json.dumps(fpga_run.get('timing'))}\n"
            f"RTL ({proj['rtl_filename']}):\n```verilog\n{proj['rtl_code']}\n```\n"
            f"XDC CONSTRAINTS:\n```tcl\n{proj.get('xdc_text', '')}\n```\n"
        )
        try:
            raw = self._call_llm_json(cfg["provider"], cfg["model_name"], cfg, prompt)
        except Exception as exc:
            return {
                "status": "FAILED",
                "error_message": f"Real AI API call failed ({cfg['provider']}): {_scrub_secrets(str(exc), cfg)}",
            }

        prop_rtl = raw.get("proposed_rtl") if isinstance(raw.get("proposed_rtl"), str) and raw["proposed_rtl"].strip() else None
        prop_xdc = raw.get("proposed_xdc") if isinstance(raw.get("proposed_xdc"), str) and raw["proposed_xdc"].strip() else None
        return {
            "status": "COMPLETED",
            "issue_category": str(raw.get("issue_category") or "tool_error"),
            "root_cause": str(raw.get("root_cause") or ""),
            "explanation": str(raw.get("explanation") or ""),
            "proposed_rtl": prop_rtl,
            "proposed_xdc": prop_xdc,
            "recommended_steps": [str(x) for x in (raw.get("recommended_steps") or [])],
        }

    # ------------------------------------------------------------------
    # Vivado Self-Checking Testbench Generation & Behavioral Simulation Loop
    # ------------------------------------------------------------------
    def _apply_updates_to_snapshot(
        self,
        working: Dict[str, Any],
        rtl_updates: Optional[Dict[str, Any]],
        tb_update: Optional[str],
    ) -> List[str]:
        modified: List[str] = []
        extra_rtl_cnt = sum(1 for ef in working.get("extra_files", []) if ef.get("role", "rtl") == "rtl")
        for fname, new_code in (rtl_updates or {}).items():
            if not isinstance(new_code, str) or not new_code.strip():
                continue
            if fname == working["rtl_filename"] or extra_rtl_cnt == 0:
                working["rtl_code"] = new_code
                modified.append(working["rtl_filename"])
            else:
                matched = False
                for ef in working.get("extra_files", []):
                    if ef.get("filename") == fname:
                        ef["code"] = new_code
                        modified.append(fname)
                        matched = True
                        break
                if not matched:
                    working.setdefault("extra_files", []).append({"filename": fname, "code": new_code, "role": "rtl"})
                    modified.append(fname)
        if isinstance(tb_update, str) and tb_update.strip():
            working["tb_code"] = tb_update
            modified.append(working["tb_filename"])
        return modified

    def _build_vivado_tb_prompt(
        self,
        all_rtl_pairs: List[tuple[str, str]],
        top_mod: str,
        val_info: Dict[str, Any],
        design_reqs: str,
        validation_errors: Optional[List[str]] = None,
    ) -> str:
        rtl_blocks = "\n\n".join(f"--- RTL FILE: {fn} ---\n```verilog\n{code}\n```" for fn, code in all_rtl_pairs)
        fix_note = (
            f"\nPREVIOUS TESTBENCH VALIDATION ERRORS TO FIX:\n" + "\n".join(f"- {e}" for e in validation_errors)
            if validation_errors
            else ""
        )
        has_clk = bool(val_info.get("clock_ports"))
        clk_hint = (
            f"Clock port(s) detected ({val_info['clock_ports']}): use ONE clock block `initial clk = 0; always #5 clk = ~clk;` and sample DUT outputs cleanly after `posedge clk`."
            if has_clk
            else "NO clock ports detected (combinational design): do NOT invent unnecessary clock signals."
        )
        cfg = load_ai_settings()
        is_ollama = cfg.get("provider") == "ollama"
        out_fmt = (
            "Return ONLY:\n"
            "1) A compact 1-line JSON object:\n"
            f'{{"tb_filename": "{top_mod}_tb.v", "sim_top_module": "{top_mod}_tb", "test_case_count": 6, "summary": "short testplan"}}\n'
            "2) Immediately followed by ONE clean ```verilog ... ``` code block containing the complete self-checking testbench (under 75 lines)."
            if is_ollama
            else (
                "Return ONLY valid JSON:\n"
                "{\n"
                '  "tb_filename": "top_module_tb.v",\n'
                '  "sim_top_module": "top_module_tb",\n'
                '  "tb_code": "COMPLETE self-checking Verilog testbench",\n'
                '  "test_case_count": 6,\n'
                '  "summary": "short testplan description"\n'
                "}"
            )
        )
        return (
            "You are ONE single central AI VLSI Verification Engineer inside AI VLSI LAB.\n"
            "Inspect the COMPLETE RTL project below and generate a clean, synthesizable-DUT-compatible, self-checking Verilog-2001 Vivado testbench.\n"
            "STRICT RULES:\n"
            f"1. Instantiate exact top module `{top_mod}` with exact parameter names/values and exact port names/widths/directions listed below. Declare DUT inputs as `reg` and DUT outputs as `wire` (NEVER `reg` for outputs).\n"
            "2. NEVER copy/redefine any RTL module inside the testbench file.\n"
            f"3. {clk_hint}\n"
            "4. Put ALL stimulus checks inside ONE single `initial begin ... end` block (do NOT repeat `initial begin` blocks). Include reset sequence (if reset exists), normal + boundary + randomized cases, golden expected value calculation, `PASS:` / `FAIL:` reporting per check, final `$display(\"VERIFICATION: PASS (%0d/%0d passed)\", passed, passed);` when `failed == 0` else `$display(\"VERIFICATION: FAIL (%0d failed)\", failed);`, and `$finish;`.\n"
            f"{out_fmt}\n\n"
            f"ACTUAL TOP MODULE: {top_mod}\n"
            f"EXTRACTED PARAMETERS: {json.dumps(val_info.get('detected_params', []))}\n"
            f"EXTRACTED PORTS: {json.dumps(val_info.get('detected_ports', []))}\n"
            f"DESIGN REQUIREMENTS: {design_reqs or 'Verify full functional correctness against RTL interfaces.'}\n"
            f"{fix_note}\n\n"
            f"{rtl_blocks}\n"
        )

    def generate_vivado_testbench(
        self,
        project_id: int,
        force_regenerate: bool = True,
        existing_run_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        proj = self.db.get_project(project_id)
        if not proj:
            raise ValueError(f"Project {project_id} not found.")

        def _upd(status_lbl: str, phase: str, extra: Optional[Dict[str, Any]] = None) -> None:
            if not existing_run_id:
                return
            payload: Dict[str, Any] = {"status": status_lbl, "current_phase": phase}
            if extra:
                payload.update(extra)
            self.db.update_agent_run(existing_run_id, payload)

        ai_err = self._validate_ai_ready()
        if ai_err:
            _upd("Failed", "ERROR", {"final_report": {"vivado_sim": {"status": "ERROR", "console_log": ai_err}, "error_message": ai_err}})
            return {"status": "ERROR", "error_message": ai_err, "project": proj}

        all_rtl_pairs: List[tuple[str, str]] = [(proj["rtl_filename"], proj["rtl_code"])] + [
            (ef["filename"], ef["code"])
            for ef in (proj.get("extra_files") or [])
            if (ef.get("role") or "rtl").lower() == "rtl" and (ef.get("code") or "").strip()
        ]
        all_rtl_concat = "\n".join(c for _, c in all_rtl_pairs)
        mods = extract_module_names(all_rtl_concat)
        top_mod = (proj.get("top_module") or "").strip()
        if not top_mod or (mods and top_mod not in mods):
            top_mod = mods[0] if mods else "top"

        pre_info = validate_testbench_against_rtl(all_rtl_pairs, proj["tb_filename"], proj.get("tb_code", ""), dut_top_module=top_mod)
        cfg = load_ai_settings()
        tb_code = proj.get("tb_code", "")
        tb_fn = sanitize_verilog_filename(proj["tb_filename"], default=f"{top_mod}_tb.v")
        sim_top = pre_info.get("sim_top_module") or f"{top_mod}_tb"

        if not force_regenerate and pre_info["valid"]:
            res_ok = {
                "status": "TESTBENCH GENERATED",
                "tb_filename": tb_fn,
                "tb_code": tb_code,
                "sim_top_module": sim_top,
                "validation": pre_info,
                "project": proj,
            }
            _upd(
                "Correction Ready",
                "TESTBENCH GENERATED",
                {"final_report": {"vivado_sim": {**res_ok, "console_log": "Validated existing self-checking testbench."}}},
            )
            return res_ok

        _upd("Generating RTL", "Generating Vivado Testbench...")
        val_errors: Optional[List[str]] = None
        last_val = pre_info
        for tb_try in range(2):
            prompt = self._build_vivado_tb_prompt(
                all_rtl_pairs=all_rtl_pairs,
                top_mod=top_mod,
                val_info=pre_info,
                design_reqs=proj.get("design_requirements", ""),
                validation_errors=val_errors,
            )
            try:
                raw = self._call_llm_json(cfg["provider"], cfg["model_name"], cfg, prompt)
            except Exception as exc:
                err = f"Real AI API call failed ({cfg['provider']}): {_scrub_secrets(str(exc), cfg)}"
                _upd("Failed", "ERROR", {"final_report": {"vivado_sim": {"status": "ERROR", "console_log": err}, "error_message": err}})
                return {"status": "ERROR", "error_message": err, "project": proj}

            cand_code = str(raw.get("tb_code") or "").strip()
            cand_fn = sanitize_verilog_filename(str(raw.get("tb_filename") or f"{top_mod}_tb.v"), default=f"{top_mod}_tb.v")
            cand_sim_top = str(raw.get("sim_top_module") or "").strip()
            last_val = validate_testbench_against_rtl(
                all_rtl_pairs,
                cand_fn,
                cand_code,
                dut_top_module=top_mod,
                sim_top_module=cand_sim_top,
            )
            # Syntax pre-check with iverilog if local agent is connected
            syntax_errs: List[str] = []
            try:
                extra_pairs = [[ef[0], ef[1]] for ef in all_rtl_pairs[1:]] + [[all_rtl_pairs[0][0], all_rtl_pairs[0][1]]]
                comp_chk = self.agent_client.compile_rtl(cand_code, cand_fn, extra_rtl_files=extra_pairs, top_module=last_val.get("sim_top_module") or None)
                if not comp_chk.get("success") and (comp_chk.get("stderr") or "").strip():
                    syntax_errs.append(f"Syntax error in generated testbench: {comp_chk['stderr'][:500]}")
            except ConnectionError:
                pass

            combined_errs = list(last_val.get("errors", [])) + syntax_errs
            tb_fn = cand_fn
            tb_code = cand_code
            sim_top = last_val.get("sim_top_module") or f"{top_mod}_tb"
            if not combined_errs:
                break
            val_errors = combined_errs

        self.db.save_code_version(
            project_id,
            proj["rtl_code"],
            proj["tb_code"],
            label="Backup before Vivado Testbench Generation",
            source="backup_before_ai",
            extra_files=proj.get("extra_files", []),
        )
        updated = self.db.update_project(project_id, {"tb_filename": tb_fn, "tb_code": tb_code, "top_module": top_mod}) or proj
        self.db.save_code_version(
            project_id,
            updated["rtl_code"],
            updated["tb_code"],
            label=f"Vivado testbench generated ({sim_top})",
            source="ai_generated",
            extra_files=updated.get("extra_files", []),
        )
        final_status = "TESTBENCH GENERATED" if not val_errors else "ERROR"
        result = {
            "status": final_status,
            "tb_filename": tb_fn,
            "tb_code": tb_code,
            "sim_top_module": sim_top,
            "validation": last_val,
            "error_message": "; ".join(val_errors) if val_errors else "",
            "project": updated,
        }
        _upd(
            "Correction Ready" if final_status == "TESTBENCH GENERATED" else "Failed",
            final_status,
            {"final_report": {"vivado_sim": {**result, "console_log": "; ".join(val_errors) if val_errors else f"Generated & validated {tb_fn} (sim_top={sim_top})."}}},
        )
        return result

    def run_vivado_simulation_loop(
        self,
        project_id: int,
        part_name: str,
        top_module: str = "",
        sim_top_module: str = "",
        project_name: str = "",
        xdc_text: str = "",
        max_retries: int = 5,
        existing_run_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Validate TB, run real Vivado behavioral simulation, diagnose logs, and repair up to 5 times."""
        proj = self.db.get_project(project_id)
        if not proj:
            raise ValueError(f"Project {project_id} not found.")

        max_retries = max(1, min(int(max_retries), 5))
        orig = _snapshot_from_project(proj)
        working = copy.deepcopy(orig)
        if top_module:
            working["top_module"] = top_module

        run_rec = (
            self.db.get_agent_run(existing_run_id)
            if existing_run_id
            else self.db.create_agent_run(project_id, mode="autonomous", max_retries=max_retries, original_snapshot=orig)
        )
        assert run_rec is not None
        run_id = run_rec["id"]

        def _push_sim_state(run_status: str, phase: str, sim_payload: Dict[str, Any], attempts_used: int) -> None:
            self.db.update_agent_run(
                run_id,
                {
                    "status": run_status,
                    "current_phase": phase,
                    "attempts_used": attempts_used,
                    "working_snapshot": working,
                    "final_report": {"vivado_sim": sim_payload},
                },
            )

        requested_name = (project_name or proj["name"]).strip() or f"proj_{project_id}"
        proj_slug = re.sub(r"[^A-Za-z0-9_-]", "_", requested_name).strip("_") or f"proj_{project_id}"
        cfg = load_ai_settings()
        ai_err = self._validate_ai_ready()

        # If no testbench exists yet, auto-generate one cleanly first
        if not (working.get("tb_code") or "").strip():
            gen_res = self.generate_vivado_testbench(project_id, force_regenerate=True, existing_run_id=run_id)
            if gen_res.get("status") != "TESTBENCH GENERATED":
                return gen_res
            proj = self.db.get_project(project_id) or proj
            working = _snapshot_from_project(proj)

        last_sim_res: Dict[str, Any] = {"status": "ERROR", "console_log": "Not run."}
        resolved_sim_top = sim_top_module.strip()
        repair_history: List[str] = []

        for attempt in range(max_retries + 1):
            rtl_pairs = [(working["rtl_filename"], working["rtl_code"])] + [
                (ef["filename"], ef["code"])
                for ef in working.get("extra_files", [])
                if (ef.get("role") or "rtl").lower() == "rtl" and (ef.get("code") or "").strip()
            ]
            mods = extract_module_names("\n".join(c for _, c in rtl_pairs))
            eff_dut_top = (working.get("top_module") or "").strip()
            if not eff_dut_top or (mods and eff_dut_top not in mods):
                eff_dut_top = mods[0] if mods else "top"
            working["top_module"] = eff_dut_top

            val = validate_testbench_against_rtl(
                rtl_pairs,
                working["tb_filename"],
                working["tb_code"],
                dut_top_module=eff_dut_top,
                sim_top_module=resolved_sim_top,
            )
            eff_sim_top = resolved_sim_top or val.get("sim_top_module") or f"{eff_dut_top}_tb"

            # Pre-Vivado validation gate: fix invalid TB/RTL mismatches before launching Vivado
            if not val["valid"]:
                pre_err = "Pre-Vivado Testbench Validation Failed:\n" + "\n".join(f"- {e}" for e in val["errors"])
                last_sim_res = {
                    "status": "ERROR",
                    "sim_top_module": eff_sim_top,
                    "tb_filename": working["tb_filename"],
                    "tb_code": working["tb_code"],
                    "passed_count": 0,
                    "failed_count": 0,
                    "total_cases": 0,
                    "console_log": pre_err,
                    "errors": val["errors"],
                    "warnings": val["warnings"],
                    "validation": val,
                    "attempts_used": attempt,
                }
                if attempt >= max_retries or ai_err:
                    _push_sim_state("Failed", "ERROR", last_sim_res, attempt)
                    return {**last_sim_res, "run_id": run_id, "project": proj}
            else:
                _push_sim_state(
                    "Running simulation",
                    "SIMULATION RUNNING",
                    {
                        "status": "SIMULATION RUNNING",
                        "sim_top_module": eff_sim_top,
                        "tb_filename": working["tb_filename"],
                        "tb_code": working["tb_code"],
                        "attempts_used": attempt,
                        "console_log": f"Running Xilinx Vivado behavioral simulation (top={eff_dut_top}, sim_top={eff_sim_top}, attempt {attempt + 1}/{max_retries + 1})...",
                        "validation": val,
                    },
                    attempt,
                )
                try:
                    sim_out = self.agent_client.simulate_vivado(
                        rtl_sources=[[fn, code] for fn, code in rtl_pairs],
                        sim_sources=[[working["tb_filename"], working["tb_code"]]],
                        project_name=proj_slug,
                        part_name=part_name,
                        top_module=eff_dut_top,
                        sim_top_module=eff_sim_top,
                        xdc_text=xdc_text or proj.get("xdc_text", ""),
                        timeout_sec=300,
                    )
                except (ConnectionError, RuntimeError) as exc:
                    err_txt = str(exc)
                    last_sim_res = {
                        "status": "ERROR",
                        "sim_top_module": eff_sim_top,
                        "tb_filename": working["tb_filename"],
                        "tb_code": working["tb_code"],
                        "passed_count": 0,
                        "failed_count": 0,
                        "total_cases": 0,
                        "console_log": err_txt,
                        "errors": [err_txt],
                        "validation": val,
                        "attempts_used": attempt,
                    }
                    _push_sim_state("Failed", "ERROR", last_sim_res, attempt)
                    return {**last_sim_res, "run_id": run_id, "project": proj}

                last_sim_res = {
                    **sim_out,
                    "tb_filename": working["tb_filename"],
                    "tb_code": working["tb_code"],
                    "validation": val,
                    "attempts_used": attempt,
                }
                if sim_out.get("status") == "PASS":
                    # Persist verified RTL/TB cleanly if repaired during loop
                    if attempt > 0:
                        self.db.save_code_version(
                            project_id,
                            proj["rtl_code"],
                            proj["tb_code"],
                            label="Backup before Vivado Sim AI Repair",
                            source="backup_before_ai",
                            extra_files=proj.get("extra_files", []),
                        )
                    updated_proj = self.db.update_project(
                        project_id,
                        {
                            "rtl_filename": working["rtl_filename"],
                            "rtl_code": working["rtl_code"],
                            "tb_filename": working["tb_filename"],
                            "tb_code": working["tb_code"],
                            "extra_files": working.get("extra_files", []),
                            "top_module": eff_dut_top,
                        },
                    ) or proj
                    if attempt > 0:
                        self.db.save_code_version(
                            project_id,
                            updated_proj["rtl_code"],
                            updated_proj["tb_code"],
                            label=f"Vivado Sim PASS (repaired in {attempt} attempt(s))",
                            source="ai_verified",
                            extra_files=updated_proj.get("extra_files", []),
                        )
                    _push_sim_state("Verified", "PASS", last_sim_res, attempt)
                    return {**last_sim_res, "run_id": run_id, "project": updated_proj}

                if attempt >= max_retries or ai_err:
                    term_st = last_sim_res.get("status", "ERROR")
                    _push_sim_state("Failed", term_st, last_sim_res, attempt)
                    return {**last_sim_res, "run_id": run_id, "project": proj}

            # Attempt AI diagnosis & repair from actual Vivado log or validation errors
            _push_sim_state(
                "Analyzing compiler errors" if last_sim_res.get("status") == "ERROR" else "Analyzing functional mismatch",
                "SIMULATION RUNNING",
                {
                    **last_sim_res,
                    "status": "SIMULATION RUNNING",
                    "console_log": f"[Attempt {attempt + 1} -> Diagnosing Vivado log & repairing RTL/TB...]\n\n"
                    + (last_sim_res.get("console_log") or ""),
                },
                attempt,
            )
            diag_prompt = (
                "You are ONE single central AI VLSI Engineering Agent inside AI VLSI LAB.\n"
                "Vivado behavioral simulation (`xvlog`/`xelab`/`xsim`) failed or reported mismatches.\n"
                "Diagnose whether the error is in the design RTL (`rtl_updates`), the testbench (`tb_update`), or both, and return the COMPLETE corrected file(s).\n"
                "Ensure DUT module name, ports, widths, parameters, `$finish`, and `PASS:` / `FAIL:` + `VERIFICATION: PASS` checks are completely accurate.\n"
                "Return ONLY valid JSON:\n"
                "{\n"
                '  "bug_location": "rtl | testbench | both",\n'
                '  "root_cause": "exact cause from Vivado log",\n'
                '  "rtl_updates": { "filename.v": "COMPLETE updated RTL code (or {} if RTL is already correct)" },\n'
                '  "tb_update": null or "COMPLETE updated testbench code",\n'
                '  "sim_top_module": "exact testbench module name"\n'
                "}\n\n"
                f"DUT TOP MODULE: {eff_dut_top} | SIM TOP MODULE: {eff_sim_top}\n"
                f"PORTS: {json.dumps(val.get('detected_ports', []))}\n"
                f"RTL FILES:\n" + "\n".join(f"--- {fn} ---\n```verilog\n{c}\n```" for fn, c in rtl_pairs) + "\n"
                f"TESTBENCH ({working['tb_filename']}):\n```verilog\n{working['tb_code']}\n```\n"
                f"VIVADO CONSOLE & LOGS:\n```text\n{(last_sim_res.get('console_log') or '')[:4500]}\n```\n"
                + (f"PREVIOUS REPAIRS: {repair_history[-3:]}\n" if repair_history else "")
            )
            try:
                fix_raw = self._call_llm_json(cfg["provider"], cfg["model_name"], cfg, diag_prompt)
            except Exception as exc:
                err_txt = f"AI repair call failed: {_scrub_secrets(str(exc), cfg)}\n\n" + (last_sim_res.get("console_log") or "")
                last_sim_res["status"] = "ERROR"
                last_sim_res["console_log"] = err_txt
                _push_sim_state("Failed", "ERROR", last_sim_res, attempt)
                return {**last_sim_res, "run_id": run_id, "project": proj}

            repair_history.append(str(fix_raw.get("root_cause") or "Applied fix"))
            if isinstance(fix_raw.get("rtl_updates"), dict):
                self._apply_updates_to_snapshot(working, fix_raw["rtl_updates"], None)
            if isinstance(fix_raw.get("tb_update"), str) and fix_raw["tb_update"].strip():
                working["tb_code"] = fix_raw["tb_update"]
            if isinstance(fix_raw.get("sim_top_module"), str) and fix_raw["sim_top_module"].strip():
                resolved_sim_top = fix_raw["sim_top_module"].strip()

        term_st = last_sim_res.get("status", "ERROR")
        _push_sim_state("Failed", term_st, last_sim_res, max_retries)
        return {**last_sim_res, "run_id": run_id, "project": proj}
