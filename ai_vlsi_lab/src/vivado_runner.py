"""Safe Xilinx Vivado Tcl automation runner, detector, and Hardware Manager interface."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .fpga_models import (
    HardwareProbeResult,
    ImplementationStage,
    StageStatus,
    VivadoRunResult,
    VivadoStatus,
)
from .vivado_reports import (
    parse_power_report,
    parse_timing_report,
    parse_utilization_report,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_FPGA_OUTPUT_DIR = PROJECT_ROOT / "fpga_output"

DEFAULT_VIVADO_TIMEOUT_SEC = 300
DEFAULT_HW_TIMEOUT_SEC = 45

_VALID_MODULE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]*$")
_VALID_PART_RE = re.compile(r"^[A-Za-z0-9_-]{5,40}$")
_STAGE_MARKER_RE = re.compile(r"^@@STAGE:([A-Z_]+):(PASS|FAIL)@@\s*(.*)$")

STAGE_DEFINITIONS: List[Tuple[str, str]] = [
    ("PROJECT_CREATION", "1. Project creation"),
    ("RTL_ELABORATION", "2. RTL elaboration"),
    ("SYNTHESIS", "3. Synthesis"),
    ("OPTIMIZATION", "4. Optimization"),
    ("PLACEMENT", "5. Placement"),
    ("ROUTING", "6. Routing"),
    ("TIMING_ANALYSIS", "7. Timing analysis"),
    ("BITSTREAM", "8. Bitstream generation"),
]


def _find_vivado_executable() -> Optional[str]:
    """Locate vivado.bat / vivado via XILINX_VIVADO, PATH, and standard Windows install roots."""
    env_home = os.environ.get("XILINX_VIVADO")
    if env_home:
        candidate = Path(env_home) / "bin" / ("vivado.bat" if os.name == "nt" else "vivado")
        if candidate.is_file():
            return str(candidate)

    for cmd_name in (["vivado.bat", "vivado"] if os.name == "nt" else ["vivado"]):
        found = shutil.which(cmd_name)
        if found and os.path.isfile(found):
            return found

    search_roots = [
        Path(r"C:\Xilinx\Vivado"),
        Path(r"D:\Xilinx\Vivado"),
        Path(r"C:\AMD\Vivado"),
        Path(r"D:\AMD\Vivado"),
    ]
    candidates: List[Path] = []
    for root in search_roots:
        if root.is_dir():
            for child in sorted(root.iterdir(), reverse=True):
                exe = child / "bin" / ("vivado.bat" if os.name == "nt" else "vivado")
                if exe.is_file():
                    candidates.append(exe)
    if candidates:
        return str(candidates[0])
    return None


def detect_vivado_toolchain(
    query_version: bool = True,
    custom_vivado_path: Optional[str] = None,
) -> VivadoStatus:
    """Detect whether Xilinx Vivado is installed and return path/version metadata."""
    vivado_path: Optional[str] = None
    if custom_vivado_path and Path(custom_vivado_path).is_file():
        vivado_path = str(Path(custom_vivado_path))
    else:
        vivado_path = _find_vivado_executable()

    if not vivado_path:
        return VivadoStatus(
            available=False,
            error_message=(
                "Vivado is not installed or its location could not be detected."
            ),
        )

    install_dir = str(Path(vivado_path).parent.parent)
    version_str: Optional[str] = Path(install_dir).name

    if query_version:
        try:
            proc = subprocess.run(
                [vivado_path, "-version"],
                capture_output=True,
                text=True,
                timeout=20,
                shell=False,
            )
            lines = [ln.strip() for ln in (proc.stdout or proc.stderr or "").splitlines() if ln.strip()]
            if lines:
                version_str = lines[0]
        except (OSError, subprocess.SubprocessError):
            pass

    return VivadoStatus(
        available=True,
        vivado_path=vivado_path,
        version=version_str,
        install_dir=install_dir,
        hardware_manager_ready=True,
    )


def ensure_fpga_output_dirs(base_dir: Path = DEFAULT_FPGA_OUTPUT_DIR) -> Dict[str, Path]:
    """Create the canonical `fpga_output/` directory tree including separated src/sim/constraints/project dirs."""
    subdirs = {
        "root": base_dir,
        "vivado_project": base_dir / "vivado_project",
        "src": base_dir / "src",
        "sim": base_dir / "sim",
        "constraints": base_dir / "constraints",
        "project": base_dir / "project",
        "scripts": base_dir / "scripts",
        "logs": base_dir / "logs",
        "reports": base_dir / "reports",
        "bitstream": base_dir / "bitstream",
    }
    for path in subdirs.values():
        path.mkdir(parents=True, exist_ok=True)
    return subdirs


def make_initial_stages() -> List[ImplementationStage]:
    return [ImplementationStage(key=k, label=lbl, status=StageStatus.PENDING) for k, lbl in STAGE_DEFINITIONS]


def _safe_prepare_project_dir(vivado_projects_root: Path, safe_proj: str) -> Path:
    """Return an unlocked project directory inside `vivado_projects_root`, avoiding OneDrive/GUI `[Project 1-161]` locks."""
    target = vivado_projects_root / safe_proj
    if target.exists():
        try:
            shutil.rmtree(target)
        except OSError:
            # Previous directory or `.cache` is locked (e.g. open in Vivado GUI); use an unlocked timestamped dir
            ts = time.strftime("%H%M%S")
            target = vivado_projects_root / f"{safe_proj}_run_{ts}" / safe_proj
    return target


def generate_vivado_flow_tcl(
    project_name: str,
    part_name: str,
    top_module: str,
    rtl_files: List[Path],
    xdc_file: Path,
    dirs: Dict[str, Path],
    run_mode: str = "full_bitstream",
    project_dir: Optional[Path] = None,
    sim_files: Optional[List[Path]] = None,
    sim_top_module: Optional[str] = None,
) -> str:
    """Generate a self-contained, stage-instrumented Vivado Tcl build script.

    run_mode choices:
      - 'project_only': Step 4+5a (Create project + RTL elaboration)
      - 'synth_only':   Create project + elaboration + synthesis + synth utilization
      - 'impl_only':    Up through opt/place/phys_opt/route + timing/utilization/power reports
      - 'full_bitstream': Full flow including `write_bitstream`
    """
    if not _VALID_MODULE_RE.match(top_module):
        raise ValueError(f"Invalid top module identifier: `{top_module}`")
    if not _VALID_PART_RE.match(part_name):
        raise ValueError(f"Invalid FPGA part identifier: `{part_name}`")
    if sim_top_module and not _VALID_MODULE_RE.match(sim_top_module):
        raise ValueError(f"Invalid simulation top module identifier: `{sim_top_module}`")

    safe_proj = re.sub(r"[^A-Za-z0-9_-]", "_", project_name) or "vlsi_fpga_project"
    proj_dir = (project_dir or (dirs["project"] / safe_proj)).as_posix()
    reports_dir = dirs["reports"].as_posix()
    bit_path = (dirs["bitstream"] / f"{top_module}.bit").as_posix()
    rtl_tcl_list = " ".join(f"{{{p.as_posix()}}}" for p in rtl_files)
    sim_tcl_list = " ".join(f"{{{p.as_posix()}}}" for p in (sim_files or []))
    xdc_tcl = xdc_file.as_posix()

    sim_tcl_cmds: List[str] = []
    if sim_files:
        sim_tcl_cmds = [
            f"    add_files -fileset sim_1 -norecurse [list {sim_tcl_list}]",
            *(
                [f"    set_property top {{{sim_top_module}}} [get_filesets sim_1]"]
                if sim_top_module
                else []
            ),
            "    set_property top_lib xil_defaultlib [get_filesets sim_1]",
            "    update_compile_order -fileset sim_1",
        ]

    lines = [
        f"# Auto-generated by AI RTL Debugger — Run mode: {run_mode}",
        f"set proj_name {{{safe_proj}}}",
        f"set proj_dir {{{proj_dir}}}",
        f"set part_name {{{part_name}}}",
        f"set top_module {{{top_module}}}",
        f"set reports_dir {{{reports_dir}}}",
        f"set bit_file {{{bit_path}}}",
        "",
        "proc report_fail {stage msg} {",
        '    puts "@@STAGE:${stage}:FAIL@@ $msg"',
        "    exit 1",
        "}",
        "",
        "# 1. Project Creation & Clean Source Classification (sources_1 vs sim_1 vs constrs_1)",
        "if {[catch {",
        "    create_project -force $proj_name $proj_dir -part $part_name",
        f"    add_files -fileset sources_1 -norecurse [list {rtl_tcl_list}]",
        "    set_property top $top_module [get_filesets sources_1]",
        "    update_compile_order -fileset sources_1",
        *sim_tcl_cmds,
        f"    add_files -fileset constrs_1 -norecurse {{{xdc_tcl}}}",
        '    puts "@@STAGE:PROJECT_CREATION:PASS@@ Project created at $proj_dir"',
        "} err]} {",
        '    report_fail "PROJECT_CREATION" $err',
        "}",
        "",
        "# 2. RTL Elaboration",
        "if {[catch {",
        "    synth_design -rtl -name rtl_1",
        "    close_design",
        '    puts "@@STAGE:RTL_ELABORATION:PASS@@ RTL elaborated cleanly"',
        "} err]} {",
        '    report_fail "RTL_ELABORATION" $err',
        "}",
    ]

    if run_mode == "project_only":
        lines.append("exit 0")
        return "\n".join(lines) + "\n"

    lines += [
        "",
        "# 3. Synthesis",
        "if {[catch {",
        "    synth_design -top $top_module -part $part_name",
        '    write_checkpoint -force "$proj_dir/synth.dcp"',
        '    report_utilization -file "$reports_dir/utilization_synth.rpt"',
        '    puts "@@STAGE:SYNTHESIS:PASS@@ Synthesis completed"',
        "} err]} {",
        '    report_fail "SYNTHESIS" $err',
        "}",
    ]

    if run_mode == "synth_only":
        lines.append("exit 0")
        return "\n".join(lines) + "\n"

    lines += [
        "",
        "# 4. Optimization",
        "if {[catch {",
        "    opt_design",
        '    puts "@@STAGE:OPTIMIZATION:PASS@@ Design optimization completed"',
        "} err]} {",
        '    report_fail "OPTIMIZATION" $err',
        "}",
        "",
        "# 5. Placement",
        "if {[catch {",
        "    place_design",
        "    if {[catch {phys_opt_design} phys_err]} {",
        '        puts "INFO: phys_opt_design skipped or not needed: $phys_err"',
        "    }",
        '    puts "@@STAGE:PLACEMENT:PASS@@ Placement completed"',
        "} err]} {",
        '    report_fail "PLACEMENT" $err',
        "}",
        "",
        "# 6. Routing",
        "if {[catch {",
        "    route_design",
        '    puts "@@STAGE:ROUTING:PASS@@ Routing completed"',
        "} err]} {",
        '    report_fail "ROUTING" $err',
        "}",
        "",
        "# 7. Timing, Utilization & Power Reports",
        "if {[catch {",
        '    write_checkpoint -force "$proj_dir/impl.dcp"',
        '    report_utilization -file "$reports_dir/utilization_impl.rpt"',
        '    report_timing_summary -delay_type min_max -report_unconstrained -check_timing_verbose -max_paths 10 -input_pins -file "$reports_dir/timing_summary.rpt"',
        "    if {[catch {report_power -file \"$reports_dir/power_report.rpt\"} pwr_err]} {",
        '        puts "INFO: report_power not supported or skipped: $pwr_err"',
        "    }",
        '    puts "@@STAGE:TIMING_ANALYSIS:PASS@@ Reports generated"',
        "} err]} {",
        '    report_fail "TIMING_ANALYSIS" $err',
        "}",
    ]

    if run_mode == "impl_only":
        lines.append("exit 0")
        return "\n".join(lines) + "\n"

    lines += [
        "",
        "# 8. Bitstream Generation",
        "if {[catch {",
        "    write_bitstream -force $bit_file",
        '    puts "@@STAGE:BITSTREAM:PASS@@ Bitstream written to $bit_file"',
        "} err]} {",
        '    report_fail "BITSTREAM" $err',
        "}",
        "exit 0",
    ]
    return "\n".join(lines) + "\n"


def _parse_stage_markers(output_text: str, run_mode: str) -> Tuple[List[ImplementationStage], str]:
    stages = make_initial_stages()
    stage_map = {s.key: s for s in stages}
    last_reached = "NOT_STARTED"

    for line in (output_text or "").splitlines():
        m = _STAGE_MARKER_RE.match(line.strip())
        if m:
            key, status_str, msg = m.groups()
            if key in stage_map:
                stage_map[key].status = StageStatus.PASS if status_str == "PASS" else StageStatus.FAIL
                stage_map[key].message = msg.strip()
                last_reached = key

    # Mark unreached stages beyond requested run_mode as SKIPPED when run finished cleanly
    mode_cutoff = {
        "project_only": {"PROJECT_CREATION", "RTL_ELABORATION"},
        "synth_only": {"PROJECT_CREATION", "RTL_ELABORATION", "SYNTHESIS"},
        "impl_only": {
            "PROJECT_CREATION",
            "RTL_ELABORATION",
            "SYNTHESIS",
            "OPTIMIZATION",
            "PLACEMENT",
            "ROUTING",
            "TIMING_ANALYSIS",
        },
        "full_bitstream": {k for k, _ in STAGE_DEFINITIONS},
    }.get(run_mode, set())

    for st in stages:
        if st.key not in mode_cutoff and st.status == StageStatus.PENDING:
            st.status = StageStatus.SKIPPED

    return stages, last_reached


def prepare_vivado_workspace(
    rtl_sources: List[Tuple[str, str]],
    xdc_text: str,
    project_name: str,
    part_name: str,
    top_module: str,
    run_mode: str = "full_bitstream",
    base_dir: Path = DEFAULT_FPGA_OUTPUT_DIR,
    sim_sources: Optional[List[Tuple[str, str]]] = None,
    sim_top_module: Optional[str] = None,
) -> Tuple[Dict[str, Path], List[Path], Path, Path]:
    """Write RTL (`src/`), TB (`sim/`), XDC (`constraints/`), project (`project/`), and Tcl (`scripts/`)."""
    dirs = ensure_fpga_output_dirs(base_dir)
    safe_proj = re.sub(r"[^A-Za-z0-9_-]", "_", project_name) or "vlsi_fpga_project"
    bundle_root = dirs["vivado_project"] / f"{safe_proj}_bundle"
    src_dir = bundle_root / "src"
    sim_dir = bundle_root / "sim"
    cstr_dir = bundle_root / "constraints"
    proj_parent = bundle_root / "project"
    for p in (src_dir, sim_dir, cstr_dir, proj_parent):
        p.mkdir(parents=True, exist_ok=True)

    # Clear stale RTL/TB files in this project bundle so removed/renamed files never pollute Vivado compile order
    for stale in list(src_dir.glob("*.v")) + list(src_dir.glob("*.sv")):
        stale.unlink(missing_ok=True)
    for stale in list(sim_dir.glob("*.v")) + list(sim_dir.glob("*.sv")):
        stale.unlink(missing_ok=True)

    resolved_proj_dir = _safe_prepare_project_dir(proj_parent, safe_proj)

    rtl_paths: List[Path] = []
    for raw_name, content in rtl_sources:
        safe_name = re.sub(r"[^A-Za-z0-9_.-]", "_", Path(raw_name).name)
        if not (safe_name.endswith(".v") or safe_name.endswith(".sv")):
            safe_name += ".v"
        target = src_dir / safe_name
        target.write_text(content, encoding="utf-8")
        rtl_paths.append(target)

    sim_paths: List[Path] = []
    for raw_name, content in (sim_sources or []):
        if not (content or "").strip():
            continue
        safe_name = re.sub(r"[^A-Za-z0-9_.-]", "_", Path(raw_name).name)
        if not (safe_name.endswith(".v") or safe_name.endswith(".sv")):
            safe_name += ".v"
        target = sim_dir / safe_name
        target.write_text(content, encoding="utf-8")
        sim_paths.append(target)

    xdc_filename = f"{re.sub(r'[^A-Za-z0-9_-]', '_', top_module or 'design')}.xdc"
    xdc_path = cstr_dir / xdc_filename
    xdc_path.write_text(xdc_text or "", encoding="utf-8")
    # Also copy into top-level constraints/ for quick access
    (dirs["constraints"] / xdc_filename).write_text(xdc_text or "", encoding="utf-8")

    tcl_text = generate_vivado_flow_tcl(
        project_name=project_name,
        part_name=part_name,
        top_module=top_module,
        rtl_files=rtl_paths,
        xdc_file=xdc_path,
        dirs=dirs,
        run_mode=run_mode,
        project_dir=resolved_proj_dir,
        sim_files=sim_paths,
        sim_top_module=sim_top_module,
    )
    tcl_path = dirs["scripts"] / "run_vivado_flow.tcl"
    tcl_path.write_text(tcl_text, encoding="utf-8")
    dirs["_active_proj_dir"] = resolved_proj_dir
    dirs["_active_src_dir"] = src_dir
    dirs["_active_sim_dir"] = sim_dir
    dirs["_active_cstr_dir"] = cstr_dir
    dirs["_active_sim_paths"] = sim_paths  # type: ignore[assignment]

    return dirs, rtl_paths, xdc_path, tcl_path


def run_vivado_flow(
    rtl_sources: List[Tuple[str, str]],
    xdc_text: str,
    project_name: str,
    part_name: str,
    top_module: str,
    run_mode: str = "full_bitstream",
    timeout_sec: int = DEFAULT_VIVADO_TIMEOUT_SEC,
    base_dir: Path = DEFAULT_FPGA_OUTPUT_DIR,
    vivado_status: Optional[VivadoStatus] = None,
    sim_sources: Optional[List[Tuple[str, str]]] = None,
    sim_top_module: Optional[str] = None,
) -> VivadoRunResult:
    """Execute Vivado batch Tcl flow safely and parse reports + bitstream artifacts."""
    status = vivado_status or detect_vivado_toolchain(query_version=False)
    dirs, _, _, tcl_path = prepare_vivado_workspace(
        rtl_sources=rtl_sources,
        xdc_text=xdc_text,
        project_name=project_name,
        part_name=part_name,
        top_module=top_module,
        run_mode=run_mode,
        base_dir=base_dir,
        sim_sources=sim_sources,
        sim_top_module=sim_top_module,
    )

    safe_proj = re.sub(r"[^A-Za-z0-9_-]", "_", project_name) or "vlsi_fpga_project"
    xpr_path = dirs["_active_proj_dir"] / f"{safe_proj}.xpr"
    log_path = dirs["logs"] / "vivado_run.log"
    jou_path = dirs["logs"] / "vivado_run.jou"
    expected_bit = dirs["bitstream"] / f"{top_module}.bit"

    if not status.available or not status.vivado_path:
        return VivadoRunResult(
            success=False,
            stage_reached="UNAVAILABLE",
            stages=make_initial_stages(),
            return_code=-1,
            stderr=status.error_message or "Xilinx Vivado is not installed on this machine.",
            script_path=str(tcl_path),
            errors=[status.error_message or "Xilinx Vivado not found."],
        )

    # Clear stale bitstream / reports before running so we never report old artifacts
    if run_mode == "full_bitstream" and expected_bit.exists():
        expected_bit.unlink(missing_ok=True)
    for rpt_name in ("utilization_synth.rpt", "utilization_impl.rpt", "timing_summary.rpt", "power_report.rpt"):
        (dirs["reports"] / rpt_name).unlink(missing_ok=True)

    cmd = [
        status.vivado_path,
        "-mode",
        "batch",
        "-journal",
        str(jou_path),
        "-log",
        str(log_path),
        "-source",
        str(tcl_path),
    ]

    start = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(dirs["root"]),
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            shell=False,
        )
        elapsed = round(time.perf_counter() - start, 2)
        combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
        stages, last_reached = _parse_stage_markers(combined, run_mode)

        errors = [
            ln.strip()
            for ln in combined.splitlines()
            if ln.strip().startswith(("ERROR:", "CRITICAL WARNING:"))
            or (_STAGE_MARKER_RE.match(ln.strip()) and ":FAIL@@" in ln)
        ]
        warnings = [ln.strip() for ln in combined.splitlines() if ln.strip().startswith("WARNING:")]

        util_synth = None
        util_impl = None
        timing = None
        power = None

        synth_rpt = dirs["reports"] / "utilization_synth.rpt"
        if synth_rpt.is_file():
            util_synth = parse_utilization_report(synth_rpt.read_text(encoding="utf-8", errors="replace"))

        impl_rpt = dirs["reports"] / "utilization_impl.rpt"
        if impl_rpt.is_file():
            util_impl = parse_utilization_report(impl_rpt.read_text(encoding="utf-8", errors="replace"))

        timing_rpt = dirs["reports"] / "timing_summary.rpt"
        if timing_rpt.is_file():
            timing = parse_timing_report(timing_rpt.read_text(encoding="utf-8", errors="replace"))

        power_rpt = dirs["reports"] / "power_report.rpt"
        if power_rpt.is_file():
            power = parse_power_report(power_rpt.read_text(encoding="utf-8", errors="replace"))

        bit_exists = expected_bit.is_file() and expected_bit.stat().st_size > 0
        flow_ok = proc.returncode == 0 and (run_mode != "full_bitstream" or bit_exists)

        return VivadoRunResult(
            success=flow_ok,
            stage_reached=last_reached,
            stages=stages,
            return_code=proc.returncode,
            stdout=proc.stdout or "",
            stderr=proc.stderr or "",
            log_path=str(log_path) if log_path.is_file() else None,
            project_file_path=str(xpr_path) if xpr_path.is_file() else None,
            script_path=str(tcl_path),
            utilization_synth=util_synth,
            utilization_impl=util_impl,
            timing=timing,
            power=power,
            bitstream_path=str(expected_bit) if bit_exists else None,
            bitstream_exists=bit_exists,
            warnings=warnings,
            errors=errors,
            duration_sec=elapsed,
        )
    except subprocess.TimeoutExpired:
        elapsed = round(time.perf_counter() - start, 2)
        return VivadoRunResult(
            success=False,
            stage_reached="TIMEOUT",
            stages=make_initial_stages(),
            return_code=-1,
            stderr=f"Vivado execution timed out after {timeout_sec} seconds.",
            log_path=str(log_path) if log_path.is_file() else None,
            script_path=str(tcl_path),
            errors=[f"Vivado execution timed out after {timeout_sec} seconds."],
            duration_sec=elapsed,
            timed_out=True,
        )
    except OSError as exc:
        return VivadoRunResult(
            success=False,
            stage_reached="ERROR",
            stages=make_initial_stages(),
            return_code=-1,
            stderr=f"Failed to launch Vivado: {exc}",
            script_path=str(tcl_path),
            errors=[str(exc)],
        )


def detect_hardware_targets(
    vivado_status: Optional[VivadoStatus] = None,
    base_dir: Path = DEFAULT_FPGA_OUTPUT_DIR,
) -> HardwareProbeResult:
    """Safely open Vivado Hardware Manager to detect connected FPGA boards (never programs)."""
    status = vivado_status or detect_vivado_toolchain(query_version=False)
    if not status.available or not status.vivado_path:
        return HardwareProbeResult(success=False, message="Vivado is not available on this system.")

    dirs = ensure_fpga_output_dirs(base_dir)
    tcl_path = dirs["scripts"] / "detect_hw.tcl"
    tcl_path.write_text(
        "\n".join(
            [
                "if {[catch {open_hw_manager}]} { open_hw }",
                "connect_hw_server",
                "set targets [get_hw_targets]",
                'puts "@@HW_TARGETS@@ $targets"',
                "if {[llength $targets] > 0} {",
                "    open_hw_target [lindex $targets 0]",
                "    set devs [get_hw_devices]",
                '    puts "@@HW_DEVICES@@ $devs"',
                "    close_hw_target",
                "}",
                "disconnect_hw_server",
                "if {[catch {close_hw_manager}]} { catch {close_hw} }",
                "exit 0",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    try:
        proc = subprocess.run(
            [
                status.vivado_path,
                "-mode",
                "batch",
                "-nojournal",
                "-log",
                str(dirs["logs"] / "hw_detect.log"),
                "-source",
                str(tcl_path),
            ],
            cwd=str(dirs["root"]),
            capture_output=True,
            text=True,
            timeout=DEFAULT_HW_TIMEOUT_SEC,
            shell=False,
        )
        out = proc.stdout or ""
        targets: List[str] = []
        devices: List[str] = []
        for line in out.splitlines():
            if "@@HW_TARGETS@@" in line:
                raw = line.split("@@HW_TARGETS@@", 1)[1].strip()
                targets = [t for t in raw.split() if t]
            if "@@HW_DEVICES@@" in line:
                raw = line.split("@@HW_DEVICES@@", 1)[1].strip()
                devices = [d for d in raw.split() if d]
        msg = (
            f"Detected {len(targets)} hardware target(s) and {len(devices)} device(s)."
            if targets
            else "No physical FPGA board detected over USB-JTAG. Ensure the board is powered on and connected."
        )
        return HardwareProbeResult(
            success=(proc.returncode == 0),
            targets=targets,
            devices=devices,
            stdout=out,
            stderr=proc.stderr or "",
            message=msg,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return HardwareProbeResult(success=False, message=f"Hardware Manager probe failed: {exc}")


def program_fpga_device(
    bitstream_path: Path,
    confirmed: bool,
    vivado_status: Optional[VivadoStatus] = None,
    base_dir: Path = DEFAULT_FPGA_OUTPUT_DIR,
) -> HardwareProbeResult:
    """Program the physical FPGA with the verified `.bit` file ONLY when explicitly confirmed."""
    if not confirmed:
        return HardwareProbeResult(
            success=False,
            programmed=False,
            message="Programming cancelled: explicit user confirmation is required before writing to FPGA hardware.",
        )
    if not bitstream_path.is_file():
        return HardwareProbeResult(
            success=False,
            programmed=False,
            message=f"Bitstream file not found: `{bitstream_path}`.",
        )

    status = vivado_status or detect_vivado_toolchain(query_version=False)
    if not status.available or not status.vivado_path:
        return HardwareProbeResult(success=False, programmed=False, message="Vivado is not available.")

    dirs = ensure_fpga_output_dirs(base_dir)
    tcl_path = dirs["scripts"] / "program_fpga.tcl"
    bit_posix = bitstream_path.resolve().as_posix()
    tcl_path.write_text(
        "\n".join(
            [
                "if {[catch {open_hw_manager}]} { open_hw }",
                "connect_hw_server",
                "set targets [get_hw_targets]",
                'if {[llength $targets] == 0} { puts "ERROR: No hardware target connected."; exit 1 }',
                "open_hw_target [lindex $targets 0]",
                "set dev [lindex [get_hw_devices] 0]",
                'if {$dev eq ""} { puts "ERROR: No FPGA device found on target."; exit 1 }',
                "current_hw_device $dev",
                f"set_property PROGRAM.FILE {{{bit_posix}}} $dev",
                "program_hw_devices $dev",
                'puts "@@PROGRAM_SUCCESS@@ $dev"',
                "close_hw_target",
                "disconnect_hw_server",
                "if {[catch {close_hw_manager}]} { catch {close_hw} }",
                "exit 0",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    try:
        proc = subprocess.run(
            [
                status.vivado_path,
                "-mode",
                "batch",
                "-nojournal",
                "-log",
                str(dirs["logs"] / "hw_program.log"),
                "-source",
                str(tcl_path),
            ],
            cwd=str(dirs["root"]),
            capture_output=True,
            text=True,
            timeout=DEFAULT_HW_TIMEOUT_SEC,
            shell=False,
        )
        out = proc.stdout or ""
        ok = proc.returncode == 0 and "@@PROGRAM_SUCCESS@@" in out
        return HardwareProbeResult(
            success=ok,
            programmed=ok,
            stdout=out,
            stderr=proc.stderr or "",
            message="FPGA programmed successfully!" if ok else "FPGA programming failed. Check connection and log.",
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return HardwareProbeResult(success=False, programmed=False, message=f"FPGA programming failed: {exc}")


def generate_vivado_sim_tcl(
    project_name: str,
    part_name: str,
    top_module: str,
    sim_top_module: str,
    rtl_files: List[Path],
    sim_files: List[Path],
    xdc_file: Path,
    project_dir: Path,
) -> str:
    """Generate a Vivado behavioral simulation Tcl script with strict sources_1 vs sim_1 separation."""
    if not _VALID_MODULE_RE.match(top_module):
        raise ValueError(f"Invalid RTL top module identifier: `{top_module}`")
    if not _VALID_MODULE_RE.match(sim_top_module):
        raise ValueError(f"Invalid simulation top module identifier: `{sim_top_module}`")
    if not _VALID_PART_RE.match(part_name):
        raise ValueError(f"Invalid FPGA part identifier: `{part_name}`")

    safe_proj = re.sub(r"[^A-Za-z0-9_-]", "_", project_name) or "vlsi_fpga_project"
    rtl_tcl_list = " ".join(f"{{{p.as_posix()}}}" for p in rtl_files)
    sim_tcl_list = " ".join(f"{{{p.as_posix()}}}" for p in sim_files)

    return "\n".join(
        [
            f"# Auto-generated by AI VLSI LAB — Vivado Behavioral Simulation",
            f"set proj_name {{{safe_proj}}}",
            f"set proj_dir {{{project_dir.as_posix()}}}",
            f"set part_name {{{part_name}}}",
            f"set rtl_top {{{top_module}}}",
            f"set sim_top {{{sim_top_module}}}",
            "",
            "proc sim_fail {stage msg} {",
            '    puts "@@SIM_STAGE:${stage}:FAIL@@ $msg"',
            "    exit 1",
            "}",
            "",
            "if {[catch {",
            "    create_project -force $proj_name $proj_dir -part $part_name",
            f"    add_files -fileset sources_1 -norecurse [list {rtl_tcl_list}]",
            "    set_property top $rtl_top [get_filesets sources_1]",
            "    update_compile_order -fileset sources_1",
            f"    add_files -fileset sim_1 -norecurse [list {sim_tcl_list}]",
            "    set_property top $sim_top [get_filesets sim_1]",
            "    set_property top_lib xil_defaultlib [get_filesets sim_1]",
            "    update_compile_order -fileset sim_1",
            f"    add_files -fileset constrs_1 -norecurse {{{xdc_file.as_posix()}}}",
            '    puts "@@SIM_STAGE:PROJECT_SETUP:PASS@@"',
            "} err]} {",
            '    sim_fail "PROJECT_SETUP" $err',
            "}",
            "",
            "if {[catch {",
            "    set_property -name {xsim.simulate.runtime} -value {100us} -objects [get_filesets sim_1]",
            "    launch_simulation -mode behavioral",
            "    catch {run all}",
            "    catch {close_sim -force}",
            '    puts "@@SIM_STAGE:SIMULATION:PASS@@"',
            "} err]} {",
            '    sim_fail "SIMULATION" $err',
            "}",
            "exit 0",
        ]
    ) + "\n"


def run_vivado_simulation(
    rtl_sources: List[Tuple[str, str]],
    sim_sources: List[Tuple[str, str]],
    project_name: str,
    part_name: str,
    top_module: str,
    sim_top_module: str,
    xdc_text: str = "",
    timeout_sec: int = DEFAULT_VIVADO_TIMEOUT_SEC,
    base_dir: Path = DEFAULT_FPGA_OUTPUT_DIR,
    vivado_status: Optional[VivadoStatus] = None,
) -> Dict[str, Any]:
    """Create organized Vivado workspace (src/, sim/, constraints/, project/) and run behavioral xsim."""
    from src.models import CompileResult, SimulationResult
    from src.verifier import evaluate_verification

    status = vivado_status or detect_vivado_toolchain(query_version=False)
    dirs, rtl_paths, xdc_path, _ = prepare_vivado_workspace(
        rtl_sources=rtl_sources,
        xdc_text=xdc_text or "",
        project_name=project_name,
        part_name=part_name,
        top_module=top_module,
        run_mode="project_only",
        base_dir=base_dir,
        sim_sources=sim_sources,
        sim_top_module=sim_top_module,
    )
    sim_paths: List[Path] = dirs.get("_active_sim_paths", [])  # type: ignore[assignment]
    safe_proj = re.sub(r"[^A-Za-z0-9_-]", "_", project_name) or "vlsi_fpga_project"
    proj_dir = dirs["_active_proj_dir"]
    xpr_path = proj_dir / f"{safe_proj}.xpr"
    tcl_text = generate_vivado_sim_tcl(
        project_name=project_name,
        part_name=part_name,
        top_module=top_module,
        sim_top_module=sim_top_module,
        rtl_files=rtl_paths,
        sim_files=sim_paths,
        xdc_file=xdc_path,
        project_dir=proj_dir,
    )
    tcl_path = dirs["scripts"] / "run_vivado_sim.tcl"
    tcl_path.write_text(tcl_text, encoding="utf-8")

    structure = {
        "bundle_root": str(proj_dir.parent.parent),
        "src_dir": str(dirs["_active_src_dir"]),
        "sim_dir": str(dirs["_active_sim_dir"]),
        "constraints_dir": str(dirs["_active_cstr_dir"]),
        "project_dir": str(proj_dir),
        "xpr_file": str(xpr_path),
        "rtl_files": [p.name for p in rtl_paths],
        "sim_files": [p.name for p in sim_paths],
        "xdc_file": xdc_path.name,
    }

    if not status.available or not status.vivado_path:
        return {
            "status": "ERROR",
            "success": False,
            "sim_top_module": sim_top_module,
            "passed_count": 0,
            "failed_count": 0,
            "total_cases": 0,
            "console_log": status.error_message or "Xilinx Vivado is not installed on this machine.",
            "errors": [status.error_message or "Xilinx Vivado not found."],
            "warnings": [],
            "xpr_path": None,
            "script_path": str(tcl_path),
            "project_structure": structure,
            "duration_sec": 0.0,
        }

    log_path = dirs["logs"] / "vivado_sim.log"
    jou_path = dirs["logs"] / "vivado_sim.jou"
    start = time.perf_counter()
    try:
        proc = subprocess.run(
            [
                status.vivado_path,
                "-mode",
                "batch",
                "-journal",
                str(jou_path),
                "-log",
                str(log_path),
                "-source",
                str(tcl_path),
            ],
            cwd=str(dirs["root"]),
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            shell=False,
        )
        elapsed = round(time.perf_counter() - start, 2)
    except subprocess.TimeoutExpired:
        return {
            "status": "ERROR",
            "success": False,
            "sim_top_module": sim_top_module,
            "passed_count": 0,
            "failed_count": 0,
            "total_cases": 0,
            "console_log": f"Vivado behavioral simulation timed out after {timeout_sec}s.",
            "errors": [f"Vivado behavioral simulation timed out after {timeout_sec}s."],
            "warnings": [],
            "xpr_path": str(xpr_path) if xpr_path.is_file() else None,
            "script_path": str(tcl_path),
            "project_structure": structure,
            "duration_sec": round(time.perf_counter() - start, 2),
        }
    except OSError as exc:
        return {
            "status": "ERROR",
            "success": False,
            "sim_top_module": sim_top_module,
            "passed_count": 0,
            "failed_count": 0,
            "total_cases": 0,
            "console_log": f"Failed to launch Vivado simulation: {exc}",
            "errors": [str(exc)],
            "warnings": [],
            "xpr_path": None,
            "script_path": str(tcl_path),
            "project_structure": structure,
            "duration_sec": 0.0,
        }

    # Collect xsim logs (xvlog.log, elaborate.log, simulate.log) + batch console output
    xsim_dir = proj_dir / f"{safe_proj}.sim" / "sim_1" / "behav" / "xsim"
    log_sections: List[str] = []
    if proc.stdout:
        log_sections.append("=== Vivado Batch Output ===\n" + proc.stdout.strip())
    sim_stdout_text = proc.stdout or ""
    for log_fn in ("xvlog.log", "elaborate.log", "simulate.log"):
        lf = xsim_dir / log_fn
        if lf.is_file():
            content = lf.read_text(encoding="utf-8", errors="replace").strip()
            log_sections.append(f"=== {log_fn} ===\n{content}")
            if log_fn == "simulate.log":
                sim_stdout_text = content

    full_console = "\n\n".join(log_sections) or (proc.stderr or "")
    errors = [
        ln.strip()
        for ln in full_console.splitlines()
        if ln.strip().startswith(("ERROR:", "CRITICAL WARNING:", "@@SIM_STAGE:"))
        and ("FAIL@@" in ln or ln.strip().startswith(("ERROR:", "CRITICAL WARNING:")))
    ]
    warnings = [ln.strip() for ln in full_console.splitlines() if ln.strip().startswith("WARNING:")]

    sim_stage_ok = (proc.returncode == 0) and ("@@SIM_STAGE:SIMULATION:PASS@@" in full_console) and not any(
        e.startswith("ERROR:") for e in errors
    )
    comp_obj = CompileResult(
        success=sim_stage_ok,
        return_code=0 if sim_stage_ok else 1,
        stdout="",
        stderr="\n".join(errors),
    )
    sim_obj = SimulationResult(
        success=sim_stage_ok,
        compile_result=comp_obj,
        return_code=0 if sim_stage_ok else 1,
        stdout=sim_stdout_text,
        stderr=proc.stderr or "",
    )
    ver = evaluate_verification(comp_obj, sim_obj)

    if not sim_stage_ok:
        final_status = "ERROR"
    elif ver.failed_count > 0 or ver.status.value == "FAIL":
        final_status = "FAIL"
    elif ver.passed_count > 0 and ver.status.value == "PASS":
        final_status = "PASS"
    else:
        final_status = "FAIL" if "FAIL" in sim_stdout_text else "ERROR"
        if final_status == "ERROR":
            errors.append(
                "Simulation executed cleanly, but testbench printed zero explicit PASS assertions or VERIFICATION: PASS verdict."
            )

    return {
        "status": final_status,
        "success": final_status == "PASS",
        "sim_top_module": sim_top_module,
        "passed_count": ver.passed_count,
        "failed_count": ver.failed_count,
        "total_cases": ver.total_checks,
        "details": ver.details,
        "case_results": [c.__dict__ for c in ver.case_results],
        "console_log": full_console,
        "errors": errors,
        "warnings": warnings[:25],
        "xpr_path": str(xpr_path) if xpr_path.is_file() else None,
        "script_path": str(tcl_path),
        "project_structure": structure,
        "duration_sec": elapsed,
    }
