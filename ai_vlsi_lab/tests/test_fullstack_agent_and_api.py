"""Integration & security tests for the Local VLSI EDA Agent, SQLite DB, and FastAPI Backend."""

from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from agent.config import (
    DESIGNATED_WORKSPACE,
    get_or_create_agent_token,
    validate_manual_vivado_path,
    validate_workspace_path,
)
from agent.main import app as agent_app
from backend.database import VLSIDatabase
from backend.main import app as backend_app


def test_local_agent_requires_valid_token():
    client = TestClient(agent_app)
    assert client.get("/health").status_code == 200
    assert client.get("/tools").status_code == 401
    assert client.get("/tools", headers={"X-Agent-Token": "wrong-token"}).status_code == 401

    tok = get_or_create_agent_token()
    res = client.get("/tools", headers={"X-Agent-Token": tok})
    assert res.status_code == 200
    data = res.json()
    assert data["iverilog"]["available"] is True
    assert data["vivado"]["available"] is True
    assert "cadence" in data


def test_agent_workspace_path_confinement_and_manual_vivado_validation(tmp_path):
    # Outside designated workspace must raise PermissionError
    outside = tmp_path / "evil.xpr"
    outside.write_text("x")
    try:
        validate_workspace_path(str(outside), must_exist=True, expected_suffix=".xpr")
        assert False, "Expected PermissionError for outside workspace path"
    except PermissionError:
        pass

    # Manual vivado path rejects non-vivado binaries
    fake_calc = tmp_path / "calc.exe"
    fake_calc.write_text("x")
    try:
        validate_manual_vivado_path(str(fake_calc))
        assert False, "Expected ValueError for non-vivado executable"
    except ValueError:
        pass


def test_agent_gui_launch_uses_validated_vivado_and_reports_real_pid(tmp_path):
    tok = get_or_create_agent_token()
    client = TestClient(agent_app)

    # Create a temporary dummy .xpr inside designated fpga_output workspace, then clean up
    test_proj_dir = DESIGNATED_WORKSPACE / "vivado_project" / "_pytest_gui_dummy"
    test_proj_dir.mkdir(parents=True, exist_ok=True)
    xpr = test_proj_dir / "_pytest_gui_dummy.xpr"
    xpr.write_text("<Project Version=\"7\" Minor=\"38\"></Project>", encoding="utf-8")

    try:
        mock_proc = MagicMock()
        mock_proc.pid = 42424
        mock_proc.poll.return_value = None

        with patch("agent.main.subprocess.Popen", return_value=mock_proc) as popen_mock:
            res = client.post(
                "/vivado/launch-gui",
                headers={"X-Agent-Token": tok},
                json={"action": "open_project", "xpr_path": str(xpr)},
            )
            assert res.status_code == 200
            body = res.json()
            assert body["launched"] is True
            assert body["pid"] == 42424
            assert popen_mock.called
            cmd_args = popen_mock.call_args[0][0]
            assert "-mode" in cmd_args and "gui" in cmd_args
            assert Path(body["script_path"]).is_file()
    finally:
        xpr.unlink(missing_ok=True)
        (DESIGNATED_WORKSPACE / "scripts" / "launch_gui_open_project.tcl").unlink(missing_ok=True)
        if test_proj_dir.exists():
            test_proj_dir.rmdir()


def test_agent_hw_program_requires_explicit_confirmation():
    tok = get_or_create_agent_token()
    client = TestClient(agent_app)
    res = client.post(
        "/vivado/hw-program",
        headers={"X-Agent-Token": tok},
        json={"bitstream_path": str(DESIGNATED_WORKSPACE / "bitstream" / "none.bit"), "confirmed": False},
    )
    assert res.status_code == 400


def test_sqlite_database_seeds_samples_and_crud(tmp_path):
    db = VLSIDatabase(db_path=tmp_path / "test_vlsi.db")
    projects = db.list_projects()
    assert len(projects) == 5

    created = db.create_project(name="Test Counter", rtl_filename="cnt.v", rtl_code="module cnt(input wire clk); endmodule")
    assert created["top_module"] == "cnt"

    updated = db.update_project(created["id"], {"description": "Updated desc"})
    assert updated["description"] == "Updated desc"

    assert db.delete_project(created["id"]) is True


def test_backend_api_compile_simulate_and_fpga_xdc_via_agent():
    agent_client_test = TestClient(agent_app)
    backend_test = TestClient(backend_app)

    # Wire backend's agent_client to talk to TestClient(agent_app) transparently for deterministic unit testing
    tok = get_or_create_agent_token()

    def _call_agent(method: str, path: str, json_body=None, timeout=30.0):
        resp = agent_client_test.request(method, path, headers={"X-Agent-Token": tok}, json=json_body)
        if resp.status_code >= 400:
            raise RuntimeError(resp.json().get("detail", resp.text))
        return resp.json()

    with patch("backend.main.agent_client._request", side_effect=_call_agent), patch(
        "backend.main.agent_client.check_health",
        return_value={"connected": True, "status": "ok"},
    ):
        # Tools check
        tools_res = backend_test.get("/api/tools")
        assert tools_res.status_code == 200
        assert tools_res.json()["iverilog"]["available"] is True

        # Create Full Adder project & simulate
        proj = backend_test.post("/api/projects", json={"name": "API Full Adder", "sample_key": "full_adder"}).json()
        pid = proj["id"]
        try:
            sim = backend_test.post(f"/api/projects/{pid}/simulate")
            assert sim.status_code == 200
            sim_data = sim.json()
            assert sim_data["verification"]["status"] == "PASS"
            assert sim_data["vcd"]["available"] is True

            # Auto-XDC for ZedBoard
            xdc_res = backend_test.post(
                f"/api/projects/{pid}/fpga/auto-xdc",
                json={"board_key": "zedboard"},
            )
            assert xdc_res.status_code == 200
            assert xdc_res.json()["validation"]["is_valid"] is True
            assert "F22" in xdc_res.json()["xdc_text"]
        finally:
            backend_test.delete(f"/api/projects/{pid}")


def test_parse_iverilog_markers_and_ai_key_redaction():
    from backend.main import _parse_iverilog_markers
    import backend.ai_service as ai_svc

    stderr = (
        "design.v:16: error: 'product' has already been declared in this scope.\n"
        "design.v:14: It was declared here as a net.\n"
        "testbench.v:22: warning: implicit net wire\n"
    )
    markers = _parse_iverilog_markers(stderr, "design.v", "testbench.v")
    assert len(markers) == 3
    assert markers[0]["file"] == "rtl" and markers[0]["line"] == 16 and markers[0]["severity"] == "error"
    assert markers[2]["file"] == "tb" and markers[2]["line"] == 22 and markers[2]["severity"] == "warning"

    with patch.dict("os.environ", {"AI_PROVIDER": "gemini", "GEMINI_API_KEY": "super-secret-xyz-123"}, clear=False):
        with patch.object(ai_svc, "ENV_FILE", Path("/nonexistent/.env")), patch.object(
            ai_svc, "AI_CONFIG_FILE", Path("/nonexistent/ai_config.json")
        ):
            backend_test = TestClient(backend_app)
            pub = backend_test.get("/api/settings/ai").json()
            assert pub["configured"] is True
            assert pub["has_api_key"] is True
            assert "super-secret-xyz-123" not in str(pub)
            bad_url = backend_test.post(
                "/api/settings/ai",
                json={"provider": "gemini", "model_name": "gemini-2.5-flash", "api_key": "https://aistudio.google.com/apikey"},
            )
            assert bad_url.status_code == 400


def test_real_ai_service_honesty_not_configured_failed_and_mocked_fix():
    from backend.ai_service import AIDebugInput, RealLLMDebugService
    import backend.ai_service as ai_svc

    svc = RealLLMDebugService()
    sample_in = AIDebugInput(
        rtl_code="module adder_4bit(input [3:0] a, b, output [3:0] sum);\n  assign sum = a + b;\nendmodule\n",
        rtl_filename="adder_4bit.v",
        compiler_errors="",
        tb_code="module tb; endmodule",
        tb_filename="adder_4bit_tb.v",
        simulation_output="FAIL: 1111 + 0001 -> expected=16 (10000) actual=0 (bin=0000)",
        expected_output="expected=16 (10000)",
        module_interface="Module `adder_4bit` ports: input [3:0] a, input [3:0] b, output [3:0] sum",
        design_requirements="Support full 5-bit unsigned sum so 15+1=16 does not wrap.",
    )

    # 1. Unconfigured returns NOT_CONFIGURED, never mocked fix
    with patch.dict("os.environ", {"AI_PROVIDER": "", "GEMINI_API_KEY": "", "OPENAI_API_KEY": ""}, clear=False):
        with patch.object(ai_svc, "ENV_FILE", Path("/nonexistent/.env")), patch.object(
            ai_svc, "AI_CONFIG_FILE", Path("/nonexistent/ai_config.json")
        ):
            res_unconf = svc.analyze(sample_in)
            assert res_unconf.status == "NOT_CONFIGURED"
            assert res_unconf.corrected_rtl is None

    # 2. Configured provider raising network error returns FAILED cleanly
    with patch.dict("os.environ", {"AI_PROVIDER": "gemini", "GEMINI_API_KEY": "fake-key-for-unit-test"}, clear=False):
        with patch.object(ai_svc, "ENV_FILE", Path("/nonexistent/.env")), patch.object(
            ai_svc, "AI_CONFIG_FILE", Path("/nonexistent/ai_config.json")
        ):
            with patch.object(svc, "_call_provider", side_effect=RuntimeError("503 upstream unavailable fake-key-for-unit-test")):
                res_fail = svc.analyze(sample_in)
                assert res_fail.status == "FAILED"
                assert "503" in res_fail.error_message
                assert "fake-key-for-unit-test" not in res_fail.error_message
                assert res_fail.corrected_rtl is None

            # 3. Valid LLM JSON response produces structured diagnosis + unified diff
            mock_llm_json = {
                "root_cause": "Output `sum` is 4 bits (`[3:0]`), dropping carry-out when 1111 + 0001 = 10000.",
                "relevant_lines": [1, 2],
                "simple_explanation": "A 4-bit sum overflows above 15; widening `sum` to `[4:0]` preserves bit 4.",
                "suggested_fix_summary": "Widen output `sum` from `[3:0]` to `[4:0]`.",
                "corrected_rtl": "module adder_4bit(input [3:0] a, b, output [4:0] sum);\n  assign sum = a + b;\nendmodule\n",
                "corrected_tb": None,
                "why_it_works": "5-bit output holds values 0..30 without truncating carry.",
                "possible_side_effects": "Connected testbench `sum` wire must also be `[4:0]`.",
            }
            with patch.object(svc, "_call_provider", return_value=mock_llm_json) as mocked_call:
                res_ok = svc.analyze(sample_in)
                assert mocked_call.called
                sent_prompt = mocked_call.call_args[0][3]
                assert "1. MODULE INTERFACE:" in sent_prompt
                assert "2. USER DESIGN REQUIREMENTS:" in sent_prompt
                assert "7. EXPECTED OUTPUT:" in sent_prompt
                assert res_ok.status == "COMPLETED"
                assert "output [4:0] sum" in (res_ok.corrected_rtl or "")
                assert "-module adder_4bit(input [3:0] a, b, output [3:0] sum);" in res_ok.unified_diff


def test_end_to_end_adder_bug_diagnosis_accept_backup_reverify_and_undo():
    import backend.ai_service as ai_svc
    from backend.main import WORKSPACES_ROOT, real_ai_service

    agent_client_test = TestClient(agent_app)
    backend_test = TestClient(backend_app)
    tok = get_or_create_agent_token()

    def _call_agent(method: str, path: str, json_body=None, timeout=30.0):
        resp = agent_client_test.request(method, path, headers={"X-Agent-Token": tok}, json=json_body)
        if resp.status_code >= 400:
            raise RuntimeError(resp.json().get("detail", resp.text))
        return resp.json()

    fixed_rtl = (
        "module adder_4bit (\n"
        "    input  wire [3:0] a,\n"
        "    input  wire [3:0] b,\n"
        "    output wire [4:0] sum\n"
        ");\n"
        "    assign sum = a + b;\n"
        "endmodule\n"
    )
    fixed_tb = (
        "`timescale 1ns/1ps\n"
        "module adder_4bit_tb;\n"
        "    reg [3:0] a, b;\n"
        "    wire [4:0] sum;\n"
        "    integer errors = 0;\n"
        "    adder_4bit dut (.a(a), .b(b), .sum(sum));\n"
        "    initial begin\n"
        "        a = 4'b1111; b = 4'b0001; #10;\n"
        "        if (sum !== 5'b10000) begin\n"
        "            $display(\"FAIL: expected=16 actual=%0d\", sum);\n"
        "            errors = errors + 1;\n"
        "        end else $display(\"PASS: 1111 + 0001 = %b (%0d)\", sum, sum);\n"
        "        if (errors == 0) $display(\"VERIFICATION: PASS (1 tests)\");\n"
        "        $finish;\n"
        "    end\n"
        "endmodule\n"
    )

    with patch("backend.main.agent_client._request", side_effect=_call_agent), patch(
        "backend.main.agent_client.check_health",
        return_value={"connected": True, "status": "ok"},
    ):
        proj = backend_test.post(
            "/api/projects",
            json={"name": "Adder Bug E2E", "sample_key": "adder_4bit_buggy"},
        ).json()
        pid = proj["id"]
        try:
            # Step 1: Real simulation of faulty 4-bit adder must FAIL on 1111 + 0001
            sim1 = backend_test.post(f"/api/projects/{pid}/simulate")
            assert sim1.status_code == 200
            sim1_data = sim1.json()
            assert sim1_data["verification"]["status"] == "FAIL"
            assert "1111 + 0001" in sim1_data["run"]["stdout"]
            assert (WORKSPACES_ROOT / f"project_{pid}" / proj["rtl_filename"]).is_file()

            # Step 2: AI Diagnose returns honest NOT_CONFIGURED when unconfigured
            with patch.dict("os.environ", {"AI_PROVIDER": "", "GEMINI_API_KEY": "", "OPENAI_API_KEY": ""}, clear=False):
                with patch.object(ai_svc, "ENV_FILE", Path("/nonexistent/.env")), patch.object(
                    ai_svc, "AI_CONFIG_FILE", Path("/nonexistent/ai_config.json")
                ):
                    diag_unconf = backend_test.post(
                        f"/api/projects/{pid}/ai-diagnose",
                        json={"trigger_type": "simulation_mismatch"},
                    ).json()
                    assert diag_unconf["status"] == "NOT_CONFIGURED"

            # Step 3: With real LLM API configured & mocked HTTP payload, diagnosis returns diff & fix
            with patch.dict("os.environ", {"AI_PROVIDER": "gemini", "GEMINI_API_KEY": "test-key"}, clear=False):
                with patch.object(ai_svc, "ENV_FILE", Path("/nonexistent/.env")), patch.object(
                    ai_svc, "AI_CONFIG_FILE", Path("/nonexistent/ai_config.json")
                ):
                    with patch.object(
                        real_ai_service,
                        "_call_provider",
                        return_value={
                            "root_cause": "4-bit output truncates MSB carry",
                            "relevant_lines": [4, 7],
                            "simple_explanation": "Widen sum to 5 bits [4:0].",
                            "suggested_fix_summary": "Change output [3:0] sum to output [4:0] sum",
                            "corrected_rtl": fixed_rtl,
                            "corrected_tb": fixed_tb,
                            "why_it_works": "5 bits represent sums up to 30.",
                            "possible_side_effects": "Testbench sum wire widened to [4:0].",
                        },
                    ):
                        diag = backend_test.post(
                            f"/api/projects/{pid}/ai-diagnose",
                            json={"trigger_type": "simulation_mismatch"},
                        ).json()
                        assert diag["status"] == "COMPLETED"
                        sid = diag["session_id"]
                        assert "[4:0] sum" in diag["corrected_rtl"]

            # Step 4: Accept correction -> backs up original, updates code, auto re-verifies with real iverilog+vvp -> PASS
            acc = backend_test.post(
                f"/api/projects/{pid}/ai-accept",
                json={
                    "session_id": sid,
                    "corrected_rtl": fixed_rtl,
                    "corrected_tb": fixed_tb,
                    "verify_after_apply": True,
                },
            )
            assert acc.status_code == 200
            acc_data = acc.json()
            assert acc_data["reverification"]["verification"]["status"] == "PASS"
            sources = [v["source"] for v in acc_data["versions"]]
            assert "backup_before_ai" in sources
            assert "ai_accepted" in sources

            # Step 5: Undo restores pre-fix RTL
            undo_res = backend_test.post(f"/api/projects/{pid}/versions/undo").json()
            assert "output wire [3:0] sum" in undo_res["project"]["rtl_code"]

            # Step 6: Reject endpoint updates decision
            rej = backend_test.post(f"/api/projects/{pid}/ai-reject", json={"session_id": sid}).json()
            assert rej["rejected"] is True
        finally:
            backend_test.delete(f"/api/projects/{pid}")


def test_universal_agent_four_scenarios_multimodule_and_chat():
    """Tests all 4 required Universal AI Agent workflows + multi-module RTL + chat + retry limit:
    1. Syntax-error Verilog repaired & verified automatically.
    2. Functional-error non-adder RTL (signed ALU / FSM-like subtractor bug) repaired across multi-attempt loop.
    3. Multi-module Verilog design verified to PASS by real iverilog + vvp.
    4. Unfixable / ambiguous design reports honest `Needs User Input` / `Failed` without faking PASS.
    """
    import backend.ai_service as ai_svc
    from backend.main import universal_agent

    agent_client_test = TestClient(agent_app)
    backend_test = TestClient(backend_app)
    tok = get_or_create_agent_token()

    def _call_agent(method: str, path: str, json_body=None, timeout=30.0):
        resp = agent_client_test.request(method, path, headers={"X-Agent-Token": tok}, json=json_body)
        if resp.status_code >= 400:
            raise RuntimeError(resp.json().get("detail", resp.text))
        return resp.json()

    with patch("backend.main.agent_client._request", side_effect=_call_agent), patch(
        "backend.main.agent_client.check_health",
        return_value={"connected": True, "status": "ok"},
    ), patch.dict("os.environ", {"AI_PROVIDER": "gemini", "GEMINI_API_KEY": "test-key"}, clear=False), patch.object(
        ai_svc, "ENV_FILE", Path("/nonexistent/.env")
    ), patch.object(
        ai_svc, "AI_CONFIG_FILE", Path("/nonexistent/ai_config.json")
    ):
        # 1. SYNTAX ERROR EXAMPLE -> fixed by autonomous loop & verified by real iverilog + vvp
        syntax_rtl = "module inv_gate(input wire a, output wire y);\n  assign y = ~a\nendmodule\n"  # missing semicolon
        syntax_fixed = "module inv_gate(input wire a, output wire y);\n  assign y = ~a;\nendmodule\n"
        syntax_tb = (
            "`timescale 1ns/1ps\nmodule inv_tb;\n  reg a; wire y; integer err=0;\n"
            "  inv_gate dut(.a(a), .y(y));\n"
            "  initial begin\n"
            "    a=0; #5; if (y!==1'b1) err=err+1; else $display(\"PASS: a=0 y=1\");\n"
            "    a=1; #5; if (y!==1'b0) err=err+1; else $display(\"PASS: a=1 y=0\");\n"
            "    if (err==0) $display(\"VERIFICATION: PASS (2/2)\"); else $display(\"VERIFICATION: FAIL\");\n"
            "    $finish;\n  end\nendmodule\n"
        )
        p1 = backend_test.post(
            "/api/projects",
            json={
                "name": "Syntax Error Inverter",
                "rtl_filename": "inv_gate.v",
                "rtl_code": syntax_rtl,
                "tb_filename": "inv_tb.v",
                "tb_code": syntax_tb,
            },
        ).json()
        pid1 = p1["id"]
        try:
            with patch.object(
                universal_agent,
                "_call_llm_json",
                return_value={
                    "bug_location": "rtl",
                    "action": "modify_code",
                    "root_cause": "Missing semicolon at end of continuous assignment on line 2.",
                    "simple_explanation": "Add `;` after `assign y = ~a`.",
                    "suggested_fix_summary": "Terminate assignment with semicolon",
                    "relevant_lines": [2],
                    "rtl_updates": {"inv_gate.v": syntax_fixed},
                    "tb_update": None,
                    "why_it_works": "Verilog continuous assignments require a trailing semicolon.",
                    "possible_side_effects": "None.",
                },
            ):
                r1 = backend_test.post(
                    f"/api/projects/{pid1}/agent/run",
                    json={"mode": "autonomous", "max_retries": 3, "wait": True},
                ).json()
                assert r1["status"] == "Verified"
                assert r1["verification"]["compilation"] == "PASS"
                assert r1["verification"]["simulation"] == "PASS"
                assert r1["verification"]["passed_count"] >= 2
                assert r1["verification"]["failed_count"] == 0
                assert r1["attempts_used"] == 1
                assert any(tc["tool"] == "run_iverilog_compile" for tc in r1["tool_calls"])
                assert any(tc["tool"] == "run_vvp_simulation" for tc in r1["tool_calls"])

                # Apply & Undo preserves recoverability
                applied = backend_test.post(f"/api/projects/{pid1}/agent/runs/{r1['id']}/apply", json={"verify_after": True}).json()
                assert applied["verification"]["verification_label"] == "VERIFIED"
                undone = backend_test.post(f"/api/projects/{pid1}/versions/undo").json()
                assert "assign y = ~a\n" in undone["project"]["rtl_code"]

                # Interactive chat using the same single agent
                with patch.object(
                    universal_agent,
                    "_call_llm_json",
                    return_value={"answer": "`inv_gate` implements combinatorial bitwise inversion y = ~a.", "proposed_rtl": None, "proposed_tb": None},
                ):
                    chat_res = backend_test.post(
                        f"/api/projects/{pid1}/agent/chat",
                        json={"message": "What does this module do?"},
                    ).json()
                    assert chat_res["status"] == "COMPLETED"
                    assert "inversion" in chat_res["reply"]["content"]
        finally:
            backend_test.delete(f"/api/projects/{pid1}")

        # 2. FUNCTIONAL ERROR WITH MULTI-ATTEMPT AUTONOMOUS RETRY + MULTI-MODULE VERILOG
        sub_mod_bug = "module alu_core(input [3:0] a, b, input op_sub, output [3:0] y);\n  assign y = a + b;\nendmodule\n"
        sub_mod_partial = "module alu_core(input [3:0] a, b, input op_sub, output [3:0] y);\n  assign y = op_sub ? (b - a) : (a + b);\nendmodule\n"
        sub_mod_fixed = "module alu_core(input [3:0] a, b, input op_sub, output [3:0] y);\n  assign y = op_sub ? (a - b) : (a + b);\nendmodule\n"
        top_mod_code = (
            "module top_alu(input [3:0] a, b, input op_sub, output [3:0] y);\n"
            "  alu_core u_core(.a(a), .b(b), .op_sub(op_sub), .y(y));\n"
            "endmodule\n"
        )
        alu_tb = (
            "`timescale 1ns/1ps\nmodule top_alu_tb;\n  reg [3:0] a, b; reg op_sub; wire [3:0] y; integer err=0;\n"
            "  top_alu dut(.a(a), .b(b), .op_sub(op_sub), .y(y));\n"
            "  initial begin\n"
            "    a=4'd7; b=4'd2; op_sub=1'b0; #5;\n"
            "    if (y !== 4'd9) begin $display(\"FAIL: add\"); err=err+1; end else $display(\"PASS: 7+2=9\");\n"
            "    a=4'd7; b=4'd2; op_sub=1'b1; #5;\n"
            "    if (y !== 4'd5) begin $display(\"FAIL: sub expected 5 got %0d\", y); err=err+1; end else $display(\"PASS: 7-2=5\");\n"
            "    if (err==0) $display(\"VERIFICATION: PASS (2/2)\"); else $display(\"VERIFICATION: FAIL\");\n"
            "    $finish;\n  end\nendmodule\n"
        )
        p2 = backend_test.post(
            "/api/projects",
            json={
                "name": "Multi-Module Functional ALU",
                "rtl_filename": "top_alu.v",
                "rtl_code": top_mod_code,
                "extra_files": [{"filename": "alu_core.v", "code": sub_mod_bug, "role": "rtl"}],
                "tb_filename": "top_alu_tb.v",
                "tb_code": alu_tb,
                "top_module": "top_alu",
                "design_requirements": "When op_sub=1 output a - b; otherwise output a + b.",
                "expected_output": "7+2=9, 7-2=5",
            },
        ).json()
        pid2 = p2["id"]
        try:
            assert "alu_core" in p2["discovered_modules"] and "top_alu" in p2["discovered_modules"]
            # Attempt 1 produces wrong operand order (b - a), real vvp catches failure -> Attempt 2 fixes (a - b) -> VERIFIED!
            llm_responses = [
                {
                    "bug_location": "rtl",
                    "action": "modify_code",
                    "root_cause": "alu_core ignores op_sub.",
                    "simple_explanation": "Handle op_sub.",
                    "suggested_fix_summary": "Add op_sub mux (b - a)",
                    "relevant_lines": [2],
                    "rtl_updates": {"alu_core.v": sub_mod_partial},
                    "tb_update": None,
                    "why_it_works": "Branch on op_sub.",
                    "possible_side_effects": "None.",
                },
                {
                    "bug_location": "rtl",
                    "action": "modify_code",
                    "root_cause": "Subtraction operands reversed (b - a instead of a - b).",
                    "simple_explanation": "Swap subtraction to a - b.",
                    "suggested_fix_summary": "Use a - b when op_sub=1",
                    "relevant_lines": [2],
                    "rtl_updates": {"alu_core.v": sub_mod_fixed},
                    "tb_update": None,
                    "why_it_works": "Matches a - b specification.",
                    "possible_side_effects": "None.",
                },
            ]
            with patch.object(universal_agent, "_call_llm_json", side_effect=llm_responses):
                r2 = backend_test.post(
                    f"/api/projects/{pid2}/agent/run",
                    json={"mode": "autonomous", "max_retries": 5, "wait": True},
                ).json()
                assert r2["status"] == "Verified"
                assert r2["attempts_used"] == 2
                assert r2["verification"]["verification"] == "VERIFIED"
                assert r2["verification"]["passed_count"] >= 2
                assert r2["final_report"]["vivado_ready"] is True
        finally:
            backend_test.delete(f"/api/projects/{pid2}")

        # 4. DESIGN THAT CANNOT BE CORRECTED AUTOMATICALLY -> HONEST `Needs User Input` + RETRY LIMIT `Failed`
        ambig_rtl = "module mystery_block(input [3:0] x, output [3:0] y);\n  assign y = x;\nendmodule\n"
        ambig_tb = (
            "`timescale 1ns/1ps\nmodule mystery_tb;\n  reg [3:0] x; wire [3:0] y;\n"
            "  mystery_block dut(.x(x), .y(y));\n"
            "  initial begin x=4'd3; #5; if (y !== 4'd0) $display(\"FAIL: mismatch\"); $finish; end\nendmodule\n"
        )
        p3 = backend_test.post(
            "/api/projects",
            json={
                "name": "Ambiguous Unspecified Block",
                "rtl_filename": "mystery_block.v",
                "rtl_code": ambig_rtl,
                "tb_filename": "mystery_tb.v",
                "tb_code": ambig_tb,
            },
        ).json()
        pid3 = p3["id"]
        try:
            with patch.object(
                universal_agent,
                "_call_llm_json",
                return_value={
                    "bug_location": "requirements_needed",
                    "action": "request_user_input",
                    "root_cause": "Design requirements do not specify the intended transform for `mystery_block`.",
                    "simple_explanation": "More specification is needed to know what `y` should equal.",
                    "suggested_fix_summary": "",
                    "relevant_lines": [1, 2],
                    "rtl_updates": {},
                    "tb_update": None,
                    "why_it_works": "",
                    "possible_side_effects": "",
                    "question_for_user": "Please specify the expected relationship between input `x` and output `y`.",
                },
            ):
                r3 = backend_test.post(
                    f"/api/projects/{pid3}/agent/run",
                    json={"mode": "autonomous", "max_retries": 3, "wait": True},
                ).json()
                assert r3["status"] == "Needs User Input"
                assert "specify" in r3["final_report"]["question_for_user"].lower()
                assert r3["verification"]["verification"] == "FAILED"

            # And when LLM keeps trying ineffective fixes past max_retries=2, hits retry limit & reports Failed honestly
            with patch.object(
                universal_agent,
                "_call_llm_json",
                return_value={
                    "bug_location": "rtl",
                    "action": "modify_code",
                    "root_cause": "Trying x ^ 4'h1",
                    "simple_explanation": "Ineffective change.",
                    "suggested_fix_summary": "Still won't match for all cases",
                    "relevant_lines": [2],
                    "rtl_updates": {"mystery_block.v": "module mystery_block(input [3:0] x, output [3:0] y);\n  assign y = x ^ 4'd1;\nendmodule\n"},
                    "tb_update": None,
                    "why_it_works": "",
                    "possible_side_effects": "",
                },
            ):
                r4 = backend_test.post(
                    f"/api/projects/{pid3}/agent/run",
                    json={"mode": "autonomous", "max_retries": 2, "wait": True},
                ).json()
                assert r4["status"] == "Failed"
                assert r4["attempts_used"] == 2
                assert r4["verification"]["verification"] == "FAILED"
        finally:
            backend_test.delete(f"/api/projects/{pid3}")


def test_prompt_to_rtl_auto_ai_env_priority_and_custom_board_flow():
    """Verify:
    - Auto-detection of backend env API keys + removed warning banner + `/api/settings/ai/test`
    - Mode B Prompt-to-RTL generating synthesizable 8-bit signed multiplier + verified via real iverilog/vvp
    - Custom saved FPGA board persisting + auto XDC generation without inventing pins
    - Single-agent Vivado error diagnosis endpoint
    """
    import backend.ai_service as ai_svc
    from backend.main import db, universal_agent

    agent_client_test = TestClient(agent_app)
    backend_test = TestClient(backend_app)
    tok = get_or_create_agent_token()

    def _call_agent(method: str, path: str, json_body=None, timeout=30.0):
        resp = agent_client_test.request(method, path, headers={"X-Agent-Token": tok}, json=json_body)
        if resp.status_code >= 400:
            raise RuntimeError(resp.json().get("detail", resp.text))
        return resp.json()

    # 1. Verify warning banner string removed even when disconnected, and env key takes priority
    with patch.dict("os.environ", {"AI_PROVIDER": "", "GEMINI_API_KEY": "", "OPENAI_API_KEY": ""}, clear=False):
        with patch.object(ai_svc, "ENV_FILE", Path("/nonexistent/.env")), patch.object(
            ai_svc, "AI_CONFIG_FILE", Path("/nonexistent/ai_config.json")
        ):
            st = backend_test.get("/api/settings/ai").json()
            assert st["connected"] is False
            assert "Real AI API is not configured" not in st["message"]

    with patch.dict("os.environ", {"GEMINI_API_KEY": "env-priority-key"}, clear=False):
        with patch.object(ai_svc, "ENV_FILE", Path("/nonexistent/.env")), patch.object(
            ai_svc, "AI_CONFIG_FILE", Path("/nonexistent/ai_config.json")
        ):
            st_env = backend_test.get("/api/settings/ai").json()
            assert st_env["connected"] is True
            assert st_env["provider"] == "gemini"
            assert st_env["source"] == "environment"

    # 2. Prompt-to-RTL -> real iverilog + vvp verification -> Custom Board + Auto-XDC -> FPGA AI diagnosis
    mul_rtl = (
        "module signed_mult8(\n"
        "    input  wire signed [7:0] a,\n"
        "    input  wire signed [7:0] b,\n"
        "    output wire signed [15:0] p\n"
        ");\n"
        "    assign p = a * b;\n"
        "endmodule\n"
    )
    mul_tb = (
        "`timescale 1ns/1ps\n"
        "module signed_mult8_tb;\n"
        "    reg signed [7:0] a, b; wire signed [15:0] p; integer err=0;\n"
        "    signed_mult8 dut(.a(a), .b(b), .p(p));\n"
        "    initial begin\n"
        "        a = 8'sd12; b = 8'sd10; #5; if (p !== 16'sd120) err=err+1; else $display(\"PASS: +12 * +10 = %0d\", p);\n"
        "        a = -8'sd12; b = 8'sd10; #5; if (p !== -16'sd120) err=err+1; else $display(\"PASS: -12 * +10 = %0d\", p);\n"
        "        a = 8'sd0; b = -8'sd128; #5; if (p !== 16'sd0) err=err+1; else $display(\"PASS: 0 * -128 = %0d\", p);\n"
        "        a = -8'sd128; b = -8'sd128; #5; if (p !== 16'sd16384) err=err+1; else $display(\"PASS: -128 * -128 = %0d\", p);\n"
        "        if (err == 0) $display(\"VERIFICATION: PASS (4/4)\"); else $display(\"VERIFICATION: FAIL\");\n"
        "        $finish;\n"
        "    end\n"
        "endmodule\n"
    )

    with patch("backend.main.agent_client._request", side_effect=_call_agent), patch(
        "backend.main.agent_client.check_health",
        return_value={"connected": True, "status": "ok"},
    ), patch.dict("os.environ", {"AI_PROVIDER": "gemini", "GEMINI_API_KEY": "test-key"}, clear=False), patch.object(
        ai_svc, "ENV_FILE", Path("/nonexistent/.env")
    ), patch.object(
        ai_svc, "AI_CONFIG_FILE", Path("/nonexistent/ai_config.json")
    ):
        proj = backend_test.post(
            "/api/projects",
            json={"name": "Signed Mult Prompt Studio", "rtl_filename": "draft.v", "rtl_code": "", "tb_code": ""},
        ).json()
        pid = proj["id"]
        board_key = None
        try:
            with patch.object(
                universal_agent,
                "_call_llm_json",
                return_value={
                    "top_module": "signed_mult8",
                    "rtl_filename": "signed_mult8.v",
                    "rtl_code": mul_rtl,
                    "tb_filename": "signed_mult8_tb.v",
                    "tb_code": mul_tb,
                    "design_requirements": "8-bit signed combinational multiplier",
                    "expected_output": "120, -120, 0, 16384",
                    "summary": "Generated synthesizable signed 8x8 multiplier and boundary testbench.",
                },
            ):
                gen = backend_test.post(
                    f"/api/projects/{pid}/agent/generate-rtl",
                    json={
                        "prompt": "Create an 8-bit signed multiplier with positive, negative, zero, and boundary cases.",
                        "run_auto_debug": True,
                        "max_retries": 5,
                    },
                ).json()
                assert gen["status"] == "COMPLETED"
                assert gen["project"]["top_module"] == "signed_mult8"
                assert gen["run"]["status"] == "Verified"
                assert gen["run"]["verification"]["passed_count"] >= 4

            # Save a custom FPGA board and generate XDC using its pin pools
            cb = backend_test.post(
                "/api/boards/custom",
                json={
                    "name": "Pytest Custom Board",
                    "part": "xc7a35tcpg236-1",
                    "default_clock_pin": "W5",
                    "default_clock_mhz": 100.0,
                    "default_iostandard": "LVCMOS33",
                    "input_pins": [f"A{i}" for i in range(1, 17)],
                    "output_pins": [f"B{i}" for i in range(1, 17)],
                },
            )
            assert cb.status_code == 200
            board_key = cb.json()["board"]["board_key"]

            boards_list = backend_test.get("/api/boards").json()["boards"]
            assert any(b["key"] == board_key for b in boards_list)

            xdc_res = backend_test.post(
                f"/api/projects/{pid}/fpga/auto-xdc",
                json={"board_key": board_key, "top_module": "signed_mult8"},
            ).json()
            assert xdc_res["validation"]["is_valid"] is True
            assert len(xdc_res["ports"]) == 32

            # Seed an FPGA failure run and verify Single Agent Vivado diagnosis
            saved_fpga = db.record_fpga_run(
                pid,
                {
                    "board_key": board_key,
                    "part_name": "xc7a35tcpg236-1",
                    "top_module": "signed_mult8",
                    "run_mode": "full_bitstream",
                    "success": False,
                    "stage_reached": "TIMING_ANALYSIS",
                    "errors": ["[Timing 38-282] Timing requirements not met (WNS = -0.450 ns)."],
                    "timing": {"wns_ns": -0.45, "tns_ns": -1.2, "timing_met": False},
                },
            )
            with patch.object(
                universal_agent,
                "_call_llm_json",
                return_value={
                    "issue_category": "timing_failure",
                    "root_cause": "Combinational multiplier path violates 100 MHz clock constraint.",
                    "explanation": "Add pipeline registers or adjust clock period constraint.",
                    "proposed_rtl": None,
                    "proposed_xdc": None,
                    "recommended_steps": ["Pipeline multiplier output stage"],
                },
            ):
                fdiag = backend_test.post(
                    f"/api/projects/{pid}/fpga/ai-diagnose",
                    json={"fpga_run_id": saved_fpga["id"]},
                ).json()
                assert fdiag["status"] == "COMPLETED"
                assert fdiag["issue_category"] == "timing_failure"
        finally:
            if board_key:
                backend_test.delete(f"/api/boards/custom/{board_key}")
            backend_test.delete(f"/api/projects/{pid}")


def test_onedrive_fpga_workspace_fallback_locked_dir_and_project_title(tmp_path):
    """Verify OneDrive projects avoid OneDrive Vivado file locks (`[Project 1-161]`) and honor user project titles."""
    import agent.config as cfg
    from src.vivado_runner import _safe_prepare_project_dir

    # 1. Workspace under OneDrive automatically moves FPGA build artifacts to %LOCALAPPDATA%
    with patch.object(cfg, "PROJECT_ROOT", Path(r"C:\Users\Test\OneDrive\Desktop\AI_VLSI_LAB")), patch.dict(
        "os.environ", {"VLSI_FPGA_WORKSPACE": ""}, clear=False
    ):
        resolved = cfg._resolve_fpga_workspace()
        assert "onedrive" not in str(resolved).lower()
        assert "AI_VLSI_LAB_fpga_output" in str(resolved)

    # 2. Locked existing Vivado project dir safely rotates to an unlocked subdir keeping exact project name
    vp = tmp_path / "vivado_project"
    locked = vp / "My_Custom_MAC"
    locked.mkdir(parents=True)
    with patch("src.vivado_runner.shutil.rmtree", side_effect=PermissionError("locked by OneDrive")):
        alt = _safe_prepare_project_dir(vp, "My_Custom_MAC")
        assert alt.name == "My_Custom_MAC"
        assert "_run_" in str(alt.parent)

    # 3. `project_name` passed in `/api/projects/{id}/fpga/run` updates title & calls agent with exact title
    backend_test = TestClient(backend_app)
    proj = backend_test.post(
        "/api/projects",
        json={"name": "Draft Title", "rtl_filename": "fa.v", "rtl_code": "module fa(input a,b,output y); assign y=a^b; endmodule", "tb_code": ""},
    ).json()
    pid = proj["id"]
    try:
        with patch("backend.main.agent_client.run_vivado", return_value={"success": True, "stage_reached": "RTL_ELABORATION", "stages": [], "return_code": 0}) as rv:
            res = backend_test.post(
                f"/api/projects/{pid}/fpga/run",
                json={"board_key": "zedboard", "part_name": "xc7z020clg484-1", "top_module": "fa", "run_mode": "project_only", "project_name": "Custom_Title_Demo"},
            )
            assert res.status_code == 200
            assert rv.call_args.kwargs["project_name"] == "Custom_Title_Demo"
            assert backend_test.get(f"/api/projects/{pid}").json()["project"]["name"] == "Custom_Title_Demo"
    finally:
        backend_test.delete(f"/api/projects/{pid}")
