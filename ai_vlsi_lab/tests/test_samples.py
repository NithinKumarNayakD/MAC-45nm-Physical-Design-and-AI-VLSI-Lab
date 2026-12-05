"""Integration tests for all built-in sample projects using real iverilog + vvp."""

from src.models import VerificationStatus
from src.samples import get_sample_map
from src.vcd_parser import parse_vcd
from src.verifier import evaluate_verification
from src.verilog_runner import simulate_rtl_and_testbench


def test_all_five_samples_present():
    samples = get_sample_map()
    assert set(samples.keys()) == {
        "half_adder",
        "full_adder",
        "counter_4bit",
        "adder_4bit_buggy",
        "adder_4bit_fixed",
    }


def test_half_adder_passes():
    s = get_sample_map()["half_adder"]
    sim = simulate_rtl_and_testbench(s.rtl_code, s.tb_code, s.rtl_filename, s.tb_filename)
    ver = evaluate_verification(sim.compile_result, sim)
    assert sim.compile_result.success is True
    assert sim.success is True
    assert ver.status == VerificationStatus.PASS
    assert ver.functional_verified is True


def test_full_adder_passes():
    s = get_sample_map()["full_adder"]
    sim = simulate_rtl_and_testbench(s.rtl_code, s.tb_code, s.rtl_filename, s.tb_filename)
    ver = evaluate_verification(sim.compile_result, sim)
    assert sim.compile_result.success is True
    assert sim.success is True
    assert ver.status == VerificationStatus.PASS
    assert ver.functional_verified is True
    assert ver.passed_count == 8
    assert sim.vcd_content
    parsed_vcd = parse_vcd(sim.vcd_content)
    assert len(parsed_vcd.signals) > 0
    assert len(parsed_vcd.rows) > 0


def test_counter_4bit_passes():
    s = get_sample_map()["counter_4bit"]
    sim = simulate_rtl_and_testbench(s.rtl_code, s.tb_code, s.rtl_filename, s.tb_filename)
    ver = evaluate_verification(sim.compile_result, sim)
    assert sim.compile_result.success is True
    assert ver.status == VerificationStatus.PASS
    assert ver.functional_verified is True


def test_buggy_4bit_adder_compiles_but_fails_verification():
    s = get_sample_map()["adder_4bit_buggy"]
    sim = simulate_rtl_and_testbench(s.rtl_code, s.tb_code, s.rtl_filename, s.tb_filename)
    ver = evaluate_verification(sim.compile_result, sim)
    # Compilation succeeds, proving compile != verified!
    assert sim.compile_result.success is True
    assert sim.success is True
    assert ver.status == VerificationStatus.FAIL
    assert ver.functional_verified is False
    assert ver.failed_count >= 3
    assert "expected=16 actual= 0" in sim.stdout


def test_fixed_4bit_adder_passes_verification():
    s = get_sample_map()["adder_4bit_fixed"]
    sim = simulate_rtl_and_testbench(s.rtl_code, s.tb_code, s.rtl_filename, s.tb_filename)
    ver = evaluate_verification(sim.compile_result, sim)
    assert sim.compile_result.success is True
    assert sim.success is True
    assert ver.status == VerificationStatus.PASS
    assert ver.functional_verified is True
    assert "expected=16 actual=16" in sim.stdout
