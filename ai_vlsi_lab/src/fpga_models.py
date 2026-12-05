"""Data models for Xilinx Vivado FPGA implementation, XDC validation, reports, and diagnosis."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional


class StageStatus(str, Enum):
    """Execution state of each Vivado implementation stage."""

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    PASS = "PASS"
    FAIL = "FAIL"
    SKIPPED = "SKIPPED"


@dataclass
class VivadoStatus:
    """Detection status for Xilinx Vivado CLI / GUI / Hardware Manager."""

    available: bool
    vivado_path: Optional[str] = None
    version: Optional[str] = None
    install_dir: Optional[str] = None
    hardware_manager_ready: bool = False
    error_message: Optional[str] = None


@dataclass
class BoardPinSpec:
    """Physical pin and voltage standard for a single onboard FPGA resource."""

    pin: str
    iostandard: str = "LVCMOS33"
    label: str = ""


@dataclass
class FPGABoard:
    """Known FPGA development board metadata (or custom board/part placeholder)."""

    key: str
    name: str
    vendor: str
    part: str
    family: str
    default_clock_port: str = "clk"
    default_clock_pin: str = ""
    default_clock_mhz: float = 100.0
    default_iostandard: str = "LVCMOS33"
    notes: str = ""
    sample_pins: Dict[str, str] = field(default_factory=dict)
    clock_spec: Optional[BoardPinSpec] = None
    reset_spec: Optional[BoardPinSpec] = None
    input_pin_pool: List[BoardPinSpec] = field(default_factory=list)
    output_pin_pool: List[BoardPinSpec] = field(default_factory=list)


@dataclass
class PortInfo:
    """Verilog top-module port metadata extracted for XDC generation and validation."""

    name: str
    direction: str  # input, output, inout
    width: int = 1
    msb: int = 0
    lsb: int = 0

    @property
    def expanded_names(self) -> List[str]:
        if self.width <= 1:
            return [self.name]
        step = -1 if self.msb >= self.lsb else 1
        return [f"{self.name}[{idx}]" for idx in range(self.msb, self.lsb + step, step)]


@dataclass
class XDCValidationResult:
    """Validation result comparing XDC constraints against RTL ports."""

    is_valid: bool
    has_incomplete_pins: bool
    assigned_ports: Dict[str, str] = field(default_factory=dict)
    missing_pin_ports: List[str] = field(default_factory=list)
    extra_xdc_ports: List[str] = field(default_factory=list)
    has_clock_constraint: bool = False
    safety_blocked: bool = False
    messages: List[str] = field(default_factory=list)


@dataclass
class UtilizationMetrics:
    """Parsed Vivado post-synthesis or post-implementation resource utilization."""

    lut_used: int = 0
    lut_avail: int = 0
    lut_pct: float = 0.0
    ff_used: int = 0
    ff_avail: int = 0
    ff_pct: float = 0.0
    dsp_used: int = 0
    dsp_avail: int = 0
    dsp_pct: float = 0.0
    bram_used: float = 0.0
    bram_avail: float = 0.0
    bram_pct: float = 0.0
    io_used: int = 0
    io_avail: int = 0
    io_pct: float = 0.0
    raw_summary: str = ""


@dataclass
class TimingMetrics:
    """Parsed Vivado timing summary metrics."""

    wns_ns: Optional[float] = None
    tns_ns: Optional[float] = None
    whs_ns: Optional[float] = None
    ths_ns: Optional[float] = None
    timing_met: Optional[bool] = None
    critical_path_summary: str = ""
    raw_summary: str = ""


@dataclass
class PowerMetrics:
    """Parsed Vivado power estimation metrics."""

    available: bool = False
    total_on_chip_w: Optional[float] = None
    dynamic_w: Optional[float] = None
    static_w: Optional[float] = None
    raw_summary: str = ""


@dataclass
class ImplementationStage:
    """Single step in the 8-stage Vivado FPGA progress indicator."""

    key: str
    label: str
    status: StageStatus = StageStatus.PENDING
    message: str = ""


@dataclass
class VivadoRunResult:
    """Full result of executing a Vivado Tcl workflow."""

    success: bool
    stage_reached: str
    stages: List[ImplementationStage] = field(default_factory=list)
    return_code: int = -1
    stdout: str = ""
    stderr: str = ""
    log_path: Optional[str] = None
    project_file_path: Optional[str] = None
    script_path: Optional[str] = None
    utilization_synth: Optional[UtilizationMetrics] = None
    utilization_impl: Optional[UtilizationMetrics] = None
    timing: Optional[TimingMetrics] = None
    power: Optional[PowerMetrics] = None
    bitstream_path: Optional[str] = None
    bitstream_exists: bool = False
    warnings: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    duration_sec: float = 0.0
    timed_out: bool = False


@dataclass
class FPGADiagnosisFinding:
    """Beginner-friendly explanation of a Vivado error or warning."""

    category: str
    severity: str
    title: str
    beginner_explanation: str
    how_to_fix: str
    matched_text: str = ""


@dataclass
class FPGADiagnosisReport:
    """Diagnosis bundle produced when Vivado fails or reports warnings."""

    summary: str
    findings: List[FPGADiagnosisFinding] = field(default_factory=list)
    recommended_rtl: Optional[str] = None
    recommended_xdc_note: Optional[str] = None
    requires_user_rerun_confirm: bool = True


@dataclass
class HardwareProbeResult:
    """Result from scanning or programming a physical FPGA via Vivado Hardware Manager."""

    success: bool
    targets: List[str] = field(default_factory=list)
    devices: List[str] = field(default_factory=list)
    programmed: bool = False
    stdout: str = ""
    stderr: str = ""
    message: str = ""
