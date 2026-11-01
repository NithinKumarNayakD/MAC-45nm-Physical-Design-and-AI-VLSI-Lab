#!/bin/bash
# Cadence Genus Synthesis Batch Runner

echo "[INFO] Running Logic Synthesis for Exact MAC (h_mac)..."
genus -f synthesis/scripts/genus_exact.tcl -log synthesis/genus_exact.log

echo "[INFO] Running Logic Synthesis for Approximate MAC (paper_h_mac_approx)..."
genus -f synthesis/scripts/genus_approx.tcl -log synthesis/genus_approx.log

echo "[INFO] Genus Synthesis Complete. Check synthesis/ directory for logs and gate netlists."