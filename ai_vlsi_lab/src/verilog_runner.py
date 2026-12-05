"""Safe Icarus Verilog (iverilog + vvp) toolchain wrapper.

Security guarantees:
- Executes only validated `iverilog` and `vvp` binaries (no shell=True, no arbitrary commands).
- Sanitizes Verilog filenames and blocks dangerous file-access directives (`include traversal, $system, etc.).
- Isolates every compilation and simulation inside a temporary directory that is always cleaned up.
- Enforces strict subprocess timeouts to prevent infinite simulation loops (e.g., `always` without delay).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import List, Optional, Tuple

from .models import CompileResult, SimulationResult, ToolchainStatus

MAX_VERILOG_BYTES = 250_000
DEFAULT_COMPILE_TIMEOUT_SEC = 10
DEFAULT_SIM_TIMEOUT_SEC = 10
MAX_VCD_BYTES = 512_000

_WINDOWS_FALLBACK_DIRS = [
    r"C:\iverilog\bin",
    r"C:\Program Files\iverilog\bin",
    r"C:\Program Files (x86)\iverilog\bin",
]

_SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")

# Block system/shell escapes or path-traversal directives in user-supplied Verilog.
_DANGEROUS_DIRECTIVE_PATTERNS = [
    (
        re.compile(r"\$system\s*\(", re.IGNORECASE),
        "System shell call `$system(...)` is blocked for security.",
    ),
    (
        re.compile(r"`include\s+[\"'](?:[A-Za-z]:|[\\/]|.*\.\.)", re.IGNORECASE),
        "Absolute or parent-directory `` `include `` paths are blocked for security.",
    ),
    (
        re.compile(
            r"\$(?:fopen|readmemh|readmemb|writememh|writememb|dumpfile)\s*\(\s*[\"'](?:[A-Za-z]:|[\\/]|.*\.\.)",
            re.IGNORECASE,
        ),
        "File operations targeting paths outside the simulation sandbox are blocked.",
    ),
]


def _resolve_executable(name: str) -> Optional[str]:
    """Locate an executable on PATH or in standard Windows Icarus Verilog install folders."""
    found = shutil.which(name)
    if found and os.path.isfile(found):
        return found

    exe_name = f"{name}.exe" if os.name == "nt" and not name.endswith(".exe") else name
    for directory in _WINDOWS_FALLBACK_DIRS:
        candidate = os.path.join(directory, exe_name)
        if os.path.isfile(candidate):
            return candidate
    return None


def detect_iverilog_toolchain() -> ToolchainStatus:
    """Check whether `iverilog` and `vvp` are available and retrieve the version string."""
    iverilog_path = _resolve_executable("iverilog")
    vvp_path = _resolve_executable("vvp")

    version_str: Optional[str] = None
    errors: List[str] = []

    if not iverilog_path:
        errors.append("`iverilog` executable not found in PATH or C:\\iverilog\\bin.")
    if not vvp_path:
        errors.append("`vvp` executable not found in PATH or C:\\iverilog\\bin.")

    if iverilog_path:
        try:
            proc = subprocess.run(
                [iverilog_path, "-V"],
                capture_output=True,
                text=True,
                timeout=5,
                shell=False,
            )
            first_line = (proc.stdout or proc.stderr or "").splitlines()
            if first_line:
                version_str = first_line[0].strip()
        except (OSError, subprocess.SubprocessError) as exc:
            errors.append(f"Failed to query iverilog version: {exc}")

    return ToolchainStatus(
        iverilog_available=bool(iverilog_path),
        vvp_available=bool(vvp_path),
        iverilog_path=iverilog_path,
        vvp_path=vvp_path,
        iverilog_version=version_str,
        error_message=" ".join(errors) if errors else None,
    )


def sanitize_verilog_filename(filename: str, default: str = "design.v") -> str:
    """Return a safe single-component `.v` or `.sv` filename without directory traversal."""
    base = os.path.basename((filename or "").strip())
    if not base or base in {".", ".."}:
        base = default
    if not _SAFE_FILENAME_RE.match(base):
        base = re.sub(r"[^A-Za-z0-9_.-]", "_", base)
    if not (base.lower().endswith(".v") or base.lower().endswith(".sv")):
        base = f"{base}.v"
    if base.startswith("."):
        base = f"rtl{base}"
    return base


def validate_verilog_source(code: str, label: str = "Verilog source") -> Optional[str]:
    """Validate source text size, encoding safety, and prohibited directives.

    Returns an error message string if invalid, or None when safe.
    """
    if code is None or not code.strip():
        return f"{label} is empty. Please paste Verilog code or upload a .v file."
    if "\x00" in code:
        return f"{label} contains invalid binary/null bytes."
    if len(code.encode("utf-8", errors="replace")) > MAX_VERILOG_BYTES:
        return f"{label} exceeds the maximum allowed size of {MAX_VERILOG_BYTES // 1000} KB."
    for pattern, reason in _DANGEROUS_DIRECTIVE_PATTERNS:
        if pattern.search(code):
            return f"Security check blocked {label}: {reason}"
    return None


def _extract_warnings(stderr: str) -> List[str]:
    """Extract warning lines from compiler stderr."""
    return [line.strip() for line in (stderr or "").splitlines() if "warning:" in line.lower()]


def _compile_in_dir(
    tmpdir: str,
    sources: List[Tuple[str, str]],
    toolchain: ToolchainStatus,
    output_name: str = "sim.vvp",
    timeout_sec: int = DEFAULT_COMPILE_TIMEOUT_SEC,
    top_module: Optional[str] = None,
) -> Tuple[CompileResult, Optional[Path]]:
    """Write Verilog files inside `tmpdir` and invoke `iverilog` safely."""
    if not toolchain.iverilog_available or not toolchain.iverilog_path:
        return (
            CompileResult(
                success=False,
                return_code=-1,
                stdout="",
                stderr=(
                    "Icarus Verilog (`iverilog`) is not installed or not found. "
                    "Install Icarus Verilog for Windows (e.g., C:\\iverilog\\bin) and add it to PATH."
                ),
                toolchain_missing=True,
            ),
            None,
        )

    written_files: List[str] = []
    seen_names: set[str] = set()
    for raw_name, content in sources:
        err = validate_verilog_source(content, label=raw_name)
        if err:
            return (
                CompileResult(
                    success=False,
                    return_code=-1,
                    stdout="",
                    stderr=err,
                    safety_blocked=True,
                ),
                None,
            )
        safe_name = sanitize_verilog_filename(raw_name)
        if safe_name in seen_names:
            stem = Path(safe_name).stem
            safe_name = f"{stem}_{len(seen_names)}.v"
        seen_names.add(safe_name)

        file_path = Path(tmpdir) / safe_name
        file_path.write_text(content, encoding="utf-8")
        written_files.append(safe_name)

    vvp_path = Path(tmpdir) / output_name
    top_args: List[str] = []
    if top_module and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", top_module.strip()):
        top_args = ["-s", top_module.strip()]
    is_sv = any(f.lower().endswith(".sv") for f in written_files) or any(
        re.search(r"\b(?:logic|always_comb|always_ff|always_latch|typedef\s+enum)\b", c or "")
        for _, c in sources
    )
    sv_args = ["-g2012"] if is_sv else []
    cmd = [toolchain.iverilog_path, "-Wall", *sv_args, *top_args, "-o", output_name, *written_files]

    start = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            cwd=tmpdir,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            shell=False,
        )
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        stderr_text = proc.stderr or ""
        return (
            CompileResult(
                success=(proc.returncode == 0),
                return_code=proc.returncode,
                stdout=proc.stdout or "",
                stderr=stderr_text,
                command=cmd,
                duration_ms=round(elapsed_ms, 2),
                warnings=_extract_warnings(stderr_text),
            ),
            vvp_path if proc.returncode == 0 else None,
        )
    except subprocess.TimeoutExpired:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return (
            CompileResult(
                success=False,
                return_code=-1,
                stdout="",
                stderr=f"Compilation timed out after {timeout_sec} seconds.",
                command=cmd,
                duration_ms=round(elapsed_ms, 2),
                timed_out=True,
            ),
            None,
        )
    except OSError as exc:
        return (
            CompileResult(
                success=False,
                return_code=-1,
                stdout="",
                stderr=f"Failed to execute iverilog: {exc}",
                command=cmd,
            ),
            None,
        )


def compile_rtl(
    rtl_code: str,
    rtl_filename: str = "design.v",
    timeout_sec: int = DEFAULT_COMPILE_TIMEOUT_SEC,
    toolchain: Optional[ToolchainStatus] = None,
    extra_sources: Optional[List[Tuple[str, str]]] = None,
    top_module: Optional[str] = None,
) -> CompileResult:
    """Compile one or more RTL Verilog sources in an isolated temporary directory."""
    tc = toolchain or detect_iverilog_toolchain()
    all_sources: List[Tuple[str, str]] = [(rtl_filename, rtl_code)]
    if extra_sources:
        all_sources.extend(extra_sources)
    with tempfile.TemporaryDirectory(prefix="vlsi_compile_") as tmpdir:
        result, _ = _compile_in_dir(
            tmpdir=tmpdir,
            sources=all_sources,
            toolchain=tc,
            timeout_sec=timeout_sec,
            top_module=top_module,
        )
        return result


def _inject_auto_vcd_dump(tb_code: str) -> str:
    """Ensure simulation produces a VCD waveform even if user forgot `$dumpfile`."""
    if not tb_code or "$dumpfile" in tb_code.lower():
        return tb_code

    init_match = re.search(r"\binitial\s+begin\b", tb_code)
    if init_match:
        pos = init_match.end()
        return tb_code[:pos] + '\n    $dumpfile("waveform.vcd");\n    $dumpvars(0);\n' + tb_code[pos:]

    endmod_idx = tb_code.rfind("endmodule")
    if endmod_idx != -1:
        snippet = '\n  initial begin\n    $dumpfile("waveform.vcd");\n    $dumpvars(0);\n  end\n'
        return tb_code[:endmod_idx] + snippet + tb_code[endmod_idx:]
    return tb_code


def simulate_rtl_and_testbench(
    rtl_code: str,
    tb_code: str,
    rtl_filename: str = "design.v",
    tb_filename: str = "testbench.v",
    compile_timeout_sec: int = DEFAULT_COMPILE_TIMEOUT_SEC,
    sim_timeout_sec: int = DEFAULT_SIM_TIMEOUT_SEC,
    toolchain: Optional[ToolchainStatus] = None,
    extra_sources: Optional[List[Tuple[str, str]]] = None,
) -> SimulationResult:
    """Compile RTL + testbench together and run simulation via `vvp` in a temp directory."""
    tc = toolchain or detect_iverilog_toolchain()

    if not tc.is_ready or not tc.vvp_path:
        missing_msg = tc.error_message or "Icarus Verilog (`iverilog` / `vvp`) is unavailable."
        compile_res = CompileResult(
            success=False,
            return_code=-1,
            stdout="",
            stderr=missing_msg,
            toolchain_missing=True,
        )
        return SimulationResult(
            success=False,
            compile_result=compile_res,
            return_code=-1,
            stdout="",
            stderr=missing_msg,
        )

    tb_err = validate_verilog_source(tb_code, label=tb_filename)
    if tb_err:
        err_compile = CompileResult(
            success=False,
            return_code=-1,
            stdout="",
            stderr=tb_err,
            safety_blocked=True,
        )
        return SimulationResult(
            success=False,
            compile_result=err_compile,
            return_code=-1,
            stdout="",
            stderr=tb_err,
        )

    tb_for_sim = _inject_auto_vcd_dump(tb_code)

    all_sources: List[Tuple[str, str]] = [(rtl_filename, rtl_code)]
    if extra_sources:
        all_sources.extend(extra_sources)
    all_sources.append((tb_filename, tb_for_sim))

    with tempfile.TemporaryDirectory(prefix="vlsi_sim_") as tmpdir:
        compile_res, vvp_file = _compile_in_dir(
            tmpdir=tmpdir,
            sources=all_sources,
            toolchain=tc,
            timeout_sec=compile_timeout_sec,
        )
        if not compile_res.success or vvp_file is None:
            return SimulationResult(
                success=False,
                compile_result=compile_res,
                return_code=compile_res.return_code,
                stdout=compile_res.stdout,
                stderr=compile_res.stderr,
                timed_out=compile_res.timed_out,
            )

        start = time.perf_counter()
        try:
            proc = subprocess.run(
                [tc.vvp_path, vvp_file.name],
                cwd=tmpdir,
                capture_output=True,
                text=True,
                timeout=sim_timeout_sec,
                shell=False,
            )
            elapsed_ms = (time.perf_counter() - start) * 1000.0

            vcd_content: Optional[str] = None
            vcd_files = sorted(Path(tmpdir).glob("*.vcd"))
            if vcd_files:
                raw_bytes = vcd_files[0].read_bytes()[:MAX_VCD_BYTES]
                vcd_content = raw_bytes.decode("utf-8", errors="replace")

            return SimulationResult(
                success=(proc.returncode == 0),
                compile_result=compile_res,
                return_code=proc.returncode,
                stdout=proc.stdout or "",
                stderr=proc.stderr or "",
                duration_ms=round(elapsed_ms, 2),
                vcd_content=vcd_content,
            )
        except subprocess.TimeoutExpired as exc:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            partial_out = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            return SimulationResult(
                success=False,
                compile_result=compile_res,
                return_code=-1,
                stdout=partial_out,
                stderr=(
                    f"Simulation timed out after {sim_timeout_sec} seconds. "
                    "Check if your testbench has a clock generator without `$finish`."
                ),
                duration_ms=round(elapsed_ms, 2),
                timed_out=True,
            )
        except OSError as exc:
            return SimulationResult(
                success=False,
                compile_result=compile_res,
                return_code=-1,
                stdout="",
                stderr=f"Failed to execute vvp simulator: {exc}",
            )
