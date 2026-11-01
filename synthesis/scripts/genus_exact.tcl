# Cadence Genus Synthesis Script: Exact MAC (h_mac)
set_db init_lib_search_path /tools/pdk/tsmc45/lib/
set_db init_hdl_search_path ../../rtl/exact/

# Read Target Standard Cell Library (Worst-case corner: 0.9V PVT)
read_libs slow_vdd1v0_basicCells.lib

# Read RTL Designs
read_hdl {h_reduction_8input.v h_mult_8bit.v h_mac.v}

# Elaborate and Bind
elaborate h_mac
init_design

# Read Constraints
read_sdc ./scripts/constraints.sdc

# Synthesis Optimization
syn_generic
syn_map
syn_opt

# Write Synthesis Reports
report_area > ../reports/area_exact_synth.rpt
report_power > ../reports/power_exact_synth.rpt
report_timing > ../reports/timing_exact_synth.rpt

# Export Synthesized Netlist
write_hdl > ../exact_mac_synth_netlist.v
