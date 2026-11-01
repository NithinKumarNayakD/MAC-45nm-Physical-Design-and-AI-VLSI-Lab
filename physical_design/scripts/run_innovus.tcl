################################################################################
# Master Cadence Innovus Place-and-Route Execution Script
# Technology: 45nm CMOS Standard Cell Library (slow_vdd1v0_basicCells)
################################################################################

puts "=========================================================="
puts "  Cadence Innovus Automated 45nm Physical Design Flow     "
puts "=========================================================="

# 1. Floorplanning & Power Rings / Stripes
puts "\n[INFO] Step 1: Executing Floorplan & Power Routing..."
source physical_design/scripts/floorplan.tcl

# 2. Placement & Routing (Combinational Datapath - CTS Bypassed)
puts "\n[INFO] Step 2: Executing Placement and Detailed Routing..."
source physical_design/scripts/place_and_route.tcl

# 3. Parasitics Extraction, DRC/LVS & GDSII Sign-Off
puts "\n[INFO] Step 3: Extracting RC and Running Sign-off Verification..."
source physical_design/scripts/signoff.tcl

puts "\n[SUCCESS] Physical Design Flow Completed Successfully."
exit
