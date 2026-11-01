# Vivado Non-Project Batch Flow: Exact MAC (h_mac)
set part_num "xc7a35tcpg236-1"
set out_dir "./vivado/reports/exact"
file mkdir $out_dir

# Read shared top-level RTL
read_verilog rtl/exact/full_adder.v
read_verilog rtl/exact/half_adder.v
read_verilog rtl/exact/h_reduction_8input.v
read_verilog rtl/exact/h_mult_8bit.v
read_verilog rtl/exact/h_mac.v
read_xdc vivado/constraints/mac_timing.xdc

# Synthesis & Implementation
synth_design -top h_mac -part $part_num -mode out_of_context
opt_design
place_design
route_design

# Sign-Off Reports
report_utilization -file $out_dir/utilization_route.rpt
report_timing_summary -file $out_dir/timing_summary.rpt
report_power -file $out_dir/power.rpt
write_verilog -force $out_dir/h_mac_fpga_netlist.v
exit
