################################################################################
# Vivado XDC Constraints: Exact vs. Approximate MAC Evaluation
# Target Device: Xilinx 7-Series / Artix-7
################################################################################

# Virtual clock for boundary setup & hold verification (100 MHz target, 10.0 ns period)
create_clock -name clk_virtual -period 10.000

# Boundary I/O timing constraints for purely combinational datapath
set_input_delay -clock clk_virtual -max 2.000 [all_inputs]
set_output_delay -clock clk_virtual -max 2.000 [all_outputs]