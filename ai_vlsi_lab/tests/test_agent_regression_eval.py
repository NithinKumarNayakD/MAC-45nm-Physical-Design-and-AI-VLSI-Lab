"""AI Agent Evaluation Regression Benchmark Suite.

Evaluates `UniversalVlsiAgent` + `analyze_hdl_static` + real Icarus Verilog (`-g2012`) & VVP
across unfamiliar digital hardware designs, synthesizability hazards (`[Synth 8-91]`),
multi-file SystemVerilog designs, and ambiguous prompt clarification handling.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from agent.config import get_or_create_agent_token  # noqa: E402
from agent.main import app as agent_app  # noqa: E402
import backend.ai_agent as ai_agent_mod  # noqa: E402
import backend.ai_service as ai_service_mod  # noqa: E402
from backend.hdl_analyzer import analyze_hdl_static  # noqa: E402
import backend.main as main_mod  # noqa: E402
from backend.main import app, db  # noqa: E402


def test_static_hdl_analyzer_catches_synth_8_91_and_allows_valid_async_reset() -> None:
    bad_rtl = (
        "module bad_ff(input clk, input en, input d, output reg q);\n"
        "  always @(posedge clk or en) begin\n"
        "    if (en) q <= d;\n"
        "  end\n"
        "endmodule\n"
    )
    rep_bad = analyze_hdl_static([("bad_ff.v", bad_rtl)])
    assert rep_bad["clean"] is False
    assert rep_bad["error_count"] >= 1
    assert any(i["code"] == "SYNTH-EVENT-CONTROL" for i in rep_bad["issues"])

    good_rtl = (
        "module good_ff(input clk, input rst_n, input en, input d, output reg q);\n"
        "  always @(posedge clk or negedge rst_n) begin\n"
        "    if (!rst_n) q <= 1'b0;\n"
        "    else if (en) q <= d;\n"
        "  end\n"
        "endmodule\n"
    )
    rep_good = analyze_hdl_static([("good_ff.v", good_rtl)])
    assert rep_good["clean"] is True
    assert rep_good["error_count"] == 0


def test_llm_json_repair_handles_raw_newlines_and_verilog_quotes() -> None:
    malformed = (
        '{\n'
        '  "top_module": "cmp4",\n'
        '  "rtl_code": "module cmp4;\n  // multi-line string\nendmodule",\n'
        '  "tb_code": "initial $display("PASS: ok");",\n'
        '}\n'
    )
    parsed = ai_service_mod._extract_json_from_llm_text(malformed)
    assert parsed["top_module"] == "cmp4"
    assert "module cmp4;" in parsed["rtl_code"]
    assert "PASS: ok" in parsed["tb_code"]


def test_universal_agent_regression_benchmark(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(ai_service_mod, "AI_CONFIG_FILE", tmp_path / "ai_config.json")
    monkeypatch.setattr(ai_service_mod, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("AI_MODEL", "gemini-2.5-flash")
    monkeypatch.setenv("GEMINI_API_KEY", "eval-test-key")

    agent_client_test = TestClient(agent_app)
    tok = get_or_create_agent_token()

    def _call_agent(method: str, path: str, json_body=None, timeout=30.0):
        resp = agent_client_test.request(method, path, headers={"X-Agent-Token": tok}, json=json_body)
        if resp.status_code >= 400:
            raise RuntimeError(resp.json().get("detail", resp.text))
        return resp.json()

    monkeypatch.setattr(main_mod.agent_client, "_request", _call_agent)
    monkeypatch.setattr(main_mod.agent_client, "check_health", lambda: {"connected": True, "status": "ok"})

    client = TestClient(app)
    metrics = []

    # 1. Static Synthesizability Catch + Autonomous Fix ([Synth 8-91] hazard on 4-bit Gray counter)
    def fake_llm_case1(provider, model_name, cfg, prompt):
        assert "SYNTH-EVENT-CONTROL" in prompt
        return {
            "bug_location": "rtl",
            "action": "modify_code",
            "root_cause": "Mixed edge and level signal `en` inside always @(posedge clk or en) causes Vivado [Synth 8-91].",
            "simple_explanation": "Removed `or en` from edge sensitivity list and sampled `en` synchronously.",
            "suggested_fix_summary": "Fixed event control to strictly `always @(posedge clk)`.",
            "relevant_lines": [3],
            "rtl_updates": {
                "gray_counter.v": (
                    "module gray_counter(input wire clk, input wire rst, input wire en, output reg [3:0] gray);\n"
                    "  reg [3:0] bin;\n"
                    "  always @(posedge clk) begin\n"
                    "    if (rst) bin <= 4'b0000;\n"
                    "    else if (en) bin <= bin + 4'b0001;\n"
                    "    gray <= bin ^ (bin >> 1);\n"
                    "  end\n"
                    "endmodule\n"
                )
            },
            "tb_update": None,
            "why_it_works": "Single rising clock edge satisfies FPGA synthesis and Gray code formula updates cleanly.",
            "possible_side_effects": "Synchronous reset requires clock edge.",
            "question_for_user": "",
        }

    p1 = db.create_project(
        name="Eval_GrayCounter_Synth91",
        rtl_filename="gray_counter.v",
        rtl_code=(
            "module gray_counter(input wire clk, input wire rst, input wire en, output reg [3:0] gray);\n"
            "  reg [3:0] bin;\n"
            "  always @(posedge clk or en) begin\n"
            "    if (rst) bin <= 4'b0000;\n"
            "    else if (en) bin <= bin + 4'b0001;\n"
            "    gray <= bin ^ (bin >> 1);\n"
            "  end\n"
            "endmodule\n"
        ),
        tb_filename="gray_counter_tb.v",
        tb_code=(
            "`timescale 1ns/1ps\n"
            "module gray_counter_tb;\n"
            "  reg clk=0, rst=1, en=0; wire [3:0] gray; integer p=0, f=0;\n"
            "  gray_counter dut(.clk(clk), .rst(rst), .en(en), .gray(gray));\n"
            "  always #5 clk = ~clk;\n"
            "  initial begin\n"
            "    #12; rst=0; en=1; #20;\n"
            "    if (gray !== 4'b0001) begin $display(\"FAIL: gray=%b\", gray); f=f+1; end\n"
            "    else begin $display(\"PASS: gray=%b\", gray); p=p+1; end\n"
            "    if (f==0) $display(\"VERIFICATION: PASS (%0d/%0d passed)\", p, p+f); else $display(\"VERIFICATION: FAIL\");\n"
            "    $finish;\n"
            "  end\n"
            "endmodule\n"
        ),
        top_module="gray_counter",
        design_requirements="4-bit synchronous Gray code counter with reset and enable.",
    )
    monkeypatch.setattr(main_mod.universal_agent, "_call_llm_json", fake_llm_case1)
    t0 = time.monotonic()
    r1 = client.post(
        f"/api/projects/{p1['id']}/agent/run",
        json={"mode": "autonomous", "max_retries": 3, "auto_apply_verified": True, "wait": True},
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["status"] == "Verified", f"d1={json.dumps(d1, indent=2)}"
    assert d1["verification"]["verification"] == "VERIFIED"
    metrics.append(("gray_counter_synth91", d1["status"] == "Verified", d1["attempts_used"], time.monotonic() - t0))

    # 2. Functional Bug Repair on Unfamiliar 8-bit Barrel Rotator
    def fake_llm_case2(provider, model_name, cfg, prompt):
        return {
            "bug_location": "rtl",
            "action": "modify_code",
            "root_cause": "Rotate-left forgot circular wrap bits when shamt != 0.",
            "simple_explanation": "Replaced logical shift with true circular 8-bit left rotation.",
            "suggested_fix_summary": "Implemented circular `(din << shamt) | (din >> (8 - shamt))`.",
            "relevant_lines": [3],
            "rtl_updates": {
                "barrel8.v": (
                    "module barrel8(input wire [7:0] din, input wire [2:0] shamt, output wire [7:0] dout);\n"
                    "  assign dout = (shamt == 3'd0) ? din : ((din << shamt) | (din >> (4'd8 - shamt)));\n"
                    "endmodule\n"
                )
            },
            "tb_update": None,
            "why_it_works": "Combines shifted MSBs with wrapped LSBs cleanly.",
            "possible_side_effects": "Pure combinational.",
            "question_for_user": "",
        }

    p2 = db.create_project(
        name="Eval_BarrelRotator",
        rtl_filename="barrel8.v",
        rtl_code=(
            "module barrel8(input wire [7:0] din, input wire [2:0] shamt, output wire [7:0] dout);\n"
            "  assign dout = din << shamt;\n"
            "endmodule\n"
        ),
        tb_filename="barrel8_tb.v",
        tb_code=(
            "module barrel8_tb;\n"
            "  reg [7:0] din; reg [2:0] shamt; wire [7:0] dout; integer p=0, f=0;\n"
            "  barrel8 dut(.din(din), .shamt(shamt), .dout(dout));\n"
            "  initial begin\n"
            "    din=8'b1011_0001; shamt=3'd2; #5;\n"
            "    if (dout === 8'b1100_0110) begin $display(\"PASS: rot2\"); p=p+1; end\n"
            "    else begin $display(\"FAIL: exp=11000110 got=%b\", dout); f=f+1; end\n"
            "    if (f==0) $display(\"VERIFICATION: PASS (%0d/%0d passed)\", p, p); else $display(\"VERIFICATION: FAIL\");\n"
            "    $finish;\n"
            "  end\n"
            "endmodule\n"
        ),
        top_module="barrel8",
        design_requirements="8-bit circular left barrel rotator.",
    )
    monkeypatch.setattr(main_mod.universal_agent, "_call_llm_json", fake_llm_case2)
    t0 = time.monotonic()
    r2 = client.post(
        f"/api/projects/{p2['id']}/agent/run",
        json={"mode": "autonomous", "max_retries": 3, "auto_apply_verified": True, "wait": True},
    )
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["status"] == "Verified"
    metrics.append(("barrel_rotator_fix", d2["status"] == "Verified", d2["attempts_used"], time.monotonic() - t0))

    # 3. Multi-File SystemVerilog (`-g2012` .sv) Generation + Auto Verification
    def fake_llm_sv_gen(provider, model_name, cfg, prompt):
        return {
            "status": "ready",
            "clarification_question": "",
            "top_module": "sv_abs_top",
            "rtl_filename": "sv_abs_top.sv",
            "rtl_code": (
                "module sv_abs_top(input logic signed [7:0] a, output logic [7:0] abs_val);\n"
                "  sv_abs_core u_core(.din(a), .dout(abs_val));\n"
                "endmodule\n"
            ),
            "rtl_files": [
                {
                    "filename": "sv_abs_top.sv",
                    "code": (
                        "module sv_abs_top(input logic signed [7:0] a, output logic [7:0] abs_val);\n"
                        "  sv_abs_core u_core(.din(a), .dout(abs_val));\n"
                        "endmodule\n"
                    ),
                },
                {
                    "filename": "sv_abs_core.sv",
                    "code": (
                        "module sv_abs_core(input logic signed [7:0] din, output logic [7:0] dout);\n"
                        "  always_comb begin\n"
                        "    if (din < 0) dout = -din;\n"
                        "    else dout = din;\n"
                        "  end\n"
                        "endmodule\n"
                    ),
                },
            ],
            "tb_filename": "sv_abs_top_tb.sv",
            "tb_code": (
                "module sv_abs_top_tb;\n"
                "  logic signed [7:0] a; logic [7:0] abs_val; integer p=0, f=0;\n"
                "  sv_abs_top dut(.a(a), .abs_val(abs_val));\n"
                "  initial begin\n"
                "    a = -8'sd25; #5; if (abs_val === 8'd25) begin $display(\"PASS: neg\"); p=p+1; end else begin $display(\"FAIL\"); f=f+1; end\n"
                "    a = 8'sd17; #5; if (abs_val === 8'd17) begin $display(\"PASS: pos\"); p=p+1; end else begin $display(\"FAIL\"); f=f+1; end\n"
                "    if (f==0) $display(\"VERIFICATION: PASS (%0d/%0d passed)\", p, p); else $display(\"VERIFICATION: FAIL\");\n"
                "    $finish;\n"
                "  end\n"
                "endmodule\n"
            ),
            "design_requirements": "8-bit signed absolute value in SystemVerilog.",
            "expected_output": "abs(-25)=25, abs(17)=17",
            "summary": "Generated multi-file SystemVerilog absolute-value design.",
        }

    p3 = db.create_project(name="Eval_SV_Multifile")
    monkeypatch.setattr(main_mod.universal_agent, "_call_llm_json", fake_llm_sv_gen)
    t0 = time.monotonic()
    r3 = client.post(
        f"/api/projects/{p3['id']}/agent/generate-rtl",
        json={"prompt": "Create a SystemVerilog 8-bit signed absolute value circuit.", "run_auto_debug": True, "hdl_standard": "sv", "wait": True},
    )
    assert r3.status_code == 200
    d3 = r3.json()
    assert d3["status"] == "COMPLETED"
    assert d3["run"]["status"] == "Verified"
    assert len(d3["project"]["extra_files"]) == 1
    assert d3["project"]["extra_files"][0]["filename"] == "sv_abs_core.sv"
    metrics.append(("sv_multifile_gen", d3["run"]["status"] == "Verified", d3["run"]["attempts_used"], time.monotonic() - t0))

    # 4. Ambiguous Requirements Clarification Guard
    def fake_llm_clarify(provider, model_name, cfg, prompt):
        return {
            "status": "needs_clarification",
            "clarification_question": "What protocol (SPI/I2C/UART), bus width, and clock polarity should the controller implement?",
        }

    monkeypatch.setattr(main_mod.universal_agent, "_call_llm_json", fake_llm_clarify)
    r4 = client.post(
        f"/api/projects/{p3['id']}/agent/generate-rtl",
        json={"prompt": "make controller", "run_auto_debug": True, "wait": True},
    )
    assert r4.status_code == 200
    assert r4.json()["status"] == "NEEDS_CLARIFICATION"
    assert "protocol" in r4.json()["question"].lower()

    # Summarize structured regression benchmark rates
    success_rate = sum(1 for _, ok, _, _ in metrics if ok) / len(metrics)
    assert success_rate == 1.0
