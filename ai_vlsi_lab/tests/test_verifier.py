"""Unit tests for functional verification state separation."""

from src.models import CompileResult, SimulationResult, VerificationStatus
from src.verifier import evaluate_verification


def test_compile_only_is_not_verified():
    comp = CompileResult(success=True, return_code=0, stdout="", stderr="")
    ver = evaluate_verification(compile_result=comp, simulation_result=None)
    assert ver.compile_passed is True
    assert ver.simulation_ran is False
    assert ver.functional_verified is False
    assert ver.status == VerificationStatus.NOT_RUN


def test_compile_failure_gives_compile_failed():
    comp = CompileResult(success=False, return_code=1, stdout="", stderr="syntax error")
    ver = evaluate_verification(compile_result=comp, simulation_result=None)
    assert ver.status == VerificationStatus.COMPILE_FAILED
    assert ver.functional_verified is False


def test_simulation_without_assertions_is_inconclusive():
    comp = CompileResult(success=True, return_code=0, stdout="", stderr="")
    sim = SimulationResult(
        success=True,
        compile_result=comp,
        return_code=0,
        stdout="a=1 b=1 sum=2\n",
        stderr="",
    )
    ver = evaluate_verification(comp, sim)
    assert ver.status == VerificationStatus.INCONCLUSIVE
    assert ver.functional_verified is False


def test_simulation_with_fail_line_fails():
    comp = CompileResult(success=True, return_code=0, stdout="", stderr="")
    sim = SimulationResult(
        success=True,
        compile_result=comp,
        return_code=0,
        stdout="TEST 1: PASS\nTEST 2: FAIL expected=16 actual=0\n",
        stderr="",
    )
    ver = evaluate_verification(comp, sim)
    assert ver.status == VerificationStatus.FAIL
    assert ver.functional_verified is False
    assert ver.passed_count == 1
    assert ver.failed_count == 1
