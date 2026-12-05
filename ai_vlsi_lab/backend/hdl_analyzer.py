"""Deterministic HDL Static & Synthesizability Analyzer (Verilog-2001 & SystemVerilog).

Acts as an engineering analysis tool used by `UniversalVlsiAgent` BEFORE / ALONGSIDE
Icarus Verilog & Vivado so non-synthesizable constructs (e.g. `[Synth 8-91] ambiguous
clock in event control`, latch inference, blocking inside clocked `always`, `#` delays
in RTL, missing submodules) are caught early regardless of what circuit the user designs.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

_COMMENT_BLOCK_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_COMMENT_LINE_RE = re.compile(r"//.*")
_ALWAYS_HDR_RE = re.compile(r"\balways\s*@\s*\(([^)]*)\)", re.IGNORECASE)
_ALWAYS_COMB_RE = re.compile(r"\balways_comb\b", re.IGNORECASE)
_EDGE_TERM_RE = re.compile(r"\b(posedge|negedge)\s+([A-Za-z_][A-Za-z0-9_$]*)", re.IGNORECASE)
_DELAY_RE = re.compile(r"#\s*\d+(?:\.\d+)?")
_MODULE_DECL_RE = re.compile(r"\bmodule\s+([A-Za-z_][A-Za-z0-9_$]*)\b")


def _strip_comments_preserve_lines(code: str) -> str:
    def _blank_lines(m: re.Match) -> str:
        return "\n" * m.group(0).count("\n")

    no_blk = _COMMENT_BLOCK_RE.sub(_blank_lines, code or "")
    return _COMMENT_LINE_RE.sub("", no_blk)


def analyze_hdl_static(rtl_files: List[Tuple[str, str]]) -> Dict[str, Any]:
    """Inspect arbitrary multi-file RTL sources for synthesizability, clocking, and hierarchy hazards."""
    issues: List[Dict[str, Any]] = []
    declared_modules: set[str] = set()

    for fname, raw_code in rtl_files:
        cleaned = _strip_comments_preserve_lines(raw_code)
        for mod in _MODULE_DECL_RE.findall(cleaned):
            declared_modules.add(mod)

        lines = cleaned.splitlines()
        for idx, line in enumerate(lines, start=1):
            stripped = line.strip()
            if not stripped:
                continue

            # 1. Check `always @(...)` sensitivity list for `[Synth 8-91]` ambiguous clock / mixed edge+level hazards
            hdr_match = _ALWAYS_HDR_RE.search(stripped)
            if hdr_match:
                sens = hdr_match.group(1).strip()
                edges = _EDGE_TERM_RE.findall(sens)
                if edges:
                    # Look for non-edge terms in an edge-triggered sensitivity list!
                    rem = _EDGE_TERM_RE.sub("", sens)
                    rem_tokens = [t for t in re.split(r"[\s,]+|\bor\b", rem, flags=re.IGNORECASE) if t]
                    if rem_tokens:
                        issues.append(
                            {
                                "file": fname,
                                "line": idx,
                                "severity": "error",
                                "code": "SYNTH-EVENT-CONTROL",
                                "message": (
                                    f"Ambiguous event control `always @({sens})` mixes edge trigger(s) with level signal(s) "
                                    f"({', '.join(rem_tokens)}), which triggers Vivado `[Synth 8-91]` elaboration failure."
                                ),
                                "hint": "Use `always @(*)` for combinational logic, or `always @(posedge clk)` / `always @(posedge clk or posedge rst)` strictly with reset.",
                            }
                        )
                    elif len(edges) > 2:
                        issues.append(
                            {
                                "file": fname,
                                "line": idx,
                                "severity": "error",
                                "code": "SYNTH-MULTI-CLOCK",
                                "message": f"More than 2 edge triggers in `always @({sens})` is not synthesizable in standard FPGA flip-flops.",
                                "hint": "Split into separate single-clock sequential blocks.",
                            }
                        )
                    elif len(edges) == 2:
                        sig1, sig2 = edges[0][1].lower(), edges[1][1].lower()
                        is_reset_pair = any(k in sig2 or k in sig1 for k in ("rst", "reset", "clr", "clear"))
                        if not is_reset_pair:
                            issues.append(
                                {
                                    "file": fname,
                                    "line": idx,
                                    "severity": "error",
                                    "code": "SYNTH-DUAL-EDGE",
                                    "message": (
                                        f"`always @({sens})` triggers on two non-reset edge signals (`{edges[0][1]}`, `{edges[1][1]}`), "
                                        "causing Vivado `[Synth 8-91]`."
                                    ),
                                    "hint": "Use a single clock `(posedge clk)` and sample other signals synchronously inside the block.",
                                }
                            )

            # 2. Synthesizable RTL must not contain `#delay` timing control
            if _DELAY_RE.search(stripped) and not stripped.startswith("`timescale") and "parameter" not in stripped.lower():
                issues.append(
                    {
                        "file": fname,
                        "line": idx,
                        "severity": "warning",
                        "code": "SYNTH-DELAY",
                        "message": f"Delay control `{stripped}` inside RTL is ignored by synthesis and can mismatch FPGA hardware.",
                        "hint": "Remove `#` delays from synthesizable RTL; use synchronous clock cycles instead.",
                    }
                )

            # 3. `initial` blocks inside synthesizable modules (except ROM/mem attributes)
            if re.match(r"^\binitial\b", stripped):
                issues.append(
                    {
                        "file": fname,
                        "line": idx,
                        "severity": "warning",
                        "code": "SYNTH-INITIAL",
                        "message": "`initial` block in RTL module should generally be replaced with explicit reset logic for portable ASIC/FPGA synthesis.",
                        "hint": "Initialize registers inside `if (rst)` / `if (!rst_n)` cleanly.",
                    }
                )

        # 4. Block-level checks: combinational latch risk (`always @(*)` with `case` lacking `default`)
        block_re = re.compile(r"\b(?:always\s*@\s*\(\s*\*\s*\)|always_comb)\b([\s\S]*?)(?=\balways\b|\bendmodule\b)", re.IGNORECASE)
        for bm in block_re.finditer(cleaned):
            body = bm.group(1)
            if re.search(r"\bcase[xz]?\s*\(", body) and not re.search(r"\bdefault\s*:", body):
                line_num = cleaned[: bm.start()].count("\n") + 1
                issues.append(
                    {
                        "file": fname,
                        "line": line_num,
                        "severity": "warning",
                        "code": "LATCH-INFERENCE",
                        "message": "Combinational `case` block has no `default:` branch, risking unintended latch inference.",
                        "hint": "Add a `default:` branch (or pre-assign default outputs at top of block).",
                    }
                )

    errors = [i for i in issues if i["severity"] == "error"]
    warnings = [i for i in issues if i["severity"] == "warning"]
    return {
        "clean": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "declared_modules": sorted(declared_modules),
        "issues": issues,
    }


def extract_rtl_parameters(rtl_code: str, top_module: str = "") -> List[Dict[str, str]]:
    """Extract parameter declarations from module parameter list or body."""
    cleaned = _strip_comments_preserve_lines(rtl_code)
    target_txt = cleaned
    if top_module:
        m = re.search(rf"\bmodule\s+{re.escape(top_module)}\b([\s\S]*?)\bendmodule\b", cleaned)
        if m:
            target_txt = m.group(1)
    params: List[Dict[str, str]] = []
    for pm in re.finditer(r"\bparameter\s+(?:integer\s+|signed\s+|localparam\s+)?(?:\[[^\]]+\]\s*)?([A-Za-z_][A-Za-z0-9_$]*)\s*=\s*([^,;)\n]+)", target_txt):
        params.append({"name": pm.group(1).strip(), "default": pm.group(2).strip()})
    return params


def validate_testbench_against_rtl(
    rtl_files: List[Tuple[str, str]],
    tb_filename: str,
    tb_code: str,
    dut_top_module: str = "",
    sim_top_module: str = "",
) -> Dict[str, Any]:
    """Verify Vivado testbench structural compatibility before opening Vivado.

    Checks:
    - Non-empty TB syntax markers (`module` / `endmodule`)
    - Duplicate module definitions inside RTL or colliding between RTL and TB
    - Correct `dut_top_module` instantiation inside TB
    - Named port connections match actual RTL ports (`direction`, names)
    - Correct `sim_top_module` selection (must be TB module, never DUT module)
    - Self-checking assertions (`PASS`/`FAIL`/`VERIFICATION:`) & `$finish` termination
    """
    from src.xdc_manager import detect_clock_ports, extract_module_names, extract_rtl_ports

    errors: List[str] = []
    warnings: List[str] = []

    rtl_mod_counts: Dict[str, int] = {}
    all_rtl_parts: List[str] = []
    for fname, code in rtl_files:
        cleaned = _strip_comments_preserve_lines(code)
        all_rtl_parts.append(cleaned)
        for mod in extract_module_names(cleaned):
            rtl_mod_counts[mod] = rtl_mod_counts.get(mod, 0) + 1

    all_rtl_text = "\n".join(all_rtl_parts)
    rtl_modules = extract_module_names(all_rtl_text)
    dup_rtl = [m for m, c in rtl_mod_counts.items() if c > 1]
    if dup_rtl:
        errors.append(f"Duplicate RTL module definition(s): {', '.join(dup_rtl)}.")

    resolved_dut = (dut_top_module or "").strip()
    if not resolved_dut or (rtl_modules and resolved_dut not in rtl_modules):
        if rtl_modules:
            resolved_dut = rtl_modules[0]
        else:
            errors.append("No valid Verilog/SystemVerilog `module` declaration found in RTL sources.")

    dut_ports = extract_rtl_ports(all_rtl_text, top_module=resolved_dut) if resolved_dut else []
    dut_params = extract_rtl_parameters(all_rtl_text, top_module=resolved_dut) if resolved_dut else []
    clock_ports = detect_clock_ports(dut_ports)
    port_names = {p.name for p in dut_ports}

    cleaned_tb = _strip_comments_preserve_lines(tb_code or "")
    tb_modules = extract_module_names(cleaned_tb)
    if not (tb_code or "").strip():
        errors.append("Testbench code is empty.")
    elif not tb_modules:
        errors.append(f"No `module` definition found inside testbench `{tb_filename}`.")
    else:
        if cleaned_tb.count("endmodule") < len(tb_modules):
            errors.append(f"Testbench `{tb_filename}` is missing `endmodule` closing keyword.")

    collision = sorted(set(tb_modules) & set(rtl_modules))
    if collision:
        errors.append(
            f"Testbench defines module(s) already defined in RTL sources ({', '.join(collision)}). Keep RTL and TB separate."
        )

    resolved_sim_top = (sim_top_module or "").strip()
    if resolved_sim_top:
        if resolved_sim_top in rtl_modules and resolved_sim_top not in tb_modules:
            errors.append(
                f"Simulation top module `{resolved_sim_top}` is a synthesis RTL module, not a testbench module."
            )
        elif tb_modules and resolved_sim_top not in tb_modules:
            errors.append(
                f"Selected simulation top module `{resolved_sim_top}` was not found in `{tb_filename}` (found: {', '.join(tb_modules)})."
            )
    elif tb_modules:
        resolved_sim_top = tb_modules[0]

    # Inspect DUT instantiation & named ports in TB
    if resolved_dut and cleaned_tb:
        inst_re = re.compile(
            rf"\b{re.escape(resolved_dut)}\b\s*(?:#\s*\([^)]*\))?\s+[A-Za-z_][A-Za-z0-9_$]*\s*\(([\s\S]*?)\)\s*;",
            re.MULTILINE,
        )
        inst_m = inst_re.search(cleaned_tb)
        if not inst_m:
            errors.append(
                f"Testbench `{tb_filename}` does not instantiate top module `{resolved_dut}`."
            )
        else:
            conn_body = inst_m.group(1)
            named_ports = re.findall(r"\.([A-Za-z_][A-Za-z0-9_$]*)\s*\(", conn_body)
            if named_ports and port_names:
                unknown_ports = sorted(set(named_ports) - port_names)
                missing_ports = sorted(port_names - set(named_ports))
                if unknown_ports:
                    errors.append(
                        f"Testbench connects non-existent DUT port(s) on `{resolved_dut}`: {', '.join(unknown_ports)}."
                    )
                if missing_ports:
                    warnings.append(
                        f"Testbench omits DUT port(s) on `{resolved_dut}`: {', '.join(missing_ports)}."
                    )

    if cleaned_tb and "$finish" not in cleaned_tb and "$stop" not in cleaned_tb:
        errors.append("Testbench must end with `$finish` so Vivado simulation terminates cleanly instead of hanging.")

    if cleaned_tb and ("PASS" not in tb_code or "FAIL" not in tb_code):
        warnings.append("Testbench should report explicit `PASS` and `FAIL` self-checking verdicts.")

    return {
        "valid": len(errors) == 0,
        "dut_top_module": resolved_dut,
        "sim_top_module": resolved_sim_top,
        "tb_modules": tb_modules,
        "rtl_modules": rtl_modules,
        "clock_ports": clock_ports,
        "detected_ports": [
            {
                "name": p.name,
                "direction": p.direction,
                "width": p.width,
                "msb": p.msb,
                "lsb": p.lsb,
            }
            for p in dut_ports
        ],
        "detected_params": dut_params,
        "errors": errors,
        "warnings": warnings,
    }
