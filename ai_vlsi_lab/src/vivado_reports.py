"""Parsers for Vivado utilization, timing, and power reports with beginner-friendly summaries."""

from __future__ import annotations

import re
from typing import Optional

from .fpga_models import PowerMetrics, TimingMetrics, UtilizationMetrics

_LUT_ROW_RE = re.compile(
    r"\|\s*(?:Slice LUTs\*?|CLB LUTs\*?)\s*\|\s*(\d+)\s*\|\s*\d+\s*\|\s*(\d+)\s*\|\s*([0-9.<]+)\s*\|",
    re.IGNORECASE,
)
_FF_ROW_RE = re.compile(
    r"\|\s*(?:Slice Registers|CLB Registers|Register as Flip Flop)\s*\|\s*(\d+)\s*\|\s*\d+\s*\|\s*(\d+)\s*\|\s*([0-9.<]+)\s*\|",
    re.IGNORECASE,
)
_BRAM_ROW_RE = re.compile(
    r"\|\s*Block RAM Tile\s*\|\s*([0-9.]+)\s*\|\s*\d+\s*\|\s*([0-9.]+)\s*\|\s*([0-9.<]+)\s*\|",
    re.IGNORECASE,
)
_DSP_ROW_RE = re.compile(
    r"\|\s*DSPs\s*\|\s*(\d+)\s*\|\s*\d+\s*\|\s*(\d+)\s*\|\s*([0-9.<]+)\s*\|",
    re.IGNORECASE,
)
_IO_ROW_RE = re.compile(
    r"\|\s*Bonded IOB\s*\|\s*(\d+)\s*\|\s*\d+\s*\|\s*(\d+)\s*\|\s*([0-9.<]+)\s*\|",
    re.IGNORECASE,
)

_TIMING_SUMMARY_ROW_RE = re.compile(
    r"^\s*(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+\d+\s+\d+\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)",
    re.MULTILINE,
)
_POWER_TOTAL_RE = re.compile(r"\|\s*Total On-Chip Power \(W\)\s*\|\s*([0-9.]+)\s*\|", re.IGNORECASE)
_POWER_DYN_RE = re.compile(r"\|\s*Dynamic \(W\)\s*\|\s*([0-9.]+)\s*\|", re.IGNORECASE)
_POWER_STATIC_RE = re.compile(r"\|\s*Device Static \(W\)\s*\|\s*([0-9.]+)\s*\|", re.IGNORECASE)


def _to_float_pct(raw: str) -> float:
    cleaned = raw.strip().lstrip("<")
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def parse_utilization_report(report_text: str) -> Optional[UtilizationMetrics]:
    """Extract LUT, FF, DSP, BRAM, and IOB counts from a Vivado utilization `.rpt`."""
    if not report_text or not report_text.strip():
        return None

    metrics = UtilizationMetrics(raw_summary=report_text[:4000])
    matched_any = False

    if m := _LUT_ROW_RE.search(report_text):
        metrics.lut_used = int(m.group(1))
        metrics.lut_avail = int(m.group(2))
        metrics.lut_pct = _to_float_pct(m.group(3))
        matched_any = True

    if m := _FF_ROW_RE.search(report_text):
        metrics.ff_used = int(m.group(1))
        metrics.ff_avail = int(m.group(2))
        metrics.ff_pct = _to_float_pct(m.group(3))
        matched_any = True

    if m := _BRAM_ROW_RE.search(report_text):
        metrics.bram_used = float(m.group(1))
        metrics.bram_avail = float(m.group(2))
        metrics.bram_pct = _to_float_pct(m.group(3))
        matched_any = True

    if m := _DSP_ROW_RE.search(report_text):
        metrics.dsp_used = int(m.group(1))
        metrics.dsp_avail = int(m.group(2))
        metrics.dsp_pct = _to_float_pct(m.group(3))
        matched_any = True

    if m := _IO_ROW_RE.search(report_text):
        metrics.io_used = int(m.group(1))
        metrics.io_avail = int(m.group(2))
        metrics.io_pct = _to_float_pct(m.group(3))
        matched_any = True

    return metrics if matched_any else None


def parse_timing_report(report_text: str) -> Optional[TimingMetrics]:
    """Extract WNS/TNS/WHS/THS and critical-path snippet from `report_timing_summary`."""
    if not report_text or not report_text.strip():
        return None

    metrics = TimingMetrics(raw_summary=report_text[:5000])
    low = report_text.lower()

    if "all user specified timing constraints are met" in low:
        metrics.timing_met = True
    elif "timing constraints are not met" in low:
        metrics.timing_met = False

    # Look inside Design Timing Summary section first
    summary_idx = report_text.find("Design Timing Summary")
    search_slice = report_text[summary_idx : summary_idx + 1500] if summary_idx != -1 else report_text
    m = _TIMING_SUMMARY_ROW_RE.search(search_slice)
    if m:
        metrics.wns_ns = float(m.group(1))
        metrics.tns_ns = float(m.group(2))
        metrics.whs_ns = float(m.group(3))
        metrics.ths_ns = float(m.group(4))
        if metrics.timing_met is None:
            metrics.timing_met = (metrics.wns_ns >= 0.0 and metrics.whs_ns >= 0.0)
    elif "no timing paths found" in low or "there are no user specified timing constraints" in low:
        metrics.critical_path_summary = (
            "No clocked timing paths or no `create_clock` constraint found (combinational or unconstrained design)."
        )

    # Extract brief critical path summary if available
    path_lines = []
    for line in report_text.splitlines():
        s = line.strip()
        if s.startswith(("Slack (", "Source:", "Destination:", "Data Path Delay:", "Requirement:")):
            path_lines.append(s)
        if len(path_lines) >= 6:
            break
    if path_lines:
        metrics.critical_path_summary = "\n".join(path_lines)

    return metrics


def parse_power_report(report_text: str) -> PowerMetrics:
    """Extract on-chip power numbers from Vivado `report_power` output."""
    if not report_text or not report_text.strip():
        return PowerMetrics(available=False)

    total_m = _POWER_TOTAL_RE.search(report_text)
    dyn_m = _POWER_DYN_RE.search(report_text)
    stat_m = _POWER_STATIC_RE.search(report_text)

    if not total_m and not dyn_m and not stat_m:
        return PowerMetrics(available=False, raw_summary=report_text[:2000])

    return PowerMetrics(
        available=True,
        total_on_chip_w=float(total_m.group(1)) if total_m else None,
        dynamic_w=float(dyn_m.group(1)) if dyn_m else None,
        static_w=float(stat_m.group(1)) if stat_m else None,
        raw_summary=report_text[:3000],
    )


def explain_implementation_results_for_beginners(
    util: Optional[UtilizationMetrics],
    timing: Optional[TimingMetrics],
    power: Optional[PowerMetrics],
) -> list[str]:
    """Generate simple, plain-English takeaways explaining Vivado reports to beginners."""
    explanations: list[str] = []

    if util is not None:
        explanations.append(
            f"**Logic Usage (LUTs & Flip-Flops):** Your circuit uses **{util.lut_used}** Look-Up Tables "
            f"({util.lut_pct:.2f}% of {util.lut_avail}) for combinational logic and **{util.ff_used}** Flip-Flops "
            f"({util.ff_pct:.2f}% of {util.ff_avail}) for clocked state/registers."
        )
        if util.dsp_used > 0 or util.bram_used > 0:
            explanations.append(
                f"**Dedicated Blocks:** Used **{util.dsp_used}** DSP math slices and **{util.bram_used}** Block RAM tiles."
            )
        else:
            explanations.append(
                "**Dedicated Blocks:** 0 DSPs and 0 Block RAMs needed—everything fits cleanly in standard FPGA fabric."
            )

    if timing is not None:
        if timing.wns_ns is not None:
            if timing.wns_ns >= 0:
                explanations.append(
                    f"**Timing Margin (WNS = {timing.wns_ns:.3f} ns):** Positive slack means signals arrive *before* the next clock edge. "
                    "Your design safely meets its target clock frequency."
                )
            else:
                explanations.append(
                    f"**Timing Violation (WNS = {timing.wns_ns:.3f} ns):** Negative slack means at least one signal path is too slow for the clock period. "
                    "Lower the clock frequency or add pipeline registers."
                )
        elif timing.critical_path_summary:
            explanations.append(f"**Timing Summary:** {timing.critical_path_summary}")

    if power is not None and power.available and power.total_on_chip_w is not None:
        explanations.append(
            f"**Estimated Power ({power.total_on_chip_w:.3f} W total):** "
            f"{power.dynamic_w or 0.0:.3f} W dynamic (switching activity) + {power.static_w or 0.0:.3f} W static (chip leakage)."
        )

    return explanations
