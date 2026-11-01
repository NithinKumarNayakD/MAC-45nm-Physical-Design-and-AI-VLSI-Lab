# Cadence Innovus Floorplanning Script
# Macro design: Purely combinational datapath

# Initialize floorplan: 70% core density, 10um margin
floorPlan -site CoreSite -r 1.0 0.70 10.0 10.0 10.0 10.0

# Define Global Net Connections
globalNetConnect VDD -type pgpin -pin VDD -inst *
globalNetConnect VSS -type pgpin -pin VSS -inst *
globalNetConnect VDD -type tiehi
globalNetConnect VSS -type tielo

# Add Power Rings and Power Stripes
addRing -nets {VDD VSS} -type core_rings -follow core -layer {top M7 bottom M7 left M6 right M6} -width 1.5 -spacing 0.8
sroute -connect {blockPin padPin padRing corePin} -layerChangeRange {M1 M7} -targetViaLayerRange {M1 M7}
