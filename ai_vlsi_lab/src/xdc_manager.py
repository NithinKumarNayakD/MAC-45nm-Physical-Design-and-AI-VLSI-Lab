"""Verilog port extraction, board pin auto-assignment, XDC generation, and XDC validation."""

from __future__ import annotations

import ast
import operator
import re
from typing import Dict, List, Optional, Tuple

from .fpga_models import FPGABoard, PortInfo, XDCValidationResult

_COMMENT_BLOCK_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_COMMENT_LINE_RE = re.compile(r"//.*")
_MODULE_HEADER_RE = re.compile(
    r"\bmodule\s+([A-Za-z_][A-Za-z0-9_$]*)\s*(?:#\s*\([^)]*\))?\s*\((.*?)\)\s*;",
    re.DOTALL,
)
_ANSI_PORT_RE = re.compile(
    r"\b(input|output|inout)\s+(?:(?:wire|reg|logic)\s+)?(?:signed\s+)?(?:\[([^\]:]+)\s*:\s*([^\]]+)\]\s*)?([A-Za-z_][A-Za-z0-9_$]*(?:\s*,\s*[A-Za-z_][A-Za-z0-9_$]*)*)"
)
_BODY_PORT_RE = re.compile(
    r"^\s*(input|output|inout)\s+(?:(?:wire|reg|logic)\s+)?(?:signed\s+)?(?:\[([^\]:]+)\s*:\s*([^\]]+)\]\s*)?([A-Za-z_][A-Za-z0-9_$]*(?:\s*,\s*[A-Za-z_][A-Za-z0-9_$]*)*)\s*;",
    re.MULTILINE,
)
_GET_PORT_EXPR = r"\[get_ports\s+(?:\{\s*([^}]+?)\s*\}|([A-Za-z0-9_$*]+(?:\[\d+\])?))\s*\]"
_SET_PROP_PIN_RE = re.compile(
    rf"PACKAGE_PIN\s+([A-Za-z0-9_]+).*?{_GET_PORT_EXPR}",
    re.IGNORECASE,
)
_CREATE_CLOCK_RE = re.compile(
    rf"create_clock\b.*?{_GET_PORT_EXPR}",
    re.IGNORECASE,
)
_GET_PORTS_RE = re.compile(_GET_PORT_EXPR, re.IGNORECASE)

_DANGEROUS_XDC_PATTERNS = [
    (re.compile(r"\bexec\b", re.IGNORECASE), "Shell `exec` command is blocked in XDC files."),
    (re.compile(r"\bfile\s+(?:delete|copy|rename|mkdir)\b", re.IGNORECASE), "Tcl filesystem commands are blocked in XDC files."),
    (re.compile(r"\bsource\b", re.IGNORECASE), "External `source` directives are blocked in uploaded XDC files."),
    (re.compile(r"\bopen\s+", re.IGNORECASE), "Tcl `open` I/O commands are blocked in XDC files."),
]

_CLOCK_NAME_CANDIDATES = {"clk", "clock", "clk_i", "sys_clk", "i_clk", "mclk"}
_RESET_NAME_CANDIDATES = {"rst", "reset", "rst_n", "reset_n", "areset", "rst_i"}


def _strip_comments(code: str) -> str:
    no_block = _COMMENT_BLOCK_RE.sub("", code or "")
    return _COMMENT_LINE_RE.sub("", no_block)


def extract_module_names(rtl_code: str) -> List[str]:
    clean = _strip_comments(rtl_code)
    return re.findall(r"\bmodule\s+([A-Za-z_][A-Za-z0-9_$]*)\b", clean)


_SAFE_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.FloorDiv: operator.floordiv,
}


def _eval_const_expr(expr: str, params: Dict[str, int]) -> Optional[int]:
    """Safely evaluate integer constant/parameter expressions like `DATA_WIDTH-1`."""
    try:
        node = ast.parse(expr.strip(), mode="eval").body
    except SyntaxError:
        return None

    def _walk(n: ast.AST) -> int:
        if isinstance(n, ast.Constant) and isinstance(n.value, int):
            return int(n.value)
        if isinstance(n, ast.Name) and n.id in params:
            return params[n.id]
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -_walk(n.operand)
        if isinstance(n, ast.BinOp) and type(n.op) in _SAFE_OPS:
            return _SAFE_OPS[type(n.op)](_walk(n.left), _walk(n.right))
        raise ValueError("Unsupported expression")

    try:
        return _walk(node)
    except (ValueError, ZeroDivisionError):
        return None


def _extract_parameters(clean_code: str) -> Dict[str, int]:
    params: Dict[str, int] = {}
    for m in re.finditer(r"\b(?:parameter|localparam)\s+(?:integer\s+)?([A-Za-z_][A-Za-z0-9_$]*)\s*=\s*([^,;)\n]+)", clean_code):
        name, val_expr = m.group(1), m.group(2).strip()
        val = _eval_const_expr(val_expr, params)
        if val is not None:
            params[name] = val
    return params


def extract_rtl_ports(rtl_code: str, top_module: Optional[str] = None) -> List[PortInfo]:
    """Extract ordered PortInfo list from the specified (or first) Verilog module."""
    clean = _strip_comments(rtl_code)
    matches = list(_MODULE_HEADER_RE.finditer(clean))
    if not matches:
        return []

    params = _extract_parameters(clean)
    target_match = matches[0]
    if top_module:
        for m in matches:
            if m.group(1) == top_module:
                target_match = m
                break

    header_body = target_match.group(2)
    ports: List[PortInfo] = []

    last_dir = None
    last_width = 1
    last_msb = 0
    last_lsb = 0
    ansi_found = False

    def _parse_range(msb_raw: Optional[str], lsb_raw: Optional[str]) -> Tuple[int, int, int]:
        if msb_raw is None or lsb_raw is None:
            return 1, 0, 0
        msb_v = _eval_const_expr(msb_raw, params)
        lsb_v = _eval_const_expr(lsb_raw, params)
        if msb_v is None or lsb_v is None:
            return 1, 0, 0
        return abs(msb_v - lsb_v) + 1, msb_v, lsb_v

    for chunk in header_body.split(","):
        chunk_s = chunk.strip()
        if not chunk_s:
            continue
        m = _ANSI_PORT_RE.search(chunk_s)
        if m:
            ansi_found = True
            direction, msb_s, lsb_s, names_str = m.groups()
            width, msb, lsb = _parse_range(msb_s, lsb_s)
            last_dir, last_width, last_msb, last_lsb = direction, width, msb, lsb
            for raw_n in names_str.split(","):
                n = raw_n.strip()
                if n:
                    ports.append(PortInfo(name=n, direction=direction, width=width, msb=msb, lsb=lsb))
        elif ansi_found and last_dir is not None:
            toks = re.findall(r"[A-Za-z_][A-Za-z0-9_$]*", chunk_s)
            if toks:
                ports.append(PortInfo(name=toks[-1], direction=last_dir, width=last_width, msb=last_msb, lsb=last_lsb))

    if ports:
        return ports

    header_names = [t.strip() for t in header_body.split(",") if t.strip()]
    body_map: Dict[str, PortInfo] = {}
    module_start = target_match.end()
    endmodule_m = re.search(r"\bendmodule\b", clean[module_start:])
    module_body = clean[module_start : module_start + endmodule_m.start()] if endmodule_m else clean[module_start:]

    for bm in _BODY_PORT_RE.finditer(module_body):
        direction, msb_s, lsb_s, names_str = bm.groups()
        width, msb, lsb = _parse_range(msb_s, lsb_s)
        for raw_n in names_str.split(","):
            n = raw_n.strip()
            if n:
                body_map[n] = PortInfo(name=n, direction=direction, width=width, msb=msb, lsb=lsb)

    for hn in header_names:
        if hn in body_map:
            ports.append(body_map[hn])
    return ports


def detect_clock_ports(ports: List[PortInfo]) -> List[str]:
    """Identify input 1-bit ports that appear to be clock signals."""
    clocks: List[str] = []
    for p in ports:
        if p.direction == "input" and p.width == 1:
            low = p.name.lower()
            if low in _CLOCK_NAME_CANDIDATES or "clk" in low or "clock" in low:
                clocks.append(p.name)
    return clocks


def flatten_scalar_ports(ports: List[PortInfo]) -> List[Tuple[str, str]]:
    """Return [(scalar_port_name, direction), ...] for every bit of every port."""
    out: List[Tuple[str, str]] = []
    for port in ports:
        for scalar in port.expanded_names:
            out.append((scalar, port.direction))
    return out


def auto_assign_board_pins(
    ports: List[PortInfo],
    board: FPGABoard,
) -> Tuple[Dict[str, str], Dict[str, str], Dict[str, str]]:
    """Automatically map RTL ports onto verified physical board pins (clock, switches/buttons, LEDs).

    Returns (pin_assignments, pin_iostandards, pin_labels).
    For unknown/custom boards without pin pools, returns empty dicts (never invents pins).
    """
    pin_map: Dict[str, str] = {}
    std_map: Dict[str, str] = {}
    label_map: Dict[str, str] = {}

    if not board.input_pin_pool and not board.output_pin_pool and not board.clock_spec:
        return pin_map, std_map, label_map

    clock_ports = set(detect_clock_ports(ports))
    used_pins: set[str] = set()
    in_pool = list(board.input_pin_pool)
    out_pool = list(board.output_pin_pool)

    for scalar_name, direction in flatten_scalar_ports(ports):
        low = scalar_name.lower()

        if scalar_name in clock_ports and board.clock_spec and board.clock_spec.pin not in used_pins:
            pin_map[scalar_name] = board.clock_spec.pin
            std_map[scalar_name] = board.clock_spec.iostandard
            label_map[scalar_name] = board.clock_spec.label
            used_pins.add(board.clock_spec.pin)
            continue

        if direction == "input":
            # Prefer dedicated reset button for reset signals when available
            if low in _RESET_NAME_CANDIDATES and board.reset_spec and board.reset_spec.pin not in used_pins:
                pin_map[scalar_name] = board.reset_spec.pin
                std_map[scalar_name] = board.reset_spec.iostandard
                label_map[scalar_name] = board.reset_spec.label
                used_pins.add(board.reset_spec.pin)
                continue

            for spec in in_pool:
                if spec.pin not in used_pins:
                    pin_map[scalar_name] = spec.pin
                    std_map[scalar_name] = spec.iostandard
                    label_map[scalar_name] = spec.label
                    used_pins.add(spec.pin)
                    break

        elif direction in {"output", "inout"}:
            for spec in out_pool:
                if spec.pin not in used_pins:
                    pin_map[scalar_name] = spec.pin
                    std_map[scalar_name] = spec.iostandard
                    label_map[scalar_name] = spec.label
                    used_pins.add(spec.pin)
                    break

    return pin_map, std_map, label_map


def generate_starter_xdc(
    ports: List[PortInfo],
    board: FPGABoard,
    pin_assignments: Optional[Dict[str, str]] = None,
    iostandard: Optional[str] = None,
    clock_mhz: Optional[float] = None,
    pin_iostandards: Optional[Dict[str, str]] = None,
    pin_labels: Optional[Dict[str, str]] = None,
) -> str:
    """Generate a Vivado XDC constraint file without ever inventing unknown pins."""
    pins = pin_assignments or {}
    per_pin_std = pin_iostandards or {}
    labels = pin_labels or {}
    default_std = (iostandard or board.default_iostandard or "LVCMOS33").strip()
    freq_mhz = clock_mhz if clock_mhz and clock_mhz > 0 else (board.default_clock_mhz or 100.0)
    period_ns = round(1000.0 / freq_mhz, 3)
    half_period_ns = round(period_ns / 2.0, 3)

    lines: List[str] = [
        f"## XDC Constraints for Board: {board.name}",
        f"## Target FPGA Part: {board.part or 'UNSPECIFIED'}",
        "## Generated by AI RTL Debugger (FPGA Implementation Wizard)",
        "## IMPORTANT: Replace any unassigned pin placeholders below with your board's exact physical pins.",
        "",
    ]

    clock_ports = detect_clock_ports(ports)
    scalar_ports = flatten_scalar_ports(ports)

    if not scalar_ports:
        lines.append("## No RTL ports detected. Add your set_property PACKAGE_PIN constraints below.")
        return "\n".join(lines) + "\n"

    for scalar_name, direction in scalar_ports:
        pin = (pins.get(scalar_name) or "").strip().upper()
        std = (per_pin_std.get(scalar_name) or default_std).strip().upper()
        hw_label = f" ({labels[scalar_name]})" if scalar_name in labels and labels[scalar_name] else ""
        if pin:
            lines.append(
                f"set_property -dict {{ PACKAGE_PIN {pin} IOSTANDARD {std} }} [get_ports {{ {scalar_name} }}]; # {direction}{hw_label}"
            )
            if scalar_name in clock_ports:
                lines.append(
                    f"create_clock -add -name sys_clk_{scalar_name} -period {period_ns} "
                    f"-waveform {{0 {half_period_ns}}} [get_ports {{ {scalar_name} }}];"
                )
        else:
            lines.append(
                f"# TODO_UNASSIGNED_PIN ({direction}): "
                f"set_property -dict {{ PACKAGE_PIN <PIN> IOSTANDARD {std} }} [get_ports {{ {scalar_name} }}];"
            )
            if scalar_name in clock_ports:
                lines.append(
                    f"# TODO_CLOCK_CONSTRAINT: create_clock -add -name sys_clk_{scalar_name} "
                    f"-period {period_ns} -waveform {{0 {half_period_ns}}} [get_ports {{ {scalar_name} }}];"
                )

    lines.append("")
    return "\n".join(lines)


def validate_xdc(xdc_text: str, ports: List[PortInfo]) -> XDCValidationResult:
    """Validate XDC syntax safety, port coverage, pin completeness, and clock constraints."""
    text = xdc_text or ""
    messages: List[str] = []

    for pattern, reason in _DANGEROUS_XDC_PATTERNS:
        if pattern.search(text):
            return XDCValidationResult(
                is_valid=False,
                has_incomplete_pins=True,
                safety_blocked=True,
                messages=[f"Security check blocked XDC: {reason}"],
            )

    scalar_ports = [name for name, _ in flatten_scalar_ports(ports)]
    scalar_set = set(scalar_ports)
    assigned_ports: Dict[str, str] = {}
    referenced_ports: set[str] = set()
    clock_constrained_ports: set[str] = set()

    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        active = stripped.split("#", 1)[0].strip()
        if not active:
            continue

        for gm in _GET_PORTS_RE.finditer(active):
            port_token = (gm.group(1) or gm.group(2) or "").strip()
            if port_token:
                referenced_ports.add(port_token)

        pm = _SET_PROP_PIN_RE.search(active)
        if pm:
            pin_val = pm.group(1).strip()
            port_name = (pm.group(2) or pm.group(3) or "").strip()
            if pin_val and port_name and not pin_val.startswith("<"):
                assigned_ports[port_name] = pin_val

        cm = _CREATE_CLOCK_RE.search(active)
        if cm:
            clk_port = (cm.group(1) or cm.group(2) or "").strip()
            if clk_port:
                clock_constrained_ports.add(clk_port)

    missing_pin_ports = [p for p in scalar_ports if p not in assigned_ports]
    extra_xdc_ports = sorted(p for p in referenced_ports if p not in scalar_set and p != "*")

    clock_ports = detect_clock_ports(ports)
    has_clock_constraint = bool(clock_constrained_ports) or (len(clock_ports) == 0)

    has_incomplete = len(missing_pin_ports) > 0 or ("# TODO_UNASSIGNED_PIN" in text)

    if not scalar_ports:
        messages.append("Warning: No RTL top-module ports were found to validate against XDC.")
    if missing_pin_ports:
        messages.append(
            f"Incomplete pin assignments: {len(missing_pin_ports)} port(s) have no PACKAGE_PIN assigned "
            f"({', '.join(missing_pin_ports[:8])}{'...' if len(missing_pin_ports) > 8 else ''})."
        )
    if extra_xdc_ports:
        messages.append(
            f"Port mismatch: XDC references port(s) not present in RTL top module: {', '.join(extra_xdc_ports)}."
        )
    if clock_ports and not clock_constrained_ports:
        messages.append(
            f"Clock port(s) `{', '.join(clock_ports)}` detected without a `create_clock` timing constraint."
        )

    is_valid = (
        len(scalar_ports) > 0
        and len(missing_pin_ports) == 0
        and len(extra_xdc_ports) == 0
        and has_clock_constraint
    )

    if is_valid:
        messages.append("XDC validation passed: all RTL ports have valid pin assignments and constraints.")

    return XDCValidationResult(
        is_valid=is_valid,
        has_incomplete_pins=has_incomplete,
        assigned_ports=assigned_ports,
        missing_pin_ports=missing_pin_ports,
        extra_xdc_ports=extra_xdc_ports,
        has_clock_constraint=has_clock_constraint,
        messages=messages,
    )
