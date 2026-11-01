# Cadence Innovus Placement and NanoRoute Script

# Standard Cell Placement
setPlaceMode -timingDriven true -congestionDriven true
place_design

# Optimization post-placement
optDesign -preCTS

# Note: Clock Tree Synthesis (CTS) intentionally omitted
# Rationale: Purely combinational datapath (0 sequential sinks)

# Detailed NanoRoute
setNanoRouteMode -quiet -routeWithTimingDriven true
setNanoRouteMode -quiet -routeWithSiDriven true
routeDesign

# Post-Route Optimization
optDesign -postRoute
