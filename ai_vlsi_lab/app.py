"""AI RTL Debugger — Streamlit Web Application.

AI-Based RTL Debugging, Verification, Correction and FPGA Implementation System.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pandas as pd
import streamlit as st

from src.debug_assistant import (
    DebugAssistant,
    RuleBasedDebugBackend,
    build_ai_prompt,
)
from src.fpga_boards import (
    BOARD_IDENTIFICATION_GUIDE,
    get_board_map,
    get_fpga_boards,
    validate_fpga_part,
)
from src.fpga_debugger import diagnose_vivado_run
from src.fpga_models import FPGABoard, StageStatus
from src.models import DebugContext, SampleProject, VerificationStatus
from src.samples import get_sample_map, get_sample_projects
from src.vcd_parser import parse_vcd
from src.verifier import evaluate_verification
from src.verilog_runner import (
    compile_rtl,
    detect_iverilog_toolchain,
    simulate_rtl_and_testbench,
)
from src.vivado_reports import explain_implementation_results_for_beginners
from src.vivado_runner import (
    DEFAULT_FPGA_OUTPUT_DIR,
    detect_hardware_targets,
    detect_vivado_toolchain,
    make_initial_stages,
    prepare_vivado_workspace,
    program_fpga_device,
    run_vivado_flow,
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

st.set_page_config(
    page_title="AI RTL Debugger | VLSI & FPGA System",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

CUSTOM_CSS = """
<style>
    .stApp {
        background: radial-gradient(circle at top right, #0f1c33 0%, #0b1120 45%, #070b14 100%);
        color: #f1f5f9;
    }
    section[data-testid="stSidebar"] {
        background-color: #0d1526;
        border-right: 1px solid #1e293b;
    }
    .hero-card {
        background: linear-gradient(135deg, #111c33 0%, #0f172a 100%);
        border: 1px solid #1e3a5f;
        border-radius: 14px;
        padding: 1.4rem 1.6rem;
        margin-bottom: 1.2rem;
        box-shadow: 0 8px 24px rgba(0, 0, 0, 0.35);
    }
    .hero-title {
        font-size: 1.75rem;
        font-weight: 700;
        color: #38bdf8;
        margin-bottom: 0.25rem;
    }
    .hero-sub {
        font-size: 0.98rem;
        color: #cbd5e1;
        margin: 0;
    }
    .status-pill {
        display: inline-block;
        padding: 0.25rem 0.7rem;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 600;
        letter-spacing: 0.03em;
    }
    .pill-pass {
        background: rgba(16, 185, 129, 0.16);
        color: #34d399;
        border: 1px solid rgba(52, 211, 153, 0.4);
    }
    .pill-fail {
        background: rgba(239, 68, 68, 0.16);
        color: #f87171;
        border: 1px solid rgba(248, 113, 113, 0.4);
    }
    .pill-warn {
        background: rgba(245, 158, 11, 0.16);
        color: #fbbf24;
        border: 1px solid rgba(251, 191, 36, 0.4);
    }
    .pill-info {
        background: rgba(56, 189, 248, 0.16);
        color: #38bdf8;
        border: 1px solid rgba(56, 189, 248, 0.4);
    }
    .finding-card {
        background: #111827;
        border-left: 4px solid #38bdf8;
        border-top: 1px solid #1f2937;
        border-right: 1px solid #1f2937;
        border-bottom: 1px solid #1f2937;
        border-radius: 8px;
        padding: 0.95rem 1.1rem;
        margin-bottom: 0.85rem;
    }
    .finding-error { border-left-color: #ef4444; }
    .finding-warning { border-left-color: #f59e0b; }
    .finding-info { border-left-color: #38bdf8; }
    .verdict-banner {
        border-radius: 12px;
        padding: 1.1rem 1.3rem;
        margin-bottom: 1rem;
        font-weight: 600;
    }
    .verdict-pass {
        background: rgba(16, 185, 129, 0.14);
        border: 1px solid #10b981;
        color: #6ee7b7;
    }
    .verdict-fail {
        background: rgba(239, 68, 68, 0.14);
        border: 1px solid #ef4444;
        color: #fca5a5;
    }
    .verdict-warn {
        background: rgba(245, 158, 11, 0.14);
        border: 1px solid #f59e0b;
        color: #fde68a;
    }
    .stage-box {
        background: #111827;
        border: 1px solid #1f2937;
        border-radius: 10px;
        padding: 0.65rem 0.75rem;
        text-align: center;
        margin-bottom: 0.5rem;
    }
    .stage-pass { border-color: #10b981; background: rgba(16, 185, 129, 0.1); }
    .stage-fail { border-color: #ef4444; background: rgba(239, 68, 68, 0.12); }
    .stage-skip { border-color: #475569; opacity: 0.7; }
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

NAV_PAGES = [
    "Dashboard",
    "RTL Code Analyzer",
    "Simulation",
    "Debug Assistant",
    "Verification Results",
    "FPGA Implementation",
]


@st.cache_resource
def _cached_iverilog_toolchain():
    return detect_iverilog_toolchain()


@st.cache_resource
def _cached_vivado_toolchain():
    return detect_vivado_toolchain(query_version=True)


def _init_session_state() -> None:
    samples = get_sample_map()
    default_sample = samples["full_adder"]
    defaults = {
        "active_page": "Dashboard",
        "active_sample_key": default_sample.key,
        "rtl_filename": default_sample.rtl_filename,
        "rtl_code": default_sample.rtl_code,
        "tb_filename": default_sample.tb_filename,
        "tb_code": default_sample.tb_code,
        "compile_result": None,
        "simulation_result": None,
        "verification_result": None,
        "debug_report": None,
        "last_rtl_upload_sig": None,
        "last_tb_upload_sig": None,
        "demo_comparison": None,
        # Post-verification FPGA choice state
        "rtl_flow_choice": None,  # None | "yes_fpga" | "no_finish"
        # FPGA Implementation wizard state
        "fpga_board_key": "unselected",
        "fpga_custom_board_name": "",
        "fpga_custom_part": "",
        "fpga_project_name": "vlsi_fpga_project",
        "fpga_top_module": "",
        "fpga_exec_mode": "Automated Tcl / Batch Execution (Recommended)",
        "fpga_iostandard": "LVCMOS33",
        "fpga_clock_mhz": 100.0,
        "fpga_pin_map": {},
        "fpga_pin_iostandards": {},
        "fpga_pin_labels": {},
        "fpga_xdc_text": "",
        "fpga_auto_run": True,
        "last_xdc_upload_sig": None,
        "vivado_run_result": None,
        "vivado_diagnosis": None,
        "vivado_rerun_confirmed": False,
        "fpga_hw_probe": None,
        "fpga_hw_program_result": None,
        "fpga_program_choice": "no",
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def _load_sample(sample: SampleProject, target_page: str | None = None) -> None:
    st.session_state["active_sample_key"] = sample.key
    st.session_state["rtl_filename"] = sample.rtl_filename
    st.session_state["rtl_code"] = sample.rtl_code
    st.session_state["tb_filename"] = sample.tb_filename
    st.session_state["tb_code"] = sample.tb_code
    st.session_state["compile_result"] = None
    st.session_state["simulation_result"] = None
    st.session_state["verification_result"] = None
    st.session_state["debug_report"] = None
    st.session_state["rtl_flow_choice"] = None
    st.session_state["vivado_run_result"] = None
    st.session_state["vivado_diagnosis"] = None
    st.session_state["fpga_xdc_text"] = ""
    st.session_state["fpga_pin_map"] = {}
    mods = extract_module_names(sample.rtl_code)
    st.session_state["fpga_top_module"] = mods[0] if mods else ""
    if target_page:
        st.session_state["active_page"] = target_page


def _refresh_debug_report() -> None:
    assistant = DebugAssistant(RuleBasedDebugBackend())
    ctx = DebugContext(
        rtl_code=st.session_state["rtl_code"],
        rtl_filename=st.session_state["rtl_filename"],
        tb_code=st.session_state["tb_code"],
        tb_filename=st.session_state["tb_filename"],
        compile_result=st.session_state["compile_result"],
        simulation_result=st.session_state["simulation_result"],
        verification_result=st.session_state["verification_result"],
    )
    st.session_state["debug_report"] = assistant.analyze(ctx)


def _run_compile_only(toolchain) -> None:
    res = compile_rtl(
        rtl_code=st.session_state["rtl_code"],
        rtl_filename=st.session_state["rtl_filename"],
        toolchain=toolchain,
    )
    st.session_state["compile_result"] = res
    st.session_state["simulation_result"] = None
    st.session_state["verification_result"] = evaluate_verification(compile_result=res, simulation_result=None)
    st.session_state["rtl_flow_choice"] = None
    _refresh_debug_report()


def _run_full_simulation(toolchain) -> None:
    sim_res = simulate_rtl_and_testbench(
        rtl_code=st.session_state["rtl_code"],
        tb_code=st.session_state["tb_code"],
        rtl_filename=st.session_state["rtl_filename"],
        tb_filename=st.session_state["tb_filename"],
        toolchain=toolchain,
    )
    st.session_state["compile_result"] = sim_res.compile_result
    st.session_state["simulation_result"] = sim_res
    st.session_state["verification_result"] = evaluate_verification(
        compile_result=sim_res.compile_result,
        simulation_result=sim_res,
    )
    st.session_state["rtl_flow_choice"] = None
    _refresh_debug_report()


def _status_badge_html() -> str:
    ver = st.session_state.get("verification_result")
    comp = st.session_state.get("compile_result")
    if ver is not None:
        if ver.status == VerificationStatus.PASS:
            return '<span class="status-pill pill-pass">VERIFIED PASS</span>'
        if ver.status in {VerificationStatus.FAIL, VerificationStatus.COMPILE_FAILED, VerificationStatus.SIMULATION_ERROR}:
            return f'<span class="status-pill pill-fail">{ver.status.value}</span>'
        if ver.status == VerificationStatus.INCONCLUSIVE:
            return '<span class="status-pill pill-warn">INCONCLUSIVE</span>'
    if comp is not None:
        if comp.success:
            return '<span class="status-pill pill-warn">COMPILED (NOT VERIFIED)</span>'
        return '<span class="status-pill pill-fail">COMPILE FAILED</span>'
    return '<span class="status-pill pill-info">READY</span>'


def _render_toolchain_warning(toolchain) -> None:
    if toolchain.is_ready:
        return
    st.error(
        "Icarus Verilog (`iverilog` / `vvp`) was not detected on this system. "
        "Compilation and simulation require Icarus Verilog for Windows."
    )
    with st.expander("How to install Icarus Verilog on Windows"):
        st.markdown(
            """
            1. Download **Icarus Verilog for Windows** from https://bleyer.org/icarus/.
            2. Run the installer and keep the default path `C:\\iverilog` (check **Add executable folder(s) to the user PATH**).
            3. Restart your terminal and relaunch `python -m streamlit run app.py`.
            """
        )


def _render_vivado_missing_help(vivado_status) -> None:
    if vivado_status.available:
        return
    st.warning(
        "Xilinx Vivado was not detected on this machine. All RTL debugging, compilation, simulation, "
        "XDC generation, and Tcl project script export remain fully functional."
    )
    with st.expander("How to install or configure Xilinx Vivado on Windows"):
        st.markdown(
            """
            1. Install **AMD/Xilinx Vivado ML / Lab Edition** (default paths such as `C:\\Xilinx\\Vivado\\<ver>` or `D:\\Xilinx\\Vivado\\<ver>` are auto-detected).
            2. Or set the `XILINX_VIVADO` environment variable to your install folder (e.g., `D:\\Xilinx\\Vivado\\2018.2`) and add `%XILINX_VIVADO%\\bin` to `PATH`.
            3. Restart the app and click **Re-detect Toolchains** in the sidebar.
            """
        )


def _render_fpga_decision_prompt() -> None:
    """Ask the user whether to proceed to Xilinx Vivado after verification passes."""
    ver = st.session_state.get("verification_result")
    if ver is None or ver.status != VerificationStatus.PASS:
        return

    st.divider()
    with st.container(border=True):
        st.subheader("Next Step: FPGA Implementation (Optional)")
        st.markdown("**Would you like to implement this design on an FPGA using Xilinx Vivado?**")
        col_yes, col_no = st.columns(2)
        if col_yes.button("1. YES — Proceed with FPGA Implementation", type="primary", use_container_width=True):
            st.session_state["rtl_flow_choice"] = "yes_fpga"
            mods = extract_module_names(st.session_state["rtl_code"])
            if mods and not st.session_state["fpga_top_module"]:
                st.session_state["fpga_top_module"] = mods[0]
            st.session_state["active_page"] = "FPGA Implementation"
            st.rerun()

        if col_no.button("2. NO — Finish RTL Verification", use_container_width=True):
            st.session_state["rtl_flow_choice"] = "no_finish"

    if st.session_state.get("rtl_flow_choice") == "no_finish":
        st.success("RTL Verification workflow completed! Your verified RTL, testbench, and report are ready below.")
        sim = st.session_state.get("simulation_result")
        report_md = "\n".join(
            [
                "# RTL Verification Report",
                f"- **RTL File:** `{st.session_state['rtl_filename']}`",
                f"- **Testbench File:** `{st.session_state['tb_filename']}`",
                f"- **Status:** `{ver.status.value}`",
                f"- **Checks Passed:** {ver.passed_count} / {ver.total_checks}",
                f"- **Summary:** {ver.details}",
                "",
                "## RTL Source",
                "```verilog",
                st.session_state["rtl_code"].rstrip(),
                "```",
                "",
                "## Testbench Source",
                "```verilog",
                st.session_state["tb_code"].rstrip(),
                "```",
                "",
                "## Simulation Output",
                "```text",
                (sim.stdout if sim else "").rstrip(),
                "```",
            ]
        )
        d1, d2, d3 = st.columns(3)
        d1.download_button(
            "Download RTL (.v)",
            data=st.session_state["rtl_code"],
            file_name=st.session_state["rtl_filename"],
            mime="text/plain",
            use_container_width=True,
        )
        d2.download_button(
            "Download Testbench (.v)",
            data=st.session_state["tb_code"],
            file_name=st.session_state["tb_filename"],
            mime="text/plain",
            use_container_width=True,
        )
        d3.download_button(
            "Download Verification Report (.md)",
            data=report_md,
            file_name="rtl_verification_report.md",
            mime="text/markdown",
            use_container_width=True,
        )


def _render_sidebar(iverilog_tc, vivado_tc) -> str:
    with st.sidebar:
        st.markdown("## ⚡ AI RTL Debugger")
        st.caption("RTL Verification & FPGA System")

        selected = st.radio(
            "Navigation",
            options=NAV_PAGES,
            index=NAV_PAGES.index(st.session_state["active_page"]),
        )
        if selected != st.session_state["active_page"]:
            st.session_state["active_page"] = selected

        st.divider()
        st.markdown("### Toolchain Status")
        if iverilog_tc.is_ready:
            st.success("iverilog + vvp Ready")
        else:
            st.error("iverilog / vvp Missing")

        if vivado_tc.available:
            st.success(f"Vivado Ready ({vivado_tc.version or 'Detected'})")
        else:
            st.warning("Vivado Not Installed (Optional)")

        if st.button("Refresh Toolchain Detection", use_container_width=True):
            _cached_iverilog_toolchain.clear()
            _cached_vivado_toolchain.clear()
            st.rerun()

        st.markdown("### Active Design")
        st.caption(f"RTL: `{st.session_state['rtl_filename']}`")
        st.caption(f"TB: `{st.session_state['tb_filename']}`")
        st.markdown(_status_badge_html(), unsafe_allow_html=True)

        st.divider()
        st.markdown("### Quick Load Sample")
        samples = get_sample_projects()
        sample_labels = {s.key: s.name for s in samples}
        chosen_key = st.selectbox(
            "Choose a sample circuit",
            options=list(sample_labels.keys()),
            format_func=lambda k: sample_labels[k],
            index=list(sample_labels.keys()).index(st.session_state["active_sample_key"])
            if st.session_state["active_sample_key"] in sample_labels
            else 0,
        )
        if st.button("Load Selected Sample", use_container_width=True):
            _load_sample(get_sample_map()[chosen_key])
            st.rerun()

    return st.session_state["active_page"]


def _render_dashboard(iverilog_tc, vivado_tc) -> None:
    st.markdown(
        """
        <div class="hero-card">
            <div class="hero-title">AI RTL Debugger</div>
            <p class="hero-sub">
                AI-Based RTL Debugging, Verification, Correction and FPGA Implementation System —
                Compile &amp; simulate Verilog with Icarus Verilog, debug issues automatically, and optionally implement on Xilinx Vivado FPGAs.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    _render_toolchain_warning(iverilog_tc)

    comp = st.session_state["compile_result"]
    ver = st.session_state["verification_result"]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Icarus Verilog", "Ready" if iverilog_tc.is_ready else "Unavailable")
    c2.metric("Xilinx Vivado", "Ready" if vivado_tc.available else "Optional / Missing")
    c3.metric("Compilation", "PASS" if (comp and comp.success) else ("FAIL" if comp else "Not Run"))
    c4.metric("Functional Verification", ver.status.value if ver else "NOT_RUN")

    tab_samples, tab_demo = st.tabs(
        ["Sample Projects Library", "Educational Demo: 4-Bit Adder Carry-Width Bug"]
    )

    with tab_samples:
        st.subheader("Built-in Educational VLSI Projects")
        st.write(
            "Load any circuit into the workspace to inspect its Verilog RTL, run `iverilog` + `vvp`, "
            "debug it, or synthesize it for a Xilinx FPGA."
        )
        samples = get_sample_projects()
        for idx in range(0, len(samples), 2):
            cols = st.columns(2)
            for col_idx, sample in enumerate(samples[idx : idx + 2]):
                with cols[col_idx]:
                    with st.container(border=True):
                        st.markdown(f"**{sample.name}**  \n`{sample.category}` · *{sample.difficulty}*")
                        st.caption(sample.description)
                        st.markdown(f"**Expected Result:** `{sample.expected_outcome}`")
                        b1, b2 = st.columns(2)
                        if b1.button("Open in Analyzer", key=f"open_{sample.key}", use_container_width=True):
                            _load_sample(sample, target_page="RTL Code Analyzer")
                            st.rerun()
                        if b2.button("Run Simulation", key=f"sim_{sample.key}", use_container_width=True):
                            _load_sample(sample, target_page="Simulation")
                            _run_full_simulation(iverilog_tc)
                            st.rerun()

    with tab_demo:
        st.subheader("Why Compilation Success ≠ Functional Correctness: 4-Bit Adder Carry-Width Bug")
        st.info(
            "Beginners often assume that if `iverilog` compiles with 0 errors, the hardware is correct. "
            "In reality, a 4-bit adder whose output `sum` is only `[3:0]` compiles cleanly, "
            "yet **15 + 1 = 16 (binary `10000`) loses its 5th carry bit and outputs `0` (`4'b0000`)!**"
        )

        sample_map = get_sample_map()
        buggy = sample_map["adder_4bit_buggy"]
        fixed = sample_map["adder_4bit_fixed"]

        col_before, col_after = st.columns(2)
        with col_before:
            st.markdown("#### ❌ Before: Buggy 4-Bit Output (`[3:0] sum`)")
            st.code(buggy.rtl_code, language="verilog", line_numbers=True)
            st.caption("`15 (4'b1111) + 1 (4'b0001) = 5'b10000` → truncated to `4'b0000` (0)")

        with col_after:
            st.markdown("#### ✅ After: Corrected 5-Bit Output (`[4:0] sum`)")
            st.code(fixed.rtl_code, language="verilog", line_numbers=True)
            st.caption("`15 (4'b1111) + 1 (4'b0001) = 5'b10000` → preserved as `16` (`sum[4] = 1`)")

        if st.button("▶ Run Live Before & After Simulation Evidence", type="primary"):
            buggy_sim = simulate_rtl_and_testbench(
                buggy.rtl_code, buggy.tb_code, buggy.rtl_filename, buggy.tb_filename, toolchain=iverilog_tc
            )
            buggy_ver = evaluate_verification(buggy_sim.compile_result, buggy_sim)
            fixed_sim = simulate_rtl_and_testbench(
                fixed.rtl_code, fixed.tb_code, fixed.rtl_filename, fixed.tb_filename, toolchain=iverilog_tc
            )
            fixed_ver = evaluate_verification(fixed_sim.compile_result, fixed_sim)
            st.session_state["demo_comparison"] = (buggy_sim, buggy_ver, fixed_sim, fixed_ver)

        demo_data = st.session_state.get("demo_comparison")
        if demo_data:
            buggy_sim, buggy_ver, fixed_sim, fixed_ver = demo_data
            ev_left, ev_right = st.columns(2)
            with ev_left:
                st.markdown(f"**Buggy Adder Verdict:** `{buggy_ver.status.value}` (Compiled: `{buggy_sim.compile_result.success}`)")
                st.code(buggy_sim.stdout or buggy_sim.stderr, language="text")
            with ev_right:
                st.markdown(f"**Fixed Adder Verdict:** `{fixed_ver.status.value}` (Compiled: `{fixed_sim.compile_result.success}`)")
                st.code(fixed_sim.stdout or fixed_sim.stderr, language="text")

            l_btn, r_btn = st.columns(2)
            if l_btn.button("Load Buggy Adder into Debug Assistant", use_container_width=True):
                _load_sample(buggy, target_page="Debug Assistant")
                st.session_state["compile_result"] = buggy_sim.compile_result
                st.session_state["simulation_result"] = buggy_sim
                st.session_state["verification_result"] = buggy_ver
                _refresh_debug_report()
                st.rerun()
            if r_btn.button("Load Fixed Adder into Verification Results", use_container_width=True):
                _load_sample(fixed, target_page="Verification Results")
                st.session_state["compile_result"] = fixed_sim.compile_result
                st.session_state["simulation_result"] = fixed_sim
                st.session_state["verification_result"] = fixed_ver
                _refresh_debug_report()
                st.rerun()


def _render_rtl_analyzer(toolchain) -> None:
    st.title("RTL Code Analyzer")
    st.caption("Upload or paste your Verilog RTL design, inspect line numbers, and compile safely with `iverilog`.")
    _render_toolchain_warning(toolchain)

    col_upload, col_fname = st.columns([2, 1])
    with col_upload:
        uploaded = st.file_uploader("Upload a `.v` Verilog RTL file", type=["v"], key="rtl_file_uploader")
        if uploaded is not None:
            sig = (uploaded.name, uploaded.size)
            if sig != st.session_state.get("last_rtl_upload_sig"):
                st.session_state["last_rtl_upload_sig"] = sig
                st.session_state["rtl_filename"] = uploaded.name
                st.session_state["rtl_code"] = uploaded.getvalue().decode("utf-8", errors="replace")
                st.session_state["compile_result"] = None
                st.session_state["verification_result"] = None
                st.session_state["rtl_flow_choice"] = None
                st.rerun()

    with col_fname:
        st.session_state["rtl_filename"] = st.text_input(
            "RTL Filename",
            value=st.session_state["rtl_filename"],
        )

    tab_edit, tab_view = st.tabs(["Edit Verilog RTL", "Formatted Source View"])
    with tab_edit:
        edited_rtl = st.text_area(
            "Verilog RTL Source Code",
            value=st.session_state["rtl_code"],
            height=300,
        )
        if edited_rtl != st.session_state["rtl_code"]:
            st.session_state["rtl_code"] = edited_rtl

    with tab_view:
        st.code(st.session_state["rtl_code"] or "// Empty", language="verilog", line_numbers=True)

    b_col1, b_col2 = st.columns([1, 2])
    if b_col1.button("Compile RTL (`iverilog`)", type="primary", use_container_width=True):
        _run_compile_only(toolchain)

    if b_col2.button("Open Debug Assistant on Current RTL", use_container_width=True):
        _refresh_debug_report()
        st.session_state["active_page"] = "Debug Assistant"
        st.rerun()

    comp = st.session_state.get("compile_result")
    if comp is not None:
        st.divider()
        if comp.success:
            st.success(f"Compilation PASSED in {comp.duration_ms:.1f} ms (`{' '.join(comp.command)}`).")
            st.warning(
                "Note: Compilation success checks syntax and elaboration only. "
                "It does **not** prove functional correctness — run a testbench in the Simulation tab."
            )
        else:
            st.error(f"Compilation FAILED (exit code {comp.return_code}).")

        if comp.warnings:
            st.warning("Compiler Warnings:\n" + "\n".join(f"- {w}" for w in comp.warnings))

        if comp.stderr or comp.stdout:
            st.markdown("**Compiler Output (`iverilog`):**")
            st.code((comp.stderr or comp.stdout).strip(), language="text")


def _render_simulation(toolchain) -> None:
    st.title("Simulation")
    st.caption("Compile your RTL and Testbench together with `iverilog`, then simulate with `vvp`.")
    _render_toolchain_warning(toolchain)

    uploaded_tb = st.file_uploader("Upload a `.v` Testbench file", type=["v"], key="tb_file_uploader")
    if uploaded_tb is not None:
        sig = (uploaded_tb.name, uploaded_tb.size)
        if sig != st.session_state.get("last_tb_upload_sig"):
            st.session_state["last_tb_upload_sig"] = sig
            st.session_state["tb_filename"] = uploaded_tb.name
            st.session_state["tb_code"] = uploaded_tb.getvalue().decode("utf-8", errors="replace")
            st.session_state["simulation_result"] = None
            st.session_state["verification_result"] = None
            st.session_state["rtl_flow_choice"] = None
            st.rerun()

    col_rtl, col_tb = st.columns(2)
    with col_rtl:
        st.markdown(f"**RTL Design (`{st.session_state['rtl_filename']}`)**")
        rtl_edit = st.text_area("RTL Code", value=st.session_state["rtl_code"], height=300, key="sim_rtl_area")
        if rtl_edit != st.session_state["rtl_code"]:
            st.session_state["rtl_code"] = rtl_edit

    with col_tb:
        st.session_state["tb_filename"] = st.text_input("Testbench Filename", value=st.session_state["tb_filename"])
        tb_edit = st.text_area("Testbench Code", value=st.session_state["tb_code"], height=255, key="sim_tb_area")
        if tb_edit != st.session_state["tb_code"]:
            st.session_state["tb_code"] = tb_edit

    c_run, c_dbg = st.columns([1, 1])
    if c_run.button("▶ Compile & Simulate (`iverilog` + `vvp`)", type="primary", use_container_width=True):
        _run_full_simulation(toolchain)
    if c_dbg.button("Analyze Results in Debug Assistant", use_container_width=True):
        _refresh_debug_report()
        st.session_state["active_page"] = "Debug Assistant"
        st.rerun()

    sim = st.session_state.get("simulation_result")
    ver = st.session_state.get("verification_result")
    if sim is not None:
        st.divider()
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Compile", "PASS" if sim.compile_result.success else "FAIL")
        m2.metric("Simulation", "OK" if sim.success else "ERROR")
        m3.metric("Sim Time", f"{sim.duration_ms:.1f} ms")
        m4.metric("Verification", ver.status.value if ver else "NOT_RUN")

        tab_out, tab_err, tab_wave = st.tabs(["Simulation Console Output", "Compiler & Runtime Errors", "Waveform Inspector (VCD)"])

        with tab_out:
            if sim.stdout:
                st.code(sim.stdout, language="text")
            elif not sim.compile_result.success:
                st.info("Simulation did not run because compilation failed. Check the Errors tab.")
            else:
                st.info("Simulation completed with empty stdout. Add `$display(...)` statements to observe signals.")

        with tab_err:
            combined_err = "\n".join(
                part for part in [sim.compile_result.stderr, sim.stderr] if part and part.strip()
            )
            if combined_err:
                st.error("Errors / Warnings Detected")
                st.code(combined_err, language="text")
            else:
                st.success("Zero compiler or simulator errors.")

        with tab_wave:
            if sim.vcd_content:
                parsed = parse_vcd(sim.vcd_content)
                st.caption(f"VCD Timescale: `{parsed.timescale}` · Signals tracked: `{len(parsed.signals)}`")
                if parsed.rows:
                    df = pd.DataFrame(parsed.rows)
                    st.dataframe(df, use_container_width=True, hide_index=True)
                else:
                    st.info("VCD file generated, but no signal transitions were captured.")
            else:
                st.info("No `.vcd` waveform generated. Add `$dumpfile(\"waveform.vcd\"); $dumpvars(0, <tb_module>);` in your testbench.")

        _render_fpga_decision_prompt()


def _render_debug_assistant(toolchain) -> None:
    st.title("Debug Assistant")
    st.caption("Beginner-friendly explanations, common Verilog mistake detection, and suggested code corrections.")

    if st.button("🔄 Run / Refresh Diagnostics", type="primary"):
        _refresh_debug_report()

    if st.session_state.get("debug_report") is None:
        _refresh_debug_report()

    report = st.session_state["debug_report"]
    st.caption(f"Active Engine: `{report.backend_name}`")

    if report.is_verified_pass:
        st.success(f"✅ {report.summary} — {report.verification_disclaimer}")
    else:
        st.warning(f"⚠️ {report.summary} — {report.verification_disclaimer}")

    tab_findings, tab_fix, tab_ai = st.tabs(
        ["Error Explanations & Findings", "Suggested Code Corrections", "Future AI API Integration"]
    )

    with tab_findings:
        if not report.findings:
            st.info(
                "No syntax, port, or bit-width issues detected by static rules. "
                "Always run a self-checking testbench to verify functional behavior."
            )
        else:
            for idx, finding in enumerate(report.findings, start=1):
                sev_cls = f"finding-{finding.severity}"
                loc = f"{finding.file_label}" + (f" (Line {finding.line})" if finding.line else "")
                st.markdown(
                    f"""
                    <div class="finding-card {sev_cls}">
                        <strong>{idx}. [{finding.severity.upper()}] {finding.title}</strong>
                        <span style="float:right; color:#94a3b8; font-size:0.85rem;">{finding.category} · {loc}</span>
                        <p style="margin-top:0.5rem; margin-bottom:0.35rem;">{finding.beginner_explanation}</p>
                        <p style="margin-bottom:0; color:#7dd3fc;"><strong>How to fix:</strong> {finding.how_to_fix}</p>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                if finding.matched_text:
                    st.code(finding.matched_text, language="text")

    with tab_fix:
        has_fix = bool(report.suggested_rtl or report.suggested_tb)
        if not has_fix:
            st.info(
                "No automatic patch was generated for the current state. "
                "Compile your RTL or load the Buggy 4-Bit Adder sample to see an automatic carry-width patch."
            )
        if report.suggested_rtl:
            st.markdown("#### Suggested RTL Fix")
            c_old, c_new = st.columns(2)
            with c_old:
                st.caption("Current RTL")
                st.code(st.session_state["rtl_code"], language="verilog", line_numbers=True)
            with c_new:
                st.caption("Suggested RTL (Unverified until tested)")
                st.code(report.suggested_rtl, language="verilog", line_numbers=True)
            if st.button("Apply Suggested RTL Fix & Re-Compile", type="primary"):
                st.session_state["rtl_code"] = report.suggested_rtl
                _run_compile_only(toolchain)
                st.rerun()

        if report.suggested_tb:
            st.markdown("#### Suggested Testbench Fix")
            st.code(report.suggested_tb, language="verilog", line_numbers=True)
            if st.button("Apply Suggested Testbench Fix"):
                st.session_state["tb_code"] = report.suggested_tb
                st.session_state["verification_result"] = None
                _refresh_debug_report()
                st.rerun()

    with tab_ai:
        st.markdown(
            """
            The Debug Assistant uses an abstract `BaseDebugBackend` interface (`src/debug_assistant.py`):
            - **v1 (Active):** `RuleBasedDebugBackend` — fast, offline, deterministic diagnosis for common VLSI mistakes.
            - **v2 (Ready for API):** `FutureAIDebugBackend` — implement `analyze(context)` with Gemini, OpenAI, or local LLM APIs.
            """
        )
        ctx = DebugContext(
            rtl_code=st.session_state["rtl_code"],
            rtl_filename=st.session_state["rtl_filename"],
            tb_code=st.session_state["tb_code"],
            tb_filename=st.session_state["tb_filename"],
            compile_result=st.session_state["compile_result"],
            simulation_result=st.session_state["simulation_result"],
            verification_result=st.session_state["verification_result"],
        )
        with st.expander("Preview Structured AI Prompt Generated for Current Design"):
            st.code(build_ai_prompt(ctx), language="text")


def _render_verification_results(toolchain) -> None:
    st.title("Verification Results")
    st.caption("Functional verification verdict based on testbench simulation assertions — never compilation alone.")

    if st.button("▶ Run Testbench Verification Now", type="primary"):
        _run_full_simulation(toolchain)

    ver = st.session_state.get("verification_result")
    if ver is None:
        st.info("No verification run yet. Click **Run Testbench Verification Now** above to test your RTL and testbench.")
        return

    if ver.status == VerificationStatus.PASS:
        st.markdown(f'<div class="verdict-banner verdict-pass">✅ PASS — {ver.details}</div>', unsafe_allow_html=True)
    elif ver.status in {VerificationStatus.FAIL, VerificationStatus.COMPILE_FAILED, VerificationStatus.SIMULATION_ERROR}:
        st.markdown(f'<div class="verdict-banner verdict-fail">❌ {ver.status.value} — {ver.details}</div>', unsafe_allow_html=True)
    else:
        st.markdown(f'<div class="verdict-banner verdict-warn">⚠️ {ver.status.value} — {ver.details}</div>', unsafe_allow_html=True)

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Compiled", "Yes" if ver.compile_passed else "No")
    m2.metric("Simulation Ran", "Yes" if ver.simulation_ran else "No")
    m3.metric("Passed Checks", ver.passed_count)
    m4.metric("Failed Checks", ver.failed_count)

    if ver.case_results:
        st.subheader("Parsed Testbench Checks")
        rows = [
            {"Result": "PASS" if c.passed else "FAIL", "Test Output Line": c.summary}
            for c in ver.case_results
        ]
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    sim = st.session_state.get("simulation_result")
    if sim is not None and sim.stdout:
        with st.expander("Raw Simulation Log"):
            st.code(sim.stdout, language="text")

    _render_fpga_decision_prompt()


def _render_stage_progress(stages) -> None:
    st.subheader("Implementation Progress (8 Stages)")
    row1 = st.columns(4)
    row2 = st.columns(4)
    all_cols = row1 + row2
    icon_map = {
        StageStatus.PASS: "✅",
        StageStatus.FAIL: "❌",
        StageStatus.RUNNING: "⏳",
        StageStatus.SKIPPED: "⏭️",
        StageStatus.PENDING: "⬜",
    }
    cls_map = {
        StageStatus.PASS: "stage-pass",
        StageStatus.FAIL: "stage-fail",
        StageStatus.SKIPPED: "stage-skip",
    }
    for col, stage in zip(all_cols, stages):
        icon = icon_map.get(stage.status, "⬜")
        cls = cls_map.get(stage.status, "")
        with col:
            st.markdown(
                f"""
                <div class="stage-box {cls}">
                    <div style="font-size:1.15rem;">{icon}</div>
                    <div style="font-size:0.84rem; font-weight:600;">{stage.label}</div>
                    <div style="font-size:0.74rem; color:#94a3b8;">{stage.status.value}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def _render_fpga_implementation(vivado_tc) -> None:
    st.title("FPGA Implementation (Xilinx Vivado)")
    st.caption(
        "Guided FPGA synthesis, implementation, timing/utilization analysis, bitstream generation, and optional board programming."
    )

    # Vivado installation status banner
    v1, v2 = st.columns([2, 1])
    with v1:
        if vivado_tc.available:
            st.success(f"Vivado Detected: `{vivado_tc.version}` at `{vivado_tc.vivado_path}`")
        else:
            _render_vivado_missing_help(vivado_tc)
    with v2:
        ver = st.session_state.get("verification_result")
        if ver and ver.status == VerificationStatus.PASS:
            st.success("RTL Verification: PASS")
        else:
            st.warning("RTL not verified PASS yet — verify in Simulation before hardware deployment.")

    # Step 1 & Step 2: Board/Part + Project Config
    tab_setup, tab_xdc, tab_run, tab_analysis, tab_prog = st.tabs(
        [
            "1–2. Device & Project Setup",
            "3. XDC Constraints",
            "4–6 & 8. Vivado Execution & Bitstream",
            "7 & 10. Reports & Error Diagnosis",
            "9. Optional FPGA Programming",
        ]
    )

    boards = get_fpga_boards()
    board_map = get_board_map()
    board_keys = [b.key for b in boards]
    modules = extract_module_names(st.session_state["rtl_code"])
    if modules and st.session_state["fpga_top_module"] not in modules:
        st.session_state["fpga_top_module"] = modules[0]

    def _apply_auto_board_setup(board_obj: FPGABoard, top_name: str, rtl_ports) -> tuple:
        pin_map_auto, std_map_auto, lbl_map_auto = auto_assign_board_pins(rtl_ports, board_obj)
        st.session_state["fpga_pin_map"] = pin_map_auto
        st.session_state["fpga_pin_iostandards"] = std_map_auto
        st.session_state["fpga_pin_labels"] = lbl_map_auto
        for sp_name, _ in flatten_scalar_ports(rtl_ports):
            st.session_state[f"pin_input_{sp_name}"] = pin_map_auto.get(sp_name, "")
        st.session_state["fpga_clock_mhz"] = float(board_obj.default_clock_mhz or 100.0)
        xdc_txt = generate_starter_xdc(
            ports=rtl_ports,
            board=board_obj,
            pin_assignments=pin_map_auto,
            iostandard=board_obj.default_iostandard,
            clock_mhz=board_obj.default_clock_mhz,
            pin_iostandards=std_map_auto,
            pin_labels=lbl_map_auto,
        )
        st.session_state["fpga_xdc_text"] = xdc_txt
        xdc_check = validate_xdc(xdc_txt, rtl_ports)
        if board_obj.part and top_name and not xdc_check.safety_blocked:
            prepare_vivado_workspace(
                rtl_sources=[(st.session_state["rtl_filename"], st.session_state["rtl_code"])],
                xdc_text=xdc_txt,
                project_name=st.session_state["fpga_project_name"],
                part_name=board_obj.part,
                top_module=top_name,
                run_mode="full_bitstream",
            )
        return xdc_check

    def _run_vivado_pipeline(mode: str, part_str: str, top_name: str) -> None:
        with st.spinner(f"Running Vivado (`{mode}`): Project -> Elaboration -> Synthesis -> Implementation -> Bitstream..."):
            result = run_vivado_flow(
                rtl_sources=[(st.session_state["rtl_filename"], st.session_state["rtl_code"])],
                xdc_text=st.session_state["fpga_xdc_text"],
                project_name=st.session_state["fpga_project_name"],
                part_name=part_str,
                top_module=top_name,
                run_mode=mode,
                vivado_status=vivado_tc,
            )
        st.session_state["vivado_run_result"] = result
        st.session_state["vivado_diagnosis"] = diagnose_vivado_run(
            result, rtl_code=st.session_state["rtl_code"], top_module=top_name
        )
        st.session_state["vivado_rerun_confirmed"] = False

    with tab_setup:
        st.subheader("Step 1: FPGA Device Selection & Automatic Build")
        st.session_state["fpga_auto_run"] = st.checkbox(
            "Automatically generate XDC, project, run all Vivado steps, and build Bitstream upon selecting a board",
            value=bool(st.session_state.get("fpga_auto_run", True)),
        )
        current_key = st.session_state["fpga_board_key"]
        if current_key not in board_map:
            current_key = "unselected"
        chosen_board_key = st.selectbox(
            "Select FPGA Board",
            options=board_keys,
            index=board_keys.index(current_key),
            format_func=lambda k: board_map[k].name,
        )
        board_changed = chosen_board_key != st.session_state["fpga_board_key"]
        if board_changed:
            st.session_state["fpga_board_key"] = chosen_board_key
            st.session_state["vivado_run_result"] = None
            st.session_state["vivado_diagnosis"] = None

        selected_board = board_map[chosen_board_key]
        if selected_board.notes:
            st.caption(selected_board.notes)

        effective_board_name = selected_board.name
        effective_part = selected_board.part

        if chosen_board_key in {"custom_board", "unknown_board"}:
            if board_changed:
                st.session_state["fpga_pin_map"] = {}
                st.session_state["fpga_pin_iostandards"] = {}
                st.session_state["fpga_pin_labels"] = {}
                st.session_state["fpga_xdc_text"] = ""
            if chosen_board_key == "custom_board":
                st.session_state["fpga_custom_board_name"] = st.text_input(
                    "Custom Board Name",
                    value=st.session_state["fpga_custom_board_name"],
                    placeholder="e.g., Digilent Cmod A7-35T",
                )
                effective_board_name = st.session_state["fpga_custom_board_name"] or "Custom Board"
            else:
                effective_board_name = "Board Unknown (Direct Part)"

            st.session_state["fpga_custom_part"] = st.text_input(
                "FPGA Part Number (Required)",
                value=st.session_state["fpga_custom_part"],
                placeholder="e.g., xc7a35tcpg236-1",
            )
            effective_part = st.session_state["fpga_custom_part"].strip()

        top_mod_preview = st.session_state["fpga_top_module"] or (modules[0] if modules else "")
        ports_preview = extract_rtl_ports(st.session_state["rtl_code"], top_module=top_mod_preview)

        if board_changed and chosen_board_key not in {"unselected", "custom_board", "unknown_board"}:
            auto_xdc_val = _apply_auto_board_setup(selected_board, top_mod_preview, ports_preview)
            if (
                st.session_state["fpga_auto_run"]
                and vivado_tc.available
                and auto_xdc_val.is_valid
                and top_mod_preview
            ):
                _run_vivado_pipeline("full_bitstream", effective_part, top_mod_preview)

        part_err = None if chosen_board_key == "unselected" else validate_fpga_part(effective_part)
        if chosen_board_key == "unselected":
            st.info("Please choose your FPGA board above, or select Custom/Unknown Board to enter an FPGA part number.")
        elif part_err:
            st.error(part_err)
        else:
            st.success(f"Target Device Confirmed: **{effective_board_name}** (`{effective_part}`)")

        if chosen_board_key not in {"unselected", "custom_board", "unknown_board"} and st.session_state.get("fpga_pin_map"):
            mapped_rows = [
                {
                    "RTL Signal": sp_name,
                    "Direction": sp_dir,
                    "Assigned Pin": st.session_state["fpga_pin_map"].get(sp_name, "UNASSIGNED"),
                    "IOSTANDARD": st.session_state["fpga_pin_iostandards"].get(sp_name, selected_board.default_iostandard),
                    "Board Resource": st.session_state["fpga_pin_labels"].get(sp_name, ""),
                }
                for sp_name, sp_dir in flatten_scalar_ports(ports_preview)
            ]
            with st.expander("Auto-Generated Board Pin Mapping & XDC Status", expanded=True):
                st.dataframe(pd.DataFrame(mapped_rows), use_container_width=True, hide_index=True)

            if st.button(
                "🚀 Auto-Generate XDC, Project, Synthesize, Implement & Build Bitstream",
                type="primary",
                disabled=not (vivado_tc.available and bool(top_mod_preview)),
                use_container_width=True,
            ):
                auto_xdc_val = _apply_auto_board_setup(selected_board, top_mod_preview, ports_preview)
                if auto_xdc_val.is_valid:
                    _run_vivado_pipeline("full_bitstream", effective_part, top_mod_preview)
                    st.rerun()
                else:
                    st.warning("Design has more ports than available onboard pins. Complete remaining pins in Tab 3 before bitstream.")

        auto_run_res = st.session_state.get("vivado_run_result")
        if auto_run_res is not None and chosen_board_key != "unselected":
            _render_stage_progress(auto_run_res.stages)
            if auto_run_res.bitstream_exists and auto_run_res.bitstream_path:
                bit_p = Path(auto_run_res.bitstream_path)
                st.success(f"Bitstream ready: `{bit_p}` ({bit_p.stat().st_size:,} bytes) — Proceed to Tab 4 for Reports or Tab 5 to program hardware!")
                st.download_button(
                    "Download Generated Bitstream (.bit)",
                    data=bit_p.read_bytes(),
                    file_name=bit_p.name,
                    mime="application/octet-stream",
                    key="setup_bit_dl",
                )
            elif not auto_run_res.success:
                st.error(f"Vivado stopped at `{auto_run_res.stage_reached}`. Open Tab **7 & 10. Reports & Error Diagnosis** for details.")

        with st.expander("Don't know your FPGA board or part number? Click for identification instructions"):
            st.markdown(BOARD_IDENTIFICATION_GUIDE)

        st.divider()
        st.subheader("Step 2: Vivado Project Configuration")
        c_proj, c_top = st.columns(2)
        with c_proj:
            st.session_state["fpga_project_name"] = st.text_input(
                "Vivado Project Name",
                value=st.session_state["fpga_project_name"],
            )
        with c_top:
            if modules:
                default_top = (
                    st.session_state["fpga_top_module"]
                    if st.session_state["fpga_top_module"] in modules
                    else modules[0]
                )
                st.session_state["fpga_top_module"] = st.selectbox(
                    "Top Module Name (Synthesizable RTL)",
                    options=modules,
                    index=modules.index(default_top),
                )
            else:
                st.session_state["fpga_top_module"] = st.text_input(
                    "Top Module Name",
                    value=st.session_state["fpga_top_module"],
                )

        c_src, c_tb = st.columns(2)
        with c_src:
            st.markdown("**Verilog RTL Source Files (Included in Synthesis)**")
            st.code(st.session_state["rtl_filename"], language="text")
        with c_tb:
            st.markdown("**Testbench File (Excluded from FPGA Synthesis)**")
            st.code(st.session_state["tb_filename"] or "(None)", language="text")

        exec_options = [
            "Automated Tcl / Batch Execution (Recommended)",
            "Vivado GUI Mode (Generate Project & Open in GUI)",
        ]
        st.session_state["fpga_exec_mode"] = st.radio(
            "Execution Mode",
            options=exec_options,
            index=exec_options.index(st.session_state["fpga_exec_mode"])
            if st.session_state["fpga_exec_mode"] in exec_options
            else 0,
        )
        st.caption(f"Output directory: `{DEFAULT_FPGA_OUTPUT_DIR}` (`vivado_project/`, `constraints/`, `scripts/`, `logs/`, `reports/`, `bitstream/`)")

    # Resolve effective board object & ports for Steps 3-10
    top_mod = st.session_state["fpga_top_module"] or (modules[0] if modules else "")
    ports = extract_rtl_ports(st.session_state["rtl_code"], top_module=top_mod)
    scalar_ports = flatten_scalar_ports(ports)
    effective_board = FPGABoard(
        key=chosen_board_key,
        name=effective_board_name,
        vendor=selected_board.vendor,
        part=effective_part,
        family=selected_board.family,
        default_clock_port=selected_board.default_clock_port,
        default_clock_pin=selected_board.default_clock_pin,
        default_clock_mhz=selected_board.default_clock_mhz or 100.0,
        default_iostandard=selected_board.default_iostandard or "LVCMOS33",
        sample_pins=selected_board.sample_pins,
        clock_spec=selected_board.clock_spec,
        reset_spec=selected_board.reset_spec,
        input_pin_pool=selected_board.input_pin_pool,
        output_pin_pool=selected_board.output_pin_pool,
    )

    with tab_xdc:
        st.subheader("Step 3: XDC Constraint Generation & Port Validation")
        if not scalar_ports:
            st.warning("No RTL module ports detected. Check your Verilog RTL in the RTL Code Analyzer.")
        else:
            st.markdown(f"**Detected I/O Signals for Top Module `{top_mod}` ({len(scalar_ports)} pin(s)):**")
            port_rows = [
                {"Port": p.name, "Direction": p.direction, "Width": p.width, "Range": f"[{p.msb}:{p.lsb}]" if p.width > 1 else "1-bit"}
                for p in ports
            ]
            st.dataframe(pd.DataFrame(port_rows), use_container_width=True, hide_index=True)

        c_io, c_clk, c_up = st.columns([1, 1, 2])
        with c_io:
            st.session_state["fpga_iostandard"] = st.text_input("Default IOSTANDARD", value=st.session_state["fpga_iostandard"])
        with c_clk:
            clk_ports = detect_clock_ports(ports)
            st.session_state["fpga_clock_mhz"] = st.number_input(
                "Clock Frequency (MHz)" if clk_ports else "Clock Frequency (No clock port detected)",
                min_value=1.0,
                max_value=500.0,
                value=float(st.session_state["fpga_clock_mhz"]),
                disabled=not bool(clk_ports),
            )
        with c_up:
            up_xdc = st.file_uploader("Or upload an existing `.xdc` file", type=["xdc"], key="xdc_uploader")
            if up_xdc is not None:
                sig = (up_xdc.name, up_xdc.size)
                if sig != st.session_state.get("last_xdc_upload_sig"):
                    st.session_state["last_xdc_upload_sig"] = sig
                    st.session_state["fpga_xdc_text"] = up_xdc.getvalue().decode("utf-8", errors="replace")
                    st.rerun()

        with st.expander("Enter Pin Assignments (`PACKAGE_PIN`) per RTL Signal", expanded=True):
            st.caption("Leave unknown pins blank — the system will never invent fake pin numbers.")
            pin_map = dict(st.session_state.get("fpga_pin_map", {}))
            cols_per_row = 3
            for i in range(0, len(scalar_ports), cols_per_row):
                row_cols = st.columns(cols_per_row)
                for col_i, (sp_name, sp_dir) in enumerate(scalar_ports[i : i + cols_per_row]):
                    with row_cols[col_i]:
                        pin_map[sp_name] = st.text_input(
                            f"{sp_name} ({sp_dir})",
                            value=pin_map.get(sp_name, ""),
                            key=f"pin_input_{sp_name}",
                            placeholder="e.g., W5 or V17",
                        )
            st.session_state["fpga_pin_map"] = pin_map

        if st.button("Generate / Refresh Starter XDC Template", use_container_width=True):
            st.session_state["fpga_xdc_text"] = generate_starter_xdc(
                ports=ports,
                board=effective_board,
                pin_assignments=st.session_state["fpga_pin_map"],
                iostandard=st.session_state["fpga_iostandard"],
                clock_mhz=st.session_state["fpga_clock_mhz"],
                pin_iostandards=st.session_state.get("fpga_pin_iostandards"),
                pin_labels=st.session_state.get("fpga_pin_labels"),
            )
            st.rerun()

        if not st.session_state["fpga_xdc_text"]:
            st.session_state["fpga_xdc_text"] = generate_starter_xdc(
                ports=ports,
                board=effective_board,
                pin_assignments=st.session_state["fpga_pin_map"],
                iostandard=st.session_state["fpga_iostandard"],
                clock_mhz=st.session_state["fpga_clock_mhz"],
                pin_iostandards=st.session_state.get("fpga_pin_iostandards"),
                pin_labels=st.session_state.get("fpga_pin_labels"),
            )

        xdc_edited = st.text_area("XDC Constraints Editor", value=st.session_state["fpga_xdc_text"], height=230)
        if xdc_edited != st.session_state["fpga_xdc_text"]:
            st.session_state["fpga_xdc_text"] = xdc_edited

        xdc_val = validate_xdc(st.session_state["fpga_xdc_text"], ports)
        if xdc_val.safety_blocked:
            st.error(" ".join(xdc_val.messages))
        elif xdc_val.is_valid:
            st.success("XDC Valid: All RTL ports have pin assignments and required constraints.")
        else:
            st.warning("XDC Incomplete or Mismatched (synthesis/elaboration can still run, but bitstream generation requires complete valid pins):")
            for msg in xdc_val.messages:
                st.markdown(f"- {msg}")

    with tab_run:
        st.subheader("Steps 4–6 & 8: Vivado Project Generation, Synthesis, Implementation & Bitstream")
        run_res = st.session_state.get("vivado_run_result")
        _render_stage_progress(run_res.stages if run_res else make_initial_stages())

        config_ready = (
            chosen_board_key != "unselected"
            and part_err is None
            and bool(top_mod)
            and not xdc_val.safety_blocked
        )
        if not config_ready:
            st.info("Complete Step 1 (Board/FPGA Part) and Step 2 (Top Module) before launching Vivado.")

        def _execute_vivado(mode: str) -> None:
            with st.spinner(f"Running Vivado (`{mode}`)... This may take 30–180 seconds on Windows."):
                result = run_vivado_flow(
                    rtl_sources=[(st.session_state["rtl_filename"], st.session_state["rtl_code"])],
                    xdc_text=st.session_state["fpga_xdc_text"],
                    project_name=st.session_state["fpga_project_name"],
                    part_name=effective_part,
                    top_module=top_mod,
                    run_mode=mode,
                    vivado_status=vivado_tc,
                )
            st.session_state["vivado_run_result"] = result
            st.session_state["vivado_diagnosis"] = diagnose_vivado_run(
                result, rtl_code=st.session_state["rtl_code"], top_module=top_mod
            )
            st.session_state["vivado_rerun_confirmed"] = False

        b1, b2, b3, b4 = st.columns(4)
        if b1.button("Step 4: Generate Scripts & Project Files", disabled=not config_ready, use_container_width=True):
            dirs, _, xdc_path, tcl_path = prepare_vivado_workspace(
                rtl_sources=[(st.session_state["rtl_filename"], st.session_state["rtl_code"])],
                xdc_text=st.session_state["fpga_xdc_text"],
                project_name=st.session_state["fpga_project_name"],
                part_name=effective_part,
                top_module=top_mod,
                run_mode="full_bitstream",
            )
            st.success(f"Saved Tcl script (`{tcl_path}`) and XDC (`{xdc_path}`) inside `fpga_output/`.")

        if b2.button("Step 5: Elaborate & Synthesize", disabled=not (config_ready and vivado_tc.available), use_container_width=True):
            _execute_vivado("synth_only")
            st.rerun()

        if b3.button("Step 6: Run Implementation", disabled=not (config_ready and vivado_tc.available), use_container_width=True):
            _execute_vivado("impl_only")
            st.rerun()

        bitstream_allowed = config_ready and vivado_tc.available and xdc_val.is_valid
        if b4.button(
            "Step 8: Generate Bitstream (.bit)",
            type="primary",
            disabled=not bitstream_allowed,
            use_container_width=True,
            help="Requires valid complete XDC pin assignments.",
        ):
            _execute_vivado("full_bitstream")
            st.rerun()

        if not xdc_val.is_valid and config_ready:
            st.caption("Bitstream generation is disabled until all RTL ports have valid `PACKAGE_PIN` assignments in Step 3.")

        # Optional GUI launch if project exists and user chose GUI mode
        if (
            st.session_state["fpga_exec_mode"].startswith("Vivado GUI")
            and run_res
            and run_res.project_file_path
            and vivado_tc.available
            and vivado_tc.vivado_path
        ):
            if st.button("Launch Vivado GUI with Generated Project (.xpr)"):
                subprocess.Popen([vivado_tc.vivado_path, run_res.project_file_path], shell=False)
                st.info(f"Launching Vivado GUI for `{run_res.project_file_path}`...")

        if run_res is not None:
            st.divider()
            if run_res.success:
                st.success(f"Vivado run finished cleanly in {run_res.duration_sec:.1f}s (Last stage: `{run_res.stage_reached}`).")
            else:
                st.error(f"Vivado run failed at `{run_res.stage_reached}` (exit code {run_res.return_code}). Check tab **7 & 10. Reports & Error Diagnosis**.")

            if run_res.bitstream_exists and run_res.bitstream_path:
                bit_p = Path(run_res.bitstream_path)
                st.success(f"Bitstream generated and verified on disk: `{bit_p}` ({bit_p.stat().st_size:,} bytes)")
                st.download_button(
                    "Download Bitstream (.bit)",
                    data=bit_p.read_bytes(),
                    file_name=bit_p.name,
                    mime="application/octet-stream",
                )

            with st.expander("Vivado Console Output & Generated Tcl Script"):
                if run_res.script_path and Path(run_res.script_path).is_file():
                    st.caption(f"Tcl Script: `{run_res.script_path}`")
                    st.code(Path(run_res.script_path).read_text(encoding="utf-8", errors="replace"), language="tcl")
                st.caption("Console Output")
                st.code((run_res.stdout or run_res.stderr or "(No console output)").strip(), language="text")

    with tab_analysis:
        st.subheader("Step 7: Implementation Analysis & Step 10: Error Diagnosis")
        run_res = st.session_state.get("vivado_run_result")
        if run_res is None:
            st.info("Run Synthesis or Implementation in the previous tab to view utilization, timing, power, and diagnosis.")
        else:
            util = run_res.utilization_impl or run_res.utilization_synth
            timing = run_res.timing
            power = run_res.power

            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Synthesis", "PASS" if any(s.key == "SYNTHESIS" and s.status == StageStatus.PASS for s in run_res.stages) else "FAIL/SKIPPED")
            m2.metric("Implementation", "PASS" if any(s.key == "ROUTING" and s.status == StageStatus.PASS for s in run_res.stages) else "NOT RUN/FAIL")
            m3.metric("WNS (Slack)", f"{timing.wns_ns:.3f} ns" if (timing and timing.wns_ns is not None) else "N/A")
            m4.metric("Total Power", f"{power.total_on_chip_w:.3f} W" if (power and power.available and power.total_on_chip_w is not None) else "N/A")

            if util:
                u1, u2, u3, u4 = st.columns(4)
                u1.metric("Slice LUTs", f"{util.lut_used} / {util.lut_avail}", f"{util.lut_pct:.2f}%")
                u2.metric("Flip-Flops", f"{util.ff_used} / {util.ff_avail}", f"{util.ff_pct:.2f}%")
                u3.metric("DSP Slices", f"{util.dsp_used} / {util.dsp_avail}", f"{util.dsp_pct:.2f}%")
                u4.metric("Block RAM", f"{util.bram_used} / {util.bram_avail}", f"{util.bram_pct:.2f}%")

            explanations = explain_implementation_results_for_beginners(util, timing, power)
            if explanations:
                st.markdown("#### Beginner-Friendly Explanation")
                for exp in explanations:
                    st.markdown(f"- {exp}")

            if timing and timing.critical_path_summary:
                with st.expander("Critical Path & Timing Details"):
                    st.code(timing.critical_path_summary, language="text")

            # Step 10 Diagnosis
            diag = st.session_state.get("vivado_diagnosis")
            if diag and (diag.findings or not run_res.success):
                st.divider()
                st.markdown("#### Step 10: Vivado Error & Warning Diagnosis")
                if not run_res.success:
                    st.error(diag.summary)
                for finding in diag.findings:
                    st.markdown(
                        f"""
                        <div class="finding-card finding-{finding.severity}">
                            <strong>[{finding.severity.upper()}] {finding.title}</strong>
                            <span style="float:right; color:#94a3b8;">{finding.category}</span>
                            <p style="margin-top:0.45rem; margin-bottom:0.3rem;">{finding.beginner_explanation}</p>
                            <p style="margin-bottom:0; color:#7dd3fc;"><strong>Recommended fix:</strong> {finding.how_to_fix}</p>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                    if finding.matched_text:
                        st.code(finding.matched_text, language="text")

                if diag.recommended_rtl:
                    st.markdown("**Suggested RTL Cleanup (Removes non-synthesizable testbench commands):**")
                    st.code(diag.recommended_rtl, language="verilog")
                    if st.button("Apply Suggested RTL Cleanup"):
                        st.session_state["rtl_code"] = diag.recommended_rtl
                        st.rerun()

                if not run_res.success:
                    st.info("Fix the issue above, then grant permission below before rerunning the failed stage.")
                    perm = st.checkbox("I have reviewed the diagnosis and want to permit a rerun of the Vivado stage.", key="rerun_perm_cb")
                    if perm and st.button("Rerun Implementation Now", disabled=not vivado_tc.available):
                        with st.spinner("Rerunning Vivado..."):
                            rerun_res = run_vivado_flow(
                                rtl_sources=[(st.session_state["rtl_filename"], st.session_state["rtl_code"])],
                                xdc_text=st.session_state["fpga_xdc_text"],
                                project_name=st.session_state["fpga_project_name"],
                                part_name=effective_part,
                                top_module=top_mod,
                                run_mode="full_bitstream" if xdc_val.is_valid else "impl_only",
                                vivado_status=vivado_tc,
                            )
                        st.session_state["vivado_run_result"] = rerun_res
                        st.session_state["vivado_diagnosis"] = diagnose_vivado_run(
                            rerun_res, rtl_code=st.session_state["rtl_code"], top_module=top_mod
                        )
                        st.rerun()

    with tab_prog:
        st.subheader("Step 9: Optional Physical FPGA Programming")
        run_res = st.session_state.get("vivado_run_result")
        has_bit = bool(run_res and run_res.bitstream_exists and run_res.bitstream_path)

        st.markdown("**Would you like to program your physical FPGA board now?**")
        prog_choice = st.radio(
            "Hardware Programming Choice",
            options=["no", "yes"],
            format_func=lambda v: (
                "NO — Save bitstream and program later"
                if v == "no"
                else "YES — Connect FPGA via Vivado Hardware Manager and program now"
            ),
            index=0 if st.session_state["fpga_program_choice"] == "no" else 1,
        )
        st.session_state["fpga_program_choice"] = prog_choice

        if prog_choice == "no":
            if has_bit:
                st.success(f"Your bitstream is saved at: `{run_res.bitstream_path}`")
            st.markdown(
                """
                **To program your board later in Vivado GUI:**
                1. Open Vivado -> **Open Hardware Manager** -> **Open Target** -> **Auto Connect**.
                2. Right-click your FPGA device -> **Program Device...** and select your `.bit` file from `fpga_output/bitstream/`.
                """
            )
        else:
            if not vivado_tc.available:
                st.error("Vivado Hardware Manager is unavailable because Vivado is not installed.")
            elif not has_bit:
                st.warning("Generate a valid `.bit` bitstream in Step 8 first before programming hardware.")
            else:
                st.info(
                    "Connect your FPGA board via USB-JTAG, power it ON, then click **Scan Hardware Targets** below."
                )
                if st.button("1. Scan Hardware Targets & Detect FPGA Device"):
                    with st.spinner("Scanning Vivado Hardware Manager..."):
                        st.session_state["fpga_hw_probe"] = detect_hardware_targets(vivado_status=vivado_tc)

                probe = st.session_state.get("fpga_hw_probe")
                if probe is not None:
                    if probe.targets:
                        st.success(probe.message)
                        st.write("Targets:", probe.targets)
                        st.write("Devices:", probe.devices)
                    else:
                        st.warning(probe.message)

                confirm_prog = st.checkbox(
                    f"2. I explicitly confirm I want to program the connected FPGA with `{Path(run_res.bitstream_path).name}`.",
                    value=False,
                )
                if st.button("3. Program Physical FPGA Now", type="primary", disabled=not confirm_prog):
                    with st.spinner("Programming FPGA via Vivado Hardware Manager..."):
                        prog_res = program_fpga_device(
                            bitstream_path=Path(run_res.bitstream_path),
                            confirmed=confirm_prog,
                            vivado_status=vivado_tc,
                        )
                    st.session_state["fpga_hw_program_result"] = prog_res
                    if prog_res.programmed:
                        st.success(prog_res.message)
                    else:
                        st.error(prog_res.message)


def main() -> None:
    _init_session_state()
    iverilog_tc = _cached_iverilog_toolchain()
    vivado_tc = _cached_vivado_toolchain()
    active_page = _render_sidebar(iverilog_tc, vivado_tc)

    if active_page == "Dashboard":
        _render_dashboard(iverilog_tc, vivado_tc)
    elif active_page == "RTL Code Analyzer":
        _render_rtl_analyzer(iverilog_tc)
    elif active_page == "Simulation":
        _render_simulation(iverilog_tc)
    elif active_page == "Debug Assistant":
        _render_debug_assistant(iverilog_tc)
    elif active_page == "Verification Results":
        _render_verification_results(iverilog_tc)
    elif active_page == "FPGA Implementation":
        _render_fpga_implementation(vivado_tc)


if __name__ == "__main__":
    main()
