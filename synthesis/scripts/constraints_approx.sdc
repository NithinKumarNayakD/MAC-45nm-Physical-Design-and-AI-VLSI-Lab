# SDC Constraints for 45nm Combinational Approximate MAC (paper_h_mac_approx)
current_design paper_h_mac_approx

# Set Operating Conditions
set_operating_conditions -library slow_vdd1v0_basicCells

# IO Constraints for Combinational Boundary Timing
set_input_delay -max 0.2 [all_inputs]
set_output_delay -max 0.2 [all_outputs]

# External Load and Drive Constraints
set_load -pin_load 0.010 [all_outputs]
set_driving_cell -lib_cell INVX1 [all_inputs]