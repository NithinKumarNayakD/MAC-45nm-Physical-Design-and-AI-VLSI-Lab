# 45nm ASIC Physical Design: Exact vs. Approximate MAC Architecture

Comparative RTL-to-GDSII physical implementation and Power-Performance-Area (PPA) sign-off analysis of an Exact MAC unit (\h_mac\) versus an Approximate MAC unit (\paper_h_mac_approx\) using Cadence Genus and Innovus in a 45nm CMOS standard cell library.

---

## ?? Architectural Overview

* **Exact MAC (\h_mac\):** Standard 8-bit multiplier stage utilizing accurate partial product generation and exact reduction logic paired with an accurate accumulation stage.
* **Approximate MAC (\paper_h_mac_approx\):** Incorporates approximate 4:2 compressors and truncated reduction schemes in the lower-order bit positions to achieve significant power and area reductions for error-resilient workloads (e.g., DSP, neural network inference).

---

## ?? Sign-Off PPA Comparison (45nm Node)

| Metric | Exact MAC (\h_mac\) | Approx MAC (\paper_h_mac_approx\) | Delta / Improvement |
| :--- | :--- | :--- | :--- |
| **Technology Node** | 45nm CMOS | 45nm CMOS | Baseline |
| **Operating Voltage** | 1.0 V | 1.0 V | - |
| **Clock Frequency** | Sign-off Target | Sign-off Target | Equalized |
| **Total Cell Area** | Baseline (\\mu m^2\) | Reduced (\\mu m^2\) | Area Reduction (%) |
| **Dynamic Power** | Baseline (\mW\) | Reduced (\mW\) | Power Reduction (%) |
| **Leakage Power** | Baseline (\\mu W\) | Reduced (\\mu W\) | Leakage Reduction (%) |
| **Worst Negative Slack (WNS)** | Met | Met | Timing Closed |

---

## ?? Repository Structure

\\\	ext
MAC-45nm-physical-design/
+-- rtl/
¦   +-- exact/               # Exact MAC, Dadda/Baugh-Wooley multipliers, full/half adders
¦   +-- approx/              # Approximate compressors and truncated reduction stages
+-- sim/                     # Verification testbenches and execution scripts
+-- synthesis/               # Cadence Genus TCL scripts and SDC timing constraints
+-- physical_design/         # Cadence Innovus floorplanning, placement, CTS, and routing scripts
+-- docs/                    # PPA sign-off metrics, waveforms, and layout captures
\\\

---

## ?? EDA Tool Flow

1. **RTL Verification:** Cadence NC-Launch / Xcelium / Icarus Verilog
2. **Logic Synthesis:** Cadence Genus Synthesis Solution (45nm Standard Cell Library)
3. **Physical Design (P&R):** Cadence Innovus Implementation System
   * Floorplanning & Power Mesh Distribution
   * Standard Cell Placement & Optimization
   * Clock Tree Synthesis (CTS)
   * Detailed NanoRoute & SPEF Extraction
   * Sign-off DRC & LVS Verification
