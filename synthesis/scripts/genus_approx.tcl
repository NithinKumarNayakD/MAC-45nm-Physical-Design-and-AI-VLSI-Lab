# Cadence Genus Synthesis Script - Approximate MAC (paper_h_mac_approx)
set_db / .library {slow_vdd1v0_basicCells.lib}

# Read RTL Hierarchy
read_hdl -v2001 {
    rtl/approx/approx_compressor_4to2.v
    rtl/approx/paper_h_mult_approx_8bit.v
    rtl/approx/paper_h_mac_approx.v
}

# Elaborate Design
elaborate paper_h_mac_approx

# Read Architecture-Specific Constraints
read_sdc synthesis/scripts/constraints_approx.sdc

# Synthesis Stages
syn_generic
syn_map
syn_opt

# Export Gate Netlist and Reports
write_hdl > synthesis/paper_h_mac_approx_synth.v
report_area > synthesis/area_approx.rpt
report_power > synthesis/power_approx.rpt
report_gates > synthesis/gates_approx.rpt