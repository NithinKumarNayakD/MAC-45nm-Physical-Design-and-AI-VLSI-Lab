# Cadence Genus Synthesis Script - Exact MAC (h_mac)
set_db / .library {slow_vdd1v0_basicCells.lib}

# Read RTL Hierarchy
read_hdl -v2001 {
    rtl/exact/full_adder.v
    rtl/exact/half_adder.v
    rtl/exact/h_reduction_8input.v
    rtl/exact/h_mult_8bit.v
    rtl/exact/h_mac.v
}

# Elaborate Design
elaborate h_mac

# Read Architecture-Specific Constraints
read_sdc synthesis/scripts/constraints_exact.sdc

# Synthesis Stages
syn_generic
syn_map
syn_opt

# Export Gate Netlist and Reports
write_hdl > synthesis/h_mac_synth.v
report_area > synthesis/area_exact.rpt
report_power > synthesis/power_exact.rpt
report_gates > synthesis/gates_exact.rpt