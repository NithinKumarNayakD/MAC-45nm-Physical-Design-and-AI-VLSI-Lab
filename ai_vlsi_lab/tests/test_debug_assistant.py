"""Tests for rule-based Debug Assistant explanations, suggested fixes, and truthfulness."""

from unittest.mock import patch

from src.debug_assistant import (
    AIDebugBackend,
    DebugAssistant,
    FutureAIDebugBackend,
    RuleBasedDebugBackend,
    build_ai_prompt,
)
from src.models import DebugContext
from src.samples import get_sample_map
from src.verifier import evaluate_verification
from src.verilog_runner import compile_rtl, simulate_rtl_and_testbench


def test_missing_semicolon_detected_and_fixed():
    bad_rtl = "module m(input wire a, output wire y);\n  assign y = a\nendmodule\n"
    comp = compile_rtl(bad_rtl, "m.v")
    ver = evaluate_verification(compile_result=comp)
    assistant = DebugAssistant(RuleBasedDebugBackend())
    report = assistant.analyze(DebugContext(rtl_code=bad_rtl, rtl_filename="m.v", compile_result=comp, verification_result=ver))

    assert report.is_verified_pass is False
    assert any("semicolon" in f.title.lower() or "syntax" in f.category.lower() for f in report.findings)
    assert report.suggested_rtl is not None
    fixed_comp = compile_rtl(report.suggested_rtl, "m.v")
    assert fixed_comp.success is True


def test_undeclared_signal_detected():
    bad_rtl = "module m(input wire a, output wire y);\n  assign y = missing_sig;\nendmodule\n"
    comp = compile_rtl(bad_rtl, "m.v")
    assistant = DebugAssistant()
    report = assistant.analyze(DebugContext(rtl_code=bad_rtl, rtl_filename="m.v", compile_result=comp))
    assert any(f.category == "Undeclared Signal" for f in report.findings)


def test_incorrect_module_name_in_testbench_detected():
    rtl = "module full_adder(input wire a, output wire y); assign y = a; endmodule\n"
    tb = "module tb; reg a; wire y; full_ader dut(.a(a), .y(y)); endmodule\n"
    sim = simulate_rtl_and_testbench(rtl, tb, "full_adder.v", "tb.v")
    assistant = DebugAssistant()
    report = assistant.analyze(
        DebugContext(
            rtl_code=rtl,
            rtl_filename="full_adder.v",
            tb_code=tb,
            tb_filename="tb.v",
            compile_result=sim.compile_result,
            simulation_result=sim,
        )
    )
    assert any("Module" in f.category for f in report.findings)
    assert report.suggested_tb is not None
    assert "full_adder dut" in report.suggested_tb


def test_reg_vs_wire_mismatch_detected_and_fixed():
    bad_rtl = (
        "module dff(input wire clk, input wire d, output wire q);\n"
        "  always @(posedge clk) q <= d;\n"
        "endmodule\n"
    )
    comp = compile_rtl(bad_rtl, "dff.v")
    assistant = DebugAssistant()
    report = assistant.analyze(DebugContext(rtl_code=bad_rtl, rtl_filename="dff.v", compile_result=comp))
    assert any(f.category == "reg vs wire Mismatch" for f in report.findings)
    assert report.suggested_rtl is not None
    assert compile_rtl(report.suggested_rtl, "dff.v").success is True


def test_carry_width_bug_detected_and_suggested_5bit_fix():
    buggy = get_sample_map()["adder_4bit_buggy"]
    sim = simulate_rtl_and_testbench(buggy.rtl_code, buggy.tb_code, buggy.rtl_filename, buggy.tb_filename)
    ver = evaluate_verification(sim.compile_result, sim)
    assistant = DebugAssistant()
    report = assistant.analyze(
        DebugContext(
            rtl_code=buggy.rtl_code,
            rtl_filename=buggy.rtl_filename,
            tb_code=buggy.tb_code,
            tb_filename=buggy.tb_filename,
            compile_result=sim.compile_result,
            simulation_result=sim,
            verification_result=ver,
        )
    )
    assert report.is_verified_pass is False
    assert any("Carry-Width" in f.category for f in report.findings)
    assert report.suggested_rtl is not None
    assert "[4:0] sum" in report.suggested_rtl
    assert compile_rtl(report.suggested_rtl, buggy.rtl_filename).success is True


def test_future_ai_backend_extension_interface():
    ctx = DebugContext(rtl_code="module m; endmodule")
    prompt = build_ai_prompt(ctx)
    assert "VLSI RTL Verification" in prompt
    ai_backend = FutureAIDebugBackend(provider="gemini")
    report = DebugAssistant(ai_backend).analyze(ctx)
    assert report.is_verified_pass is False
    assert len(report.findings) == 1


def test_implicit_undeclared_rtl_signal_detected_and_autofixed():
    # Standard Verilog silently compiles an undeclared 1-bit `summ` typo as an implicit net!
    rtl = "module ha(input wire a, input wire b, output wire sum);\n  assign summ = a ^ b;\nendmodule\n"
    comp = compile_rtl(rtl, "ha.v")
    report = DebugAssistant().analyze(DebugContext(rtl_code=rtl, rtl_filename="ha.v", compile_result=comp))
    assert any("Undeclared" in f.category for f in report.findings)
    assert report.suggested_rtl is not None
    assert "assign sum = a ^ b;" in report.suggested_rtl


def test_combinational_latch_warning_detected():
    rtl = (
        "module latch_demo(input wire en, input wire d, output reg q);\n"
        "  always @(*) begin\n"
        "    if (en) q = d;\n"
        "  end\n"
        "endmodule\n"
    )
    report = DebugAssistant().analyze(DebugContext(rtl_code=rtl, rtl_filename="latch_demo.v"))
    assert any("Latch" in f.category for f in report.findings)


def test_duplicate_signal_declaration_detected_and_autofixed():
    rtl = (
        "module mac_unit #(\n"
        "  parameter DATA_WIDTH = 8,\n"
        "  parameter ACC_WIDTH = 20\n"
        ")(\n"
        "  input wire clk,\n"
        "  input wire signed [DATA_WIDTH-1:0] a,\n"
        "  input wire signed [DATA_WIDTH-1:0] b,\n"
        "  output reg signed [ACC_WIDTH-1:0] acc\n"
        ");\n"
        "  wire product;\n"
        "  wire signed [(2*DATA_WIDTH)-1:0] product;\n"
        "  assign product = a * b;\n"
        "  always @(posedge clk) acc <= acc + product;\n"
        "endmodule\n"
    )
    comp = compile_rtl(rtl, "design.v")
    assert comp.success is False
    report = DebugAssistant().analyze(DebugContext(rtl_code=rtl, rtl_filename="design.v", compile_result=comp))
    assert any(f.category == "Duplicate Declaration" for f in report.findings)
    assert report.suggested_rtl is not None
    assert "wire signed [(2*DATA_WIDTH)-1:0] product;" in report.suggested_rtl
    assert "  wire product;\n" not in report.suggested_rtl
    assert compile_rtl(report.suggested_rtl, "design.v").success is True


def test_missing_port_comma_and_assign_to_reg_autofixed():
    bad_comma = "module p(\n  input wire a\n  output wire y\n);\n  assign y = a;\nendmodule\n"
    comp1 = compile_rtl(bad_comma, "p.v")
    rep1 = DebugAssistant().analyze(DebugContext(rtl_code=bad_comma, rtl_filename="p.v", compile_result=comp1))
    assert rep1.suggested_rtl is not None
    assert compile_rtl(rep1.suggested_rtl, "p.v").success is True

    bad_reg = "module r(input wire a, output reg y);\n  assign y = a;\nendmodule\n"
    comp2 = compile_rtl(bad_reg, "r.v")
    rep2 = DebugAssistant().analyze(DebugContext(rtl_code=bad_reg, rtl_filename="r.v", compile_result=comp2))
    assert rep2.suggested_rtl is not None
    assert compile_rtl(rep2.suggested_rtl, "r.v").success is True


def test_ai_debug_backend_parses_llm_json_and_verifies_honestly():
    rtl = "module m(input wire a, output wire y); assign y = ~a; endmodule\n"
    backend = AIDebugBackend(provider="gemini", api_key="test-key", model_name="gemini-2.5-flash")
    mock_payload = {
        "summary": "Inverted output instead of buffer",
        "findings": [
            {
                "category": "Logic Error",
                "severity": "error",
                "line": 1,
                "file_label": "RTL",
                "title": "Unwanted inversion on output y",
                "beginner_explanation": "Uses ~a instead of a.",
                "how_to_fix": "Change assign y = ~a to assign y = a.",
            }
        ],
        "corrected_rtl": "module m(input wire a, output wire y); assign y = a; endmodule\n",
        "corrected_tb": None,
    }
    with patch.object(backend, "_call_llm_json", return_value=mock_payload):
        rep = DebugAssistant(backend).analyze(DebugContext(rtl_code=rtl, rtl_filename="m.v"))
    assert rep.is_verified_pass is False
    assert rep.suggested_rtl is not None
    assert "assign y = a;" in rep.suggested_rtl
    assert compile_rtl(rep.suggested_rtl, "m.v").success is True
