# Cadence Innovus Sign-Off and Extraction Script

# 1. Physical Verification (DRC & LVS Checks)
verifyGeometry -report ../reports/geometry.rpt
verifyConnectivity -type all -report ../reports/connectivity.rpt

# 2. RC Extraction (tQuantus / QRC)
setExtractRCMode -engine postRoute -effortLevel high
extractRC
rcOut -spef ../../docs/h_mac.spef

# 3. Export Routed Gate-Level Netlist
saveNetlist ../../docs/h_mac_routed.v

# 4. Stream Out GDSII Layout Data
streamOut ../../docs/h_mac.gds -mapFile /tools/pdk/tsmc45/streamOut.map -merge {/tools/pdk/tsmc45/standard_cells.gds} -units 1000 -mode ALL
