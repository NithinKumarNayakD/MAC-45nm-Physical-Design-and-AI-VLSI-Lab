"""Data models and status enums shared across RTL analysis, simulation, verification, and debugging."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional


class VerificationStatus(str, Enum):
    """Explicit verification states so compilation is never confused with functional correctness."""

    NOT_RUN = "NOT_RUN"
    COMPILE_FAILED = "COMPILE_FAILED"
    SIMULATION_ERROR = "SIMULATION_ERROR"
    PASS = "PASS"
    FAIL = "FAIL"
    INCONCLUSIVE = "INCONCLUSIVE"


@dataclass
class ToolchainStatus:
    """Availability and version details for Icarus Verilog tools."""

    iverilog_available: bool
    vvp_available: bool
    iverilog_path: Optional[str] = None
    vvp_path: Optional[str] = None
    iverilog_version: Optional[str] = None
    error_message: Optional[str] = None

    @property
    def is_ready(self) -> bool:
        return self.iverilog_available and self.vvp_available


@dataclass
class CompileResult:
    """Result of compiling one or more Verilog files with iverilog."""

    success: bool
    return_code: int
    stdout: str
    stderr: str
    command: List[str] = field(default_factory=list)
    duration_ms: float = 0.0
    timed_out: bool = False
    toolchain_missing: bool = False
    warnings: List[str] = field(default_factory=list)
    safety_blocked: bool = False


@dataclass
class SimulationResult:
    """Result of compiling and simulating RTL + testbench with iverilog and vvp."""

    success: bool
    compile_result: CompileResult
    return_code: int
    stdout: str
    stderr: str
    duration_ms: float = 0.0
    timed_out: bool = False
    vcd_content: Optional[str] = None


@dataclass
class TestCaseResult:
    """Single parsed test assertion or check line from simulation output."""

    line: str
    passed: bool
    summary: str


@dataclass
class VerificationResult:
    """Functional verification verdict separated strictly from compilation status."""

    status: VerificationStatus
    compile_passed: bool
    simulation_ran: bool
    functional_verified: bool
    passed_count: int = 0
    failed_count: int = 0
    total_checks: int = 0
    details: str = ""
    case_results: List[TestCaseResult] = field(default_factory=list)


@dataclass
class DebugFinding:
    """Beginner-friendly explanation and fix guidance for a single RTL/testbench issue."""

    category: str
    severity: str  # "error", "warning", "info"
    title: str
    beginner_explanation: str
    how_to_fix: str
    file_label: str = "Design"
    line: Optional[int] = None
    matched_text: str = ""


@dataclass
class DebugContext:
    """Input bundle provided to any rule-based or AI debug backend."""

    rtl_code: str
    rtl_filename: str = "design.v"
    tb_code: str = ""
    tb_filename: str = "testbench.v"
    compile_result: Optional[CompileResult] = None
    simulation_result: Optional[SimulationResult] = None
    verification_result: Optional[VerificationResult] = None


@dataclass
class DebugReport:
    """Structured diagnostic output produced by the Debug Assistant."""

    backend_name: str
    summary: str
    findings: List[DebugFinding] = field(default_factory=list)
    suggested_rtl: Optional[str] = None
    suggested_tb: Optional[str] = None
    verification_disclaimer: str = (
        "Static suggestions are not verified until compiled and passed against a testbench."
    )
    is_verified_pass: bool = False


@dataclass
class SampleProject:
    """Metadata and Verilog source files for a built-in educational sample."""

    key: str
    name: str
    category: str
    difficulty: str
    description: str
    rtl_filename: str
    rtl_code: str
    tb_filename: str
    tb_code: str
    expected_outcome: str
    highlight_note: str = ""
