# Cadence Genus Synthesis Script: Approximate MAC (paper_h_mac_approx)
set_db init_lib_search_path /tools/pdk/tsmc45/lib/
set_db init_hdl_search_path {../../rtl/exact/ ../../rtl/approx/}

# Read Target Standard Cell Library
read_libs slow_vdd1v0_basicCells.lib

# Read RTL Designs
read_hdl {h_reduction_8input.v paper_h_mult_approx_8bit.v paper_h_mac_approx.v}

# Elaborate and Bind
elaborate paper_h_mac_approx
init_design

# Read Constraints
read_sdc ./scripts/constraints.sdc

# Synthesis Optimization
syn_generic
syn_map
syn_opt

# Write Synthesis Reports
report_area > ../reports/area_approx_synth.rpt
report_power > ../reports/power_approx_synth.rpt
report_timing > ../reports/timing_approx_synth.rpt

# Export Synthesized Netlist
write_hdl > ../approx_mac_synth_netlist.v
