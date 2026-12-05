"""Registry and loader for built-in educational VLSI sample projects."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List

from .models import SampleProject

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SAMPLES_DIR = PROJECT_ROOT / "sample_projects"


def _read_sample_file(folder: str, filename: str) -> str:
    path = SAMPLES_DIR / folder / filename
    return path.read_text(encoding="utf-8")


def get_sample_projects() -> List[SampleProject]:
    """Return all built-in sample RTL + testbench projects in curated order."""
    return [
        SampleProject(
            key="half_adder",
            name="Half Adder",
            category="Combinational Logic",
            difficulty="Beginner",
            description="Adds two 1-bit inputs (`a`, `b`) and outputs `sum` and `carry`.",
            rtl_filename="half_adder.v",
            rtl_code=_read_sample_file("half_adder", "half_adder.v"),
            tb_filename="half_adder_tb.v",
            tb_code=_read_sample_file("half_adder", "half_adder_tb.v"),
            expected_outcome="PASS (4/4 combinations verified)",
            highlight_note="Great starting circuit: demonstrates XOR for sum and AND for carry.",
        ),
        SampleProject(
            key="full_adder",
            name="Full Adder (with Testbench)",
            category="Combinational Logic",
            difficulty="Beginner",
            description="Adds two 1-bit inputs (`a`, `b`) plus carry-in (`cin`) to output `sum` and `cout`.",
            rtl_filename="full_adder.v",
            rtl_code=_read_sample_file("full_adder", "full_adder.v"),
            tb_filename="full_adder_tb.v",
            tb_code=_read_sample_file("full_adder", "full_adder_tb.v"),
            expected_outcome="PASS (8/8 truth-table combinations verified)",
            highlight_note="Exhaustive 3-input truth-table self-checking testbench.",
        ),
        SampleProject(
            key="counter_4bit",
            name="4-Bit Synchronous Counter",
            category="Sequential Logic",
            difficulty="Intermediate",
            description="Clocked 4-bit up-counter with synchronous active-high reset (`rst`) and enable (`en`).",
            rtl_filename="counter_4bit.v",
            rtl_code=_read_sample_file("counter_4bit", "counter_4bit.v"),
            tb_filename="counter_4bit_tb.v",
            tb_code=_read_sample_file("counter_4bit", "counter_4bit_tb.v"),
            expected_outcome="PASS (reset, 0..15 rollover, and enable hold verified)",
            highlight_note="Demonstrates `always @(posedge clk)` non-blocking assignments (`<=`).",
        ),
        SampleProject(
            key="adder_4bit_buggy",
            name="4-Bit Adder (Buggy Carry-Width)",
            category="Bug Demo / Verification",
            difficulty="Educational Demo",
            description=(
                "Compiles cleanly with ZERO syntax errors, yet FAILS functionally because `output [3:0] sum` "
                "drops the 5th carry bit when adding `15 + 1`."
            ),
            rtl_filename="adder_4bit.v",
            rtl_code=_read_sample_file("adder_4bit_buggy", "adder_4bit.v"),
            tb_filename="adder_4bit_tb.v",
            tb_code=_read_sample_file("adder_4bit_buggy", "adder_4bit_tb.v"),
            expected_outcome="FAIL (15 + 1 outputs 0 instead of 16; carry bit lost!)",
            highlight_note="Proves why compilation success does NOT guarantee functional correctness.",
        ),
        SampleProject(
            key="adder_4bit_fixed",
            name="4-Bit Adder (Corrected 5-Bit Output)",
            category="Bug Demo / Verification",
            difficulty="Educational Demo",
            description=(
                "Corrected version widening `sum` to `output wire [4:0] sum` so `15 + 1 = 16` (`5'b10000`) "
                "preserves the carry-out bit."
            ),
            rtl_filename="adder_4bit.v",
            rtl_code=_read_sample_file("adder_4bit_fixed", "adder_4bit.v"),
            tb_filename="adder_4bit_tb.v",
            tb_code=_read_sample_file("adder_4bit_fixed", "adder_4bit_tb.v"),
            expected_outcome="PASS (5/5 addition cases including 15 + 1 = 16 and 15 + 15 = 30)",
            highlight_note="Shows the exact before/after fix for carry-width overflow.",
        ),
    ]


def get_sample_map() -> Dict[str, SampleProject]:
    """Return sample projects indexed by key."""
    return {sample.key: sample for sample in get_sample_projects()}
