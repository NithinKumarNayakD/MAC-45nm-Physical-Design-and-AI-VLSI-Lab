"""Beginner-friendly Vivado error diagnosis and correction advisor (Step 10)."""

from __future__ import annotations

import re
from typing import List, Optional

from .fpga_models import FPGADiagnosisFinding, FPGADiagnosisReport, VivadoRunResult


def diagnose_vivado_run(
    run_result: VivadoRunResult,
    rtl_code: str = "",
    top_module: str = "",
) -> FPGADiagnosisReport:
    """Analyze Vivado errors, warnings, and timing metrics without fabricating success."""
    findings: List[FPGADiagnosisFinding] = []
    combined_lines = (
        list(run_result.errors)
        + list(run_result.warnings)
        + [line.strip() for line in (run_result.stdout or "").splitlines() if "ERROR:" in line or "CRITICAL WARNING:" in line]
    )
    seen: set[str] = set()
    recommended_rtl: Optional[str] = None
    recommended_xdc_note: Optional[str] = None

    for line in combined_lines:
        clean = line.strip()
        if not clean or clean in seen:
            continue
        seen.add(clean)
        low = clean.lower()

        # 1. Incorrect top module
        if "cannot find top module" in low or ("top module" in low and "not found" in low) or "[synth 8-439]" in low:
            findings.append(
                FPGADiagnosisFinding(
                    category="Top Module Mismatch",
                    severity="error",
                    title=f"Top module `{top_module or '?'}` not found in Verilog files",
                    beginner_explanation=(
                        "Vivado was told to start synthesis at a top module name that does not match any `module <name>` "
                        "inside the selected RTL source files."
                    ),
                    how_to_fix="Check the exact spelling (case-sensitive) of `module <name>` in your RTL and update the Top Module setting.",
                    matched_text=clean,
                )
            )
        # 2. Wrong FPGA part
        elif "invalid part" in low or ("part" in low and "not found" in low) or "[board 49-" in low:
            findings.append(
                FPGADiagnosisFinding(
                    category="Invalid FPGA Part",
                    severity="error",
                    title="Target FPGA part number was rejected by Vivado",
                    beginner_explanation=(
                        "The FPGA part string does not match a device installed in this Vivado version (e.g., missing speed grade or typo)."
                    ),
                    how_to_fix="Verify the exact part string (such as `xc7a35tcpg236-1`) in Step 1.",
                    matched_text=clean,
                )
            )
        # 3. Missing / incomplete XDC pin or IOSTANDARD constraints
        elif "[drc ucic-1]" in low or "[drc ucio-1]" in low or "[drc nstd-1]" in low or "unconstrained logical port" in low or "unspecified i/o standard" in low:
            recommended_xdc_note = "Assign `PACKAGE_PIN` and `IOSTANDARD` (e.g., `LVCMOS33`) to every RTL port in Step 3."
            findings.append(
                FPGADiagnosisFinding(
                    category="Missing Pin / I/O Constraints",
                    severity="error",
                    title="Bitstream blocked because some FPGA pins or IOSTANDARDs are unconstrained",
                    beginner_explanation=(
                        "Vivado requires every top-level input and output port to be mapped to a physical FPGA pin (`PACKAGE_PIN`) "
                        "and voltage standard (`IOSTANDARD`) before creating a bitstream."
                    ),
                    how_to_fix=recommended_xdc_note,
                    matched_text=clean,
                )
            )
        # 4. Invalid pin assignment
        elif "[common 17-69]" in low or "invalid pin" in low or "cannot set loc" in low or "package_pin" in low and "error" in low:
            findings.append(
                FPGADiagnosisFinding(
                    category="Invalid Pin Assignment",
                    severity="error",
                    title="Invalid `PACKAGE_PIN` or port name in XDC",
                    beginner_explanation=(
                        "The XDC file assigns a pin name that does not exist on this FPGA package, or references a port name not in the RTL."
                    ),
                    how_to_fix="Check your board's Master XDC for valid pin names and verify exact `get_ports { ... }` spelling.",
                    matched_text=clean,
                )
            )
        # 5. Missing file
        elif "cannot open file" in low or "no such file" in low:
            findings.append(
                FPGADiagnosisFinding(
                    category="Missing Source File",
                    severity="error",
                    title="Vivado could not find a referenced Verilog or XDC file",
                    beginner_explanation="One of the source or constraint file paths passed to Vivado does not exist on disk.",
                    how_to_fix="Verify all RTL and XDC files are saved cleanly before running Vivado.",
                    matched_text=clean,
                )
            )
        # 6. Non-synthesizable Verilog constructs in RTL
        elif any(tok in low for tok in ["$display", "$finish", "$dumpfile", "unsynthesizable", "initial statement", "wait statement"]):
            findings.append(
                FPGADiagnosisFinding(
                    category="Unsupported / Non-Synthesizable RTL",
                    severity="warning",
                    title="Testbench-only construct detected in synthesizable RTL",
                    beginner_explanation=(
                        "Commands like `#10` delays, `$display`, `$dumpfile`, or `$finish` are for simulation testbenches only—"
                        "they cannot turn into physical FPGA gates."
                    ),
                    how_to_fix="Keep simulation commands inside your `_tb.v` testbench and ensure your RTL uses synthesizable `assign` / `always` logic.",
                    matched_text=clean,
                )
            )
        # 7. Generic error fallback
        elif "error" in low:
            findings.append(
                FPGADiagnosisFinding(
                    category="Vivado Tool Error",
                    severity="error",
                    title="Vivado reported an error",
                    beginner_explanation=f"Vivado stopped with: {clean}",
                    how_to_fix="Review the Vivado console log in `fpga_output/logs/` and fix the reported line or constraint.",
                    matched_text=clean,
                )
            )

    # Check timing violations
    if run_result.timing and run_result.timing.wns_ns is not None and run_result.timing.wns_ns < 0:
        findings.append(
            FPGADiagnosisFinding(
                category="Timing Violation",
                severity="warning",
                title=f"Negative Worst Negative Slack (WNS = {run_result.timing.wns_ns:.3f} ns)",
                beginner_explanation=(
                    "Signals are taking longer than one clock cycle to travel between flip-flops."
                ),
                how_to_fix="Increase the clock period in XDC (lower clock frequency) or pipeline long combinational paths.",
            )
        )

    # Static check on RTL for accidental testbench directives if Vivado failed
    if not run_result.success and rtl_code:
        if re.search(r"\$(?:display|finish|dumpfile|dumpvars)\b", rtl_code):
            stripped_lines = [
                ln for ln in rtl_code.splitlines() if not re.search(r"\$(?:display|finish|dumpfile|dumpvars)\b", ln)
            ]
            recommended_rtl = "\n".join(stripped_lines) + "\n"

    if run_result.timed_out:
        findings.insert(
            0,
            FPGADiagnosisFinding(
                category="Execution Timeout",
                severity="error",
                title="Vivado process timed out",
                beginner_explanation="The Vivado batch stage took longer than the configured safety timeout.",
                how_to_fix="Inspect the partial log in `fpga_output/logs/` or increase the timeout for larger designs.",
            ),
        )

    summary = (
        "Vivado flow completed cleanly."
        if run_result.success
        else f"Vivado stopped at `{run_result.stage_reached}` with {len(findings) or 1} issue(s) requiring attention."
    )

    return FPGADiagnosisReport(
        summary=summary,
        findings=findings,
        recommended_rtl=recommended_rtl,
        recommended_xdc_note=recommended_xdc_note,
        requires_user_rerun_confirm=True,
    )
