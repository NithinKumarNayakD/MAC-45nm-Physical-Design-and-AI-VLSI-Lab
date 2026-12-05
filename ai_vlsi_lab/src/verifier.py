"""Functional verification evaluator.

Strictly separates compilation success from functional verification PASS/FAIL.
"""

from __future__ import annotations

import re
from typing import List

from .models import (
    CompileResult,
    SimulationResult,
    TestCaseResult,
    VerificationResult,
    VerificationStatus,
)

_EXPLICIT_PASS_SUMMARY_RE = re.compile(
    r"\b(?:VERIFICATION\s*:\s*PASS|ALL\s+(?:TESTS?|CHECKS?)\s+PASSED|STATUS\s*:\s*PASS)\b",
    re.IGNORECASE,
)
_EXPLICIT_FAIL_SUMMARY_RE = re.compile(
    r"\b(?:VERIFICATION\s*:\s*FAIL|TESTBENCH\s+FAILED|STATUS\s*:\s*FAIL)\b",
    re.IGNORECASE,
)
_LINE_FAIL_RE = re.compile(r"\b(?:FAIL|FAILED|ERROR|MISMATCH|FATAL)\b", re.IGNORECASE)
_LINE_PASS_RE = re.compile(r"\b(?:PASS|PASSED|OK)\b", re.IGNORECASE)
_HEADER_SKIP_RE = re.compile(r"(?:expected\s*\|\s*status|^-+\+)", re.IGNORECASE)
_RUNTIME_ERROR_RE = re.compile(r"(?:ERROR:|FATAL:|\$finish at simulation time|\$stop)", re.IGNORECASE)


def evaluate_verification(
    compile_result: CompileResult | None = None,
    simulation_result: SimulationResult | None = None,
) -> VerificationResult:
    """Compute a truthful VerificationResult from compilation and simulation outcomes."""
    if simulation_result is None and compile_result is None:
        return VerificationResult(
            status=VerificationStatus.NOT_RUN,
            compile_passed=False,
            simulation_ran=False,
            functional_verified=False,
            details="No compilation or simulation has been run yet.",
        )

    comp = simulation_result.compile_result if simulation_result is not None else compile_result
    assert comp is not None

    if not comp.success:
        return VerificationResult(
            status=VerificationStatus.COMPILE_FAILED,
            compile_passed=False,
            simulation_ran=False,
            functional_verified=False,
            details=(
                "Verification cannot run because Verilog compilation failed. "
                "Fix syntax or elaboration errors first."
            ),
        )

    if simulation_result is None:
        return VerificationResult(
            status=VerificationStatus.NOT_RUN,
            compile_passed=True,
            simulation_ran=False,
            functional_verified=False,
            details=(
                "RTL compiled successfully, but compilation alone does NOT verify functional correctness. "
                "Run a testbench simulation to verify behavior."
            ),
        )

    if simulation_result.timed_out or simulation_result.return_code != 0:
        return VerificationResult(
            status=VerificationStatus.SIMULATION_ERROR,
            compile_passed=True,
            simulation_ran=False,
            functional_verified=False,
            details=simulation_result.stderr or "Simulation failed or timed out before completing.",
        )

    stdout = simulation_result.stdout or ""
    stderr = simulation_result.stderr or ""
    combined_lines = [line.strip() for line in stdout.splitlines() if line.strip()]

    case_results: List[TestCaseResult] = []
    explicit_pass_summary = False
    explicit_fail_summary = False

    for line in combined_lines:
        if _HEADER_SKIP_RE.search(line):
            continue
        if _EXPLICIT_PASS_SUMMARY_RE.search(line):
            explicit_pass_summary = True
            continue
        if _EXPLICIT_FAIL_SUMMARY_RE.search(line):
            explicit_fail_summary = True
            continue

        if _LINE_FAIL_RE.search(line):
            case_results.append(TestCaseResult(line=line, passed=False, summary=line))
        elif _LINE_PASS_RE.search(line):
            case_results.append(TestCaseResult(line=line, passed=True, summary=line))

    stderr_errors = [
        line.strip()
        for line in stderr.splitlines()
        if line.strip() and ("error" in line.lower() or "fatal" in line.lower())
    ]

    passed_count = sum(1 for item in case_results if item.passed)
    failed_count = sum(1 for item in case_results if not item.passed)
    total_checks = len(case_results)

    if explicit_fail_summary or failed_count > 0 or stderr_errors:
        fail_total = failed_count if failed_count > 0 else max(1, len(stderr_errors))
        return VerificationResult(
            status=VerificationStatus.FAIL,
            compile_passed=True,
            simulation_ran=True,
            functional_verified=False,
            passed_count=passed_count,
            failed_count=fail_total,
            total_checks=total_checks,
            details=(
                f"Verification FAILED: {fail_total} failure(s) detected during testbench simulation."
            ),
            case_results=case_results,
        )

    if explicit_pass_summary or passed_count > 0:
        return VerificationResult(
            status=VerificationStatus.PASS,
            compile_passed=True,
            simulation_ran=True,
            functional_verified=True,
            passed_count=passed_count if passed_count > 0 else 1,
            failed_count=0,
            total_checks=total_checks if total_checks > 0 else 1,
            details=(
                f"Verification PASSED: {passed_count or 1} check(s) passed with 0 failures."
            ),
            case_results=case_results,
        )

    return VerificationResult(
        status=VerificationStatus.INCONCLUSIVE,
        compile_passed=True,
        simulation_ran=True,
        functional_verified=False,
        passed_count=0,
        failed_count=0,
        total_checks=0,
        details=(
            "Simulation ran cleanly, but no explicit PASS/FAIL self-checks were detected in `$display` output. "
            "Add self-checking assertions (printing PASS/FAIL) to verify functional correctness."
        ),
        case_results=[],
    )
