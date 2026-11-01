# Vivado Non-Project Batch Flow: Approximate MAC (paper_h_mac_approx)
set part_num "xc7a35tcpg236-1"
set out_dir "./vivado/reports/approx"
file mkdir $out_dir

# Read shared top-level RTL
read_verilog rtl/approx/approx_compressor_4to2.v
read_verilog rtl/approx/paper_h_mult_approx_8bit.v
read_verilog rtl/approx/paper_h_mac_approx.v
read_xdc vivado/constraints/mac_timing.xdc

# Synthesis & Implementation
synth_design -top paper_h_mac_approx -part $part_num -mode out_of_context
opt_design
place_design
route_design

# Sign-Off Reports
report_utilization -file $out_dir/utilization_route.rpt
report_timing_summary -file $out_dir/timing_summary.rpt
report_power -file $out_dir/power.rpt
write_verilog -force $out_dir/paper_h_mac_approx_fpga_netlist.v
exit
