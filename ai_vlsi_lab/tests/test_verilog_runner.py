"""Tests for src.verilog_runner safety, toolchain detection, compilation, and simulation."""

import pytest

from src.verilog_runner import (
    compile_rtl,
    detect_iverilog_toolchain,
    sanitize_verilog_filename,
    simulate_rtl_and_testbench,
    validate_verilog_source,
)


def test_toolchain_available():
    tc = detect_iverilog_toolchain()
    assert tc.iverilog_available is True
    assert tc.vvp_available is True
    assert tc.is_ready is True
    assert tc.iverilog_version


def test_sanitize_verilog_filename():
    assert sanitize_verilog_filename("../../evil.py") == "evil.py.v"
    assert sanitize_verilog_filename("C:\\temp\\my_adder.v") == "my_adder.v"
    assert sanitize_verilog_filename("   ") == "design.v"
    assert sanitize_verilog_filename("half adder.v") == "half_adder.v"


def test_security_blocks_system_and_traversal():
    assert validate_verilog_source("module m; initial $system(\"calc\"); endmodule") is not None
    assert validate_verilog_source('`include "../secret.v"\nmodule m; endmodule') is not None
    assert validate_verilog_source('module m; initial $dumpfile("C:/temp/x.vcd"); endmodule') is not None
    assert validate_verilog_source("module m(input wire a, output wire y); assign y = a; endmodule") is None


def test_compile_invalid_rtl_reports_error():
    bad_rtl = "module broken(input wire a, output wire y);\n  assign y = a\nendmodule\n"
    res = compile_rtl(bad_rtl, "broken.v")
    assert res.success is False
    assert res.return_code != 0
    assert res.stderr


def test_simulation_timeout_prevents_infinite_loop():
    rtl = "module dummy(input wire a, output wire y); assign y = a; endmodule\n"
    tb = (
        "module tb;\n"
        "  reg a; wire y;\n"
        "  dummy dut(.a(a), .y(y));\n"
        "  initial begin a = 0; forever #1 a = ~a; end\n"
        "endmodule\n"
    )
    sim = simulate_rtl_and_testbench(rtl, tb, sim_timeout_sec=1)
    assert sim.compile_result.success is True
    assert sim.success is False
    assert sim.timed_out is True
    assert "timed out" in sim.stderr.lower()


def test_auto_vcd_generated_even_without_dumpfile():
    rtl = "module inv(input wire a, output wire y); assign y = ~a; endmodule\n"
    tb = (
        "module tb;\n"
        "  reg a; wire y;\n"
        "  inv dut(.a(a), .y(y));\n"
        "  initial begin a = 0; #10; a = 1; #10; $display(\"VERIFICATION: PASS\"); $finish; end\n"
        "endmodule\n"
    )
    sim = simulate_rtl_and_testbench(rtl, tb)
    assert sim.success is True
    assert sim.vcd_content is not None
    assert "$var" in sim.vcd_content
