"""Tests for the optional Xilinx Vivado FPGA Implementation module."""

from pathlib import Path

from src.fpga_boards import get_board_map, validate_fpga_part
from src.fpga_debugger import diagnose_vivado_run
from src.fpga_models import ImplementationStage, StageStatus, TimingMetrics, VivadoRunResult
from src.samples import get_sample_map
from src.vivado_reports import (
    explain_implementation_results_for_beginners,
    parse_power_report,
    parse_timing_report,
    parse_utilization_report,
)
from src.vivado_runner import (
    detect_vivado_toolchain,
    generate_vivado_flow_tcl,
    prepare_vivado_workspace,
    program_fpga_device,
)
from src.xdc_manager import (
    auto_assign_board_pins,
    detect_clock_ports,
    extract_module_names,
    extract_rtl_ports,
    flatten_scalar_ports,
    generate_starter_xdc,
    validate_xdc,
)


def test_board_catalog_and_part_validation():
    boards = get_board_map()
    assert "basys3" in boards
    assert boards["basys3"].part == "xc7a35tcpg236-1"
    assert validate_fpga_part("") is not None
    assert validate_fpga_part("bad part!") is not None
    assert validate_fpga_part("xc7a35tcpg236-1") is None


def test_port_extraction_and_xdc_never_invents_pins():
    samples = get_sample_map()
    fa = samples["full_adder"]
    assert extract_module_names(fa.rtl_code) == ["full_adder"]
    ports = extract_rtl_ports(fa.rtl_code, top_module="full_adder")
    assert [p.name for p in ports] == ["a", "b", "cin", "sum", "cout"]

    basys3 = get_board_map()["basys3"]
    # Without pin assignments, starter XDC must mark TODO and NOT invent pins
    incomplete_xdc = generate_starter_xdc(ports, basys3, pin_assignments={})
    assert "TODO_UNASSIGNED_PIN" in incomplete_xdc
    val_incomplete = validate_xdc(incomplete_xdc, ports)
    assert val_incomplete.is_valid is False
    assert val_incomplete.has_incomplete_pins is True
    assert len(val_incomplete.missing_pin_ports) == 5

    # With complete valid pins, XDC validation must pass
    complete_pins = {"a": "V17", "b": "V16", "cin": "W16", "sum": "U16", "cout": "E19"}
    complete_xdc = generate_starter_xdc(ports, basys3, pin_assignments=complete_pins)
    val_complete = validate_xdc(complete_xdc, ports)
    assert val_complete.is_valid is True
    assert val_complete.has_incomplete_pins is False


def test_vector_port_expansion_and_clock_constraint_validation():
    counter = get_sample_map()["counter_4bit"]
    ports = extract_rtl_ports(counter.rtl_code, top_module="counter_4bit")
    scalars = [name for name, _ in flatten_scalar_ports(ports)]
    assert scalars == ["clk", "rst", "en", "count[3]", "count[2]", "count[1]", "count[0]"]
    assert detect_clock_ports(ports) == ["clk"]

    # Provide pins without create_clock -> validation must warn missing clock constraint
    xdc_no_clk = "\n".join(
        f"set_property -dict {{ PACKAGE_PIN A{idx} IOSTANDARD LVCMOS33 }} [get_ports {{ {name} }}];"
        for idx, name in enumerate(scalars)
    )
    val = validate_xdc(xdc_no_clk, ports)
    assert val.is_valid is False
    assert val.has_clock_constraint is False


def test_xdc_blocks_dangerous_tcl_commands():
    fa = get_sample_map()["full_adder"]
    ports = extract_rtl_ports(fa.rtl_code, "full_adder")
    evil_xdc = "exec cmd /c calc.exe\n"
    val = validate_xdc(evil_xdc, ports)
    assert val.safety_blocked is True
    assert val.is_valid is False


def test_prepare_vivado_workspace_creates_expected_structure(tmp_path):
    fa = get_sample_map()["full_adder"]
    ports = extract_rtl_ports(fa.rtl_code, "full_adder")
    basys3 = get_board_map()["basys3"]
    xdc = generate_starter_xdc(ports, basys3, {"a": "V17", "b": "V16", "cin": "W16", "sum": "U16", "cout": "E19"})

    dirs, rtl_paths, xdc_path, tcl_path = prepare_vivado_workspace(
        rtl_sources=[(fa.rtl_filename, fa.rtl_code)],
        xdc_text=xdc,
        project_name="fa_fpga",
        part_name=basys3.part,
        top_module="full_adder",
        run_mode="full_bitstream",
        base_dir=tmp_path / "fpga_output",
    )

    for folder_key in ("vivado_project", "constraints", "scripts", "logs", "reports", "bitstream"):
        assert dirs[folder_key].is_dir()
    assert rtl_paths[0].is_file()
    assert xdc_path.is_file()
    tcl_text = tcl_path.read_text(encoding="utf-8")
    assert "create_project -force" in tcl_text
    assert "synth_design -rtl" in tcl_text
    assert "write_bitstream -force" in tcl_text


def test_report_parsers_extract_utilization_timing_and_power():
    util_sample = """
| Site Type                | Used | Fixed | Available | Util% |
+--------------------------+------+-------+-----------+-------+
| Slice LUTs*              |   12 |     0 |     20800 |  0.06 |
| Slice Registers          |    4 |     0 |     41600 |  0.01 |
| Block RAM Tile           |    0 |     0 |        50 |  0.00 |
| DSPs                     |    0 |     0 |        90 |  0.00 |
| Bonded IOB               |    7 |     0 |       106 |  6.60 |
"""
    util = parse_utilization_report(util_sample)
    assert util is not None
    assert util.lut_used == 12
    assert util.lut_avail == 20800
    assert util.ff_used == 4
    assert util.io_used == 7

    timing_sample = """
Design Timing Summary
---------------------
    WNS(ns)      TNS(ns)  TNS Failing Endpoints  TNS Total Endpoints      WHS(ns)      THS(ns)
    -------      -------  ---------------------  -------------------      -------      -------
      4.125        0.000                      0                   12        0.210        0.000

All user specified timing constraints are met.
Slack (MET) :             4.125ns
Source:                   count_reg[0]/C
Destination:              count_reg[3]/D
"""
    timing = parse_timing_report(timing_sample)
    assert timing is not None
    assert timing.wns_ns == 4.125
    assert timing.timing_met is True
    assert "Source:" in timing.critical_path_summary

    power_sample = """
| Total On-Chip Power (W)  | 0.072 |
| Dynamic (W)              | 0.004 |
| Device Static (W)        | 0.068 |
"""
    power = parse_power_report(power_sample)
    assert power.available is True
    assert power.total_on_chip_w == 0.072

    notes = explain_implementation_results_for_beginners(util, timing, power)
    assert len(notes) >= 3


def test_vivado_error_diagnosis_and_programming_requires_confirmation(tmp_path):
    run_res = VivadoRunResult(
        success=False,
        stage_reached="BITSTREAM",
        stages=[ImplementationStage(key="BITSTREAM", label="8. Bitstream", status=StageStatus.FAIL)],
        return_code=1,
        errors=[
            "ERROR: [Synth 8-439] module 'wrong_top' not found",
            "ERROR: [DRC UCIO-1] Unconstrained Logical Port: 2 out of 5 logical ports have no user assigned specific location constraint (LOC).",
        ],
        timing=TimingMetrics(wns_ns=-0.45, timing_met=False),
    )
    diag = diagnose_vivado_run(run_res, rtl_code="module full_adder; initial $display(\"hi\"); endmodule", top_module="wrong_top")
    cats = {f.category for f in diag.findings}
    assert "Top Module Mismatch" in cats
    assert "Missing Pin / I/O Constraints" in cats
    assert "Timing Violation" in cats
    assert diag.recommended_rtl is not None
    assert "$display" not in diag.recommended_rtl

    # Programming must refuse if confirmed=False
    fake_bit = tmp_path / "dummy.bit"
    fake_bit.write_bytes(b"1234")
    prog = program_fpga_device(fake_bit, confirmed=False)
    assert prog.programmed is False
    assert prog.success is False


def test_vivado_toolchain_detection():
    status = detect_vivado_toolchain(query_version=False)
    # On this system D:\Xilinx\Vivado\2018.2 is installed
    assert status.available is True
    assert status.vivado_path and Path(status.vivado_path).is_file()


def test_zedboard_auto_pin_assignment_and_xdc_generation():
    samples = get_sample_map()
    zed = get_board_map()["zedboard"]
    custom = get_board_map()["custom_board"]

    # Combinational design (full_adder)
    fa = samples["full_adder"]
    fa_ports = extract_rtl_ports(fa.rtl_code, "full_adder")
    pins, stds, labels = auto_assign_board_pins(fa_ports, zed)
    assert pins == {"a": "F22", "b": "G22", "cin": "H22", "sum": "T22", "cout": "T21"}
    assert stds["a"] == "LVCMOS18"
    assert stds["sum"] == "LVCMOS33"
    xdc_fa = generate_starter_xdc(fa_ports, zed, pins, pin_iostandards=stds, pin_labels=labels)
    assert validate_xdc(xdc_fa, fa_ports).is_valid is True

    # Clocked sequential design (counter_4bit)
    cnt = samples["counter_4bit"]
    cnt_ports = extract_rtl_ports(cnt.rtl_code, "counter_4bit")
    c_pins, c_stds, c_labels = auto_assign_board_pins(cnt_ports, zed)
    assert c_pins["clk"] == "Y9"
    assert c_stds["clk"] == "LVCMOS33"
    assert c_pins["rst"] == "P16"
    assert c_stds["rst"] == "LVCMOS18"
    xdc_cnt = generate_starter_xdc(cnt_ports, zed, c_pins, pin_iostandards=c_stds, pin_labels=c_labels)
    assert "create_clock" in xdc_cnt
    assert validate_xdc(xdc_cnt, cnt_ports).is_valid is True

    # Unknown/custom boards must never invent pins
    u_pins, _, _ = auto_assign_board_pins(fa_ports, custom)
    assert u_pins == {}


def test_parameterized_mac_unit_port_extraction():
    mac_rtl = (
        "module mac_unit #(\n"
        "  parameter DATA_WIDTH = 8,\n"
        "  parameter ACC_WIDTH = 20\n"
        ")(\n"
        "  input wire clk,\n"
        "  input wire rst_n,\n"
        "  input wire signed [DATA_WIDTH-1:0] a,\n"
        "  input wire signed [DATA_WIDTH-1:0] b,\n"
        "  output reg signed [ACC_WIDTH-1:0] acc\n"
        ");\n"
        "  always @(posedge clk) acc <= acc + a * b;\n"
        "endmodule\n"
    )
    ports = extract_rtl_ports(mac_rtl, "mac_unit")
    widths = {p.name: p.width for p in ports}
    assert widths == {"clk": 1, "rst_n": 1, "a": 8, "b": 8, "acc": 20}

    # Verify ZedBoard maps wide 8-bit adder + carry buses without missing pins
    wide_adder = "module add8(input [7:0] a, b, output [7:0] sum, carry); assign sum = a + b; assign carry = 8'd0; endmodule\n"
    w_ports = extract_rtl_ports(wide_adder, "add8")
    zed = get_board_map()["zedboard"]
    wpins, wstds, wlbls = auto_assign_board_pins(w_ports, zed)
    wxdc = generate_starter_xdc(w_ports, zed, wpins, pin_iostandards=wstds, pin_labels=wlbls)
    wval = validate_xdc(wxdc, w_ports)
    assert wval.is_valid is True
    assert wval.missing_pin_ports == []


def test_vivado_source_classification_sim_tcl_and_tb_validation(tmp_path):
    from backend.hdl_analyzer import validate_testbench_against_rtl
    from src.vivado_runner import generate_vivado_sim_tcl, prepare_vivado_workspace

    rtl_files = [
        (
            "top_alu.v",
            "module top_alu #(parameter W=4)(input [W-1:0] a, b, output [W:0] sum);\n  sub_add #(.W(W)) u0(.a(a), .b(b), .y(sum));\nendmodule\n",
        ),
        (
            "sub_add.v",
            "module sub_add #(parameter W=4)(input [W-1:0] a, b, output [W:0] y);\n  assign y = a + b;\nendmodule\n",
        ),
    ]
    tb_good = (
        "module top_alu_tb;\n"
        "  reg [3:0] a, b; wire [4:0] sum; integer p=0, f=0;\n"
        "  top_alu dut(.a(a), .b(b), .sum(sum));\n"
        "  initial begin\n"
        "    a=4'd9; b=4'd7; #5; if (sum===5'd16) begin $display(\"PASS: 9+7=16\"); p=p+1; end else begin $display(\"FAIL\"); f=f+1; end\n"
        "    if (f==0) $display(\"VERIFICATION: PASS (1/1 passed)\"); $finish;\n"
        "  end\n"
        "endmodule\n"
    )
    tb_bad_ports = "module top_alu_tb;\n  top_alu dut(.wrong_port(1'b0));\nendmodule\n"

    val_ok = validate_testbench_against_rtl(rtl_files, "top_alu_tb.v", tb_good, dut_top_module="top_alu")
    assert val_ok["valid"] is True
    assert val_ok["sim_top_module"] == "top_alu_tb"
    assert val_ok["detected_params"][0]["name"] == "W"

    val_bad = validate_testbench_against_rtl(rtl_files, "top_alu_tb.v", tb_bad_ports, dut_top_module="top_alu", sim_top_module="top_alu")
    assert val_bad["valid"] is False
    assert any("non-existent DUT port" in e for e in val_bad["errors"])
    assert any("synthesis RTL module" in e for e in val_bad["errors"])
    assert any("$finish" in e for e in val_bad["errors"])

    # Verify separated folder tree: src/, sim/, constraints/, project/ & Tcl fileset classification
    dirs, rtl_paths, xdc_path, tcl_path = prepare_vivado_workspace(
        rtl_sources=rtl_files,
        xdc_text="# empty xdc\n",
        project_name="alu_vivado_test",
        part_name="xc7a35tcpg236-1",
        top_module="top_alu",
        run_mode="project_only",
        base_dir=tmp_path / "fpga_output",
        sim_sources=[("top_alu_tb.v", tb_good)],
        sim_top_module="top_alu_tb",
    )
    assert (dirs["_active_src_dir"] / "top_alu.v").is_file()
    assert (dirs["_active_src_dir"] / "sub_add.v").is_file()
    assert not (dirs["_active_src_dir"] / "top_alu_tb.v").exists()
    assert (dirs["_active_sim_dir"] / "top_alu_tb.v").is_file()
    assert (dirs["_active_cstr_dir"] / "top_alu.xdc").is_file()

    sim_tcl = generate_vivado_sim_tcl(
        project_name="alu_vivado_test",
        part_name="xc7a35tcpg236-1",
        top_module="top_alu",
        sim_top_module="top_alu_tb",
        rtl_files=rtl_paths,
        sim_files=dirs["_active_sim_paths"],
        xdc_file=xdc_path,
        project_dir=dirs["_active_proj_dir"],
    )
    assert "add_files -fileset sources_1 -norecurse" in sim_tcl
    assert "add_files -fileset sim_1 -norecurse" in sim_tcl
    assert "set sim_top {top_alu_tb}" in sim_tcl
    assert "set_property top $sim_top [get_filesets sim_1]" in sim_tcl
    assert "launch_simulation -mode behavioral" in sim_tcl


def test_vivado_simulation_endpoint_self_repair_loop(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    import backend.ai_service as ai_svc
    import backend.main as main_mod
    from backend.main import app, db

    monkeypatch.setattr(ai_svc, "AI_CONFIG_FILE", tmp_path / "ai_config.json")
    monkeypatch.setattr(ai_svc, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("AI_MODEL", "gemini-2.5-flash")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    proj = db.create_project(
        name="VivadoSimRepairTest",
        rtl_filename="mux2.v",
        rtl_code="module mux2(input a, b, sel, output y);\n  assign y = sel ? b : a;\nendmodule\n",
        tb_filename="mux2_tb.v",
        tb_code="module mux2_tb;\n  reg a,b,sel; wire y;\n  mux2 dut(.a(a),.b(b),.sel(sel),.y(y));\n  initial begin a=0;b=1;sel=1;#5; if(y!==1) $display(\"FAIL\"); else $display(\"PASS\"); $display(\"VERIFICATION: PASS (1/1)\"); $finish; end\nendmodule\n",
        top_module="mux2",
    )

    sim_calls = {"n": 0}

    def fake_sim_vivado(**kwargs):
        sim_calls["n"] += 1
        if sim_calls["n"] == 1:
            return {
                "status": "FAIL",
                "success": False,
                "sim_top_module": kwargs["sim_top_module"],
                "passed_count": 0,
                "failed_count": 1,
                "total_cases": 1,
                "console_log": "FAIL: mismatch expected 1 got 0\nVERIFICATION: FAIL",
                "errors": [],
                "project_structure": {"rtl_files": ["mux2.v"], "sim_files": ["mux2_tb.v"]},
            }
        return {
            "status": "PASS",
            "success": True,
            "sim_top_module": kwargs["sim_top_module"],
            "passed_count": 2,
            "failed_count": 0,
            "total_cases": 2,
            "console_log": "PASS: sel=0\nPASS: sel=1\nVERIFICATION: PASS (2/2 passed)",
            "errors": [],
            "project_structure": {"rtl_files": ["mux2.v"], "sim_files": ["mux2_tb.v"]},
        }

    def fake_llm_fix(provider, model_name, cfg, prompt):
        return {
            "bug_location": "rtl",
            "root_cause": "Fixed polarity.",
            "rtl_updates": {"mux2.v": "module mux2(input a, b, sel, output y);\n  assign y = sel ? b : a;\nendmodule\n"},
            "tb_update": None,
            "sim_top_module": "mux2_tb",
        }

    monkeypatch.setattr(main_mod.agent_client, "simulate_vivado", fake_sim_vivado)
    monkeypatch.setattr(main_mod.universal_agent, "_call_llm_json", fake_llm_fix)

    client = TestClient(app)
    resp = client.post(
        f"/api/projects/{proj['id']}/vivado/simulate",
        json={"board_key": "basys3", "max_retries": 5, "wait": True},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "PASS"
    assert data["passed_count"] == 2
    assert data["attempts_used"] == 1
    assert sim_calls["n"] == 2
