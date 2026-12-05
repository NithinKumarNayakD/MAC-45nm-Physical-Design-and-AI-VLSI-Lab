# Design and Performance Analysis of Exact and Approximate MAC Units Using Hybrid Compressor Architecture

[![Technology](https://img.shields.io/badge/Technology-45nm_CMOS-blue.svg)]()
[![EDA Tools](https://img.shields.io/badge/EDA-Cadence_Innovus_%7C_Genus_%7C_Xilinx_Vivado-orange.svg)]()
[![Sign-off Verification](https://img.shields.io/badge/DRC%20%2F%20LVS-Clean%20(0%20Violations)-brightgreen.svg)]()
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

RTL-to-GDSII ASIC physical design and comparative Power-Performance-Area (PPA) analysis comparing an 8-bit Exact Multiply-Accumulate (`h_mac`) unit against an Approximate Multiply-Accumulate (`paper_h_mac_approx`) architecture in a 45nm CMOS standard-cell library.

A comparative physical design and logic synthesis implementation of an 8-input Multiply-Accumulate (MAC) accelerator comparing an **Exact Architecture (`h_mac`)** against an **Approximate Architecture (`paper_h_mac_approx`)** using a **45nm CMOS standard-cell library** in **Cadence Genus** and **Cadence Innovus**.

---

## ðŸ“Š Post-Route PPA & Sign-Off Summary

* **Technology Node:** 45nm CMOS Standard Cell Library (`slow_vdd1v0_basicCells`)
* **Operating Supply:** Nominal 0.9V â€“ 1.0V
* **Design Type:** Combinational Datapath 

| Metric / Parameter | Exact MAC (`h_mac`) | Approx MAC (`paper_h_mac_approx`) | Delta / Trade-off |
| :--- | :---: | :---: | :---: |
| **Logic Cell Count (Post-Route)** | **1,219 instances** | 2,241 instances | +83.8% logic cell overhead |
| **Silicon Core Area** | **3,216.852 ÂµmÂ²** | 5,123.160 ÂµmÂ² | +59.2% physical area overhead |
| **Synthesis Gate Count** | 1,219 cells | 2,182 cells | +79.0% gate count |
| **Synthesis Cell Area** | 3,216.852 ÂµmÂ² | 5,045.184 ÂµmÂ² | +56.8% synthesis cell area |
| **Total Post-Route Power** | **0.09943 mW** | **0.14276 mW** | +43.6% power overhead |
| â†³ *Internal Power* | 0.05173 mW (52.03%) | 0.08067 mW (56.51%) | Higher standard cell switching |
| â†³ *Switching Power* | 0.04764 mW (47.91%) | 0.06198 mW (43.42%) | Wire capacitance charging |
| â†³ *Leakage Power* | 58.36 nW (0.059%) | 102.94 nW (0.072%) | +76.4% static leakage |
| **Total Capacitance** | **3.15609 pF** | **4.23045 pF** | +34.0% parasitic load |
| **Design Rule Check (DRC)** | **0 Violations (Clean)** | **0 Violations (Clean)** | Production Sign-off |
| **LVS / Connectivity** | **0 Violations (Clean)** | **0 Violations (Clean)** | Production Sign-off |

> **Key Architectural Insight:**  
> The Exact MAC synthesizes into dense, regular compound standard-cell macros (`ADDFX1`), whereas the approximate 4:2 compressor scheme disrupts synthesis carry-propagation symmetry, forcing the logic synthesis engine to decompose into discrete NAND/NOR/XOR primitives that expand cell count and routing tracks[cite: 24].

---

## ðŸ›  EDA Flow & Implementation Snapshots

### 1. Logic Synthesis (Cadence Genus 21.1)

| Verification / Report | Exact MAC (`h_mac`) | Approximate MAC (`paper_h_mac_approx`) |
| :--- | :---: | :---: |
| **Gate-Level Schematic** | ![Exact Schematic](docs/images/exact/exact_mac_schematic.png) | ![Approx Schematic](docs/images/approx/approx_mac_schematic.png) |
| **Critical Path Timing** | ![Exact Timing](docs/images/exact/exact_mac_timing_report.png) | ![Approx Timing](docs/images/approx/approx_mac_timing_report.png) |
| **Power Breakdown** | ![Exact Power](docs/images/exact/exact_mac_power_report.png) | ![Approx Power](docs/images/approx/approx_mac_power_report.png) |
| **Gate Count & Area** | ![Exact Area](docs/images/exact/exact_mac_area_report.png) | ![Approx Area](docs/images/approx/approx_mac_area_report.png) |

---

### 2. Physical Design & Sign-Off (Cadence Innovus 21.15)

| Physical Step | Exact MAC (`h_mac`) | Approximate MAC (`paper_h_mac_approx`) |
| :--- | :---: | :---: |
| **Standard-Cell Rows** | ![Exact Floorplan](docs/images/exact/exact_mac_floorplan_row.png) | ![Approx Floorplan](docs/images/approx/approx_mac_floorplan_rows.png) |
| **Core Power Rings** | ![Exact Rings](docs/images/exact/exact_mac_power_rings.png) | ![Approx Rings](docs/images/approx/approx_mac_power_rings.png) |
| **Power Stripes** | ![Exact Stripes](docs/images/exact/exact_mac_power_stripes.png) | ![Approx Stripes](docs/images/approx/approx_mac_power_stripes.png) |
| **Power Mesh / Special Route** | ![Exact Mesh](docs/images/exact/exact_mac_power_grid.png) | ![Approx Special Route](docs/images/approx/approx_mac_special_route.png) |
| **Fully Routed Layout** | ![Exact Layout](docs/images/exact/exact_mac_layout_routed.png) | ![Approx Layout](docs/images/approx/approx_mac_layout_routed.png) |

---

### 3. Functional Simulation & Waveforms

| Exact MAC Verification (`mac_out`) | Approximate MAC Sign-off Waveform |
| :---: | :---: |
| ![Exact Waveform](docs/images/exact/exact_mac_waveform.png) | ![Approx Waveform](docs/images/approx/approx_mac_waveform.png) |

---

##  4.  Cross-Platform Analysis: 45nm ASIC vs. Xilinx FPGA

* **45nm Standard-Cell ASIC:** The approximate compressor logic decomposes into discrete gates (NAND/NOR/XOR), increasing post-route cell count (+83.8%) and routing congestion.
* **Xilinx 7-Series FPGA:** Vivado packs combinational equations into flexible 6-input Look-Up Tables (LUT6), effectively absorbing Boolean irregularities and bridging the utilization gap between exact and approximate architectures.

---

## ðŸŒ Part 2: AI VLSI LAB â€” Universal AI RTL Debugger & Engineering Workspace

To bridge standalone RTL/ASIC physical design scripts with an interactive hardware engineering environment, **Part 2** introduces **AI VLSI LAB**â€”a full-stack web workspace integrating multi-file Verilog/SystemVerilog editing, AI-assisted RTL debugging, automated Icarus Verilog simulation, and real Xilinx Vivado FPGA synthesis and bitstream generation.

![AI VLSI LAB Engineering Workspace](docs/images/ai_vlsi_lab_dashboard.png)

### Key Platform Modules & Capabilities

* **Unified Engineering Workspace & SQLite Persistence:** Tracks persisted RTL projects, live local EDA agent connectivity, toolchain readiness (**Icarus Verilog**, **Xilinx Vivado v2018.2**, **Cadence ASIC**), simulation pass/fail telemetry, and post-route FPGA metrics (`LUTs`, `FFs`, `WNS`).
* **AI RTL Debugger & Verification Engine:** Automatically inspects compilation and simulation failure logs (syntax errors, port mismatches, missing testbench stimuli) to diagnose root causes and assist with RTL fixes.
* **Automated Icarus Verilog Simulation:** Compiles and executes Verilog testbenches directly from the browser UI, reporting execution latency and verification pass/fail status.
* **FPGA & Vivado Center:** Triggers real Xilinx Vivado synthesis, implementation, and bitstream generation (`BITSTREAM` stage) for arithmetic datapathsâ€”including the **Exact MAC (`h_mac`)** and **Approximate MAC (`paper_h_mac_approx`)** unitsâ€”to evaluate 6-input `LUT6` packing efficiency against 45nm standard-cell decomposition.
* **Quick-Start Sample Library & ASIC Reports:** Ships with one-click cloneable verification templates (Half Adder, Full Adder, 4-Bit Synchronous Counter, and buggy/corrected arithmetic benchmarks) alongside dedicated ASIC PPA report views.

### Running AI VLSI LAB Locally

```bash
# Install dependencies and start the Vite dev server & local EDA agent
npm install
npm run dev

# Open in your browser at:
# [http://127.0.0.1:5173](http://127.0.0.1:5173)



## ðŸ“ Repository Directory Structure

```text
â”œâ”€â”€ docs/
â”‚   â”œâ”€â”€ images/
â”‚   â”‚   â”œâ”€â”€ approx/                    # Genus synthesis & Innovus layout snapshots
â”‚   â”‚   â””â”€â”€ exact/                     # Genus synthesis & Innovus layout snapshots
â”‚   â””â”€â”€ comparison_report.txt          # Post-route sign-off PPA comparative log
â”œâ”€â”€ physical_design/
â”‚   â”œâ”€â”€ gds/                           # Final tapeout layout stream files (.gds)
â”‚   â”‚   â”œâ”€â”€ h_mac.gds
â”‚   â”‚   â””â”€â”€ paper_h_mac_approx.gds
â”‚   â”œâ”€â”€ netlist/                       # Post-route gate-level Verilog netlists
â”‚   â”‚   â”œâ”€â”€ h_mac_routed.v
â”‚   â”‚   â””â”€â”€ paper_h_mac_approx_routed.v
â”‚   â”œâ”€â”€ reports/
â”‚   â”‚   â”œâ”€â”€ approx/                    # DRC,  Area, Log, Post-route power reports
â”‚   â”‚   â”‚   â”œâ”€â”€ area.rpt
â”‚   â”‚   â”‚   â”œâ”€â”€ connectivity.rpt
â”‚   â”‚   â”‚   â”œâ”€â”€ geometry.rpt
â”‚   â”‚   â”‚   â”œâ”€â”€ innovus.log
â”‚   â”‚   â”‚   â””â”€â”€ postroute_power.rpt
â”‚   â”‚   â””â”€â”€ exact/                     # DRC, Area, Log, Power reports
â”‚   â”‚       â”œâ”€â”€ area.rpt
â”‚   â”‚       â”œâ”€â”€ connectivity.rpt
â”‚   â”‚       â”œâ”€â”€ geometry.rpt
â”‚   â”‚       â”œâ”€â”€ innovus.log
â”‚   â”‚       â””â”€â”€ power.rpt
â”‚   â”œâ”€â”€ scripts/                       # Cadence Innovus physical design automation scripts
â”‚   â”‚   â”œâ”€â”€ floorplan.tcl              # Floorplanning, core boundary & power grid
â”‚   â”‚   â”œâ”€â”€ place_and_route.tcl        # Standard cell placement & NanoRoute
â”‚   â”‚   â”œâ”€â”€ run_innovus.tcl            # Automated batch driver for physical design flow
â”‚   â”‚   â””â”€â”€ signoff.tcl                # Extraction, GDS streamout, DRC/LVS verification
â”‚   â””â”€â”€ spef/                          # Post-route parasitic extraction files
â”‚       â”œâ”€â”€ h_mac.spef
â”‚       â””â”€â”€ paper_h_mac_approx.spef
â”œâ”€â”€ rtl/
â”‚   â”œâ”€â”€ approx/                        # Production Approximate MAC hierarchy
â”‚   â”‚   â”œâ”€â”€ approx_compressor_4to2.v
â”‚   â”‚   â”œâ”€â”€ paper_h_mac_approx.v
â”‚   â”‚   â””â”€â”€ paper_h_mult_approx_8bit.v
â”‚   â””â”€â”€ exact/                         # Production Exact MAC hierarchy
â”‚       â”œâ”€â”€ full_adder.v
â”‚       â”œâ”€â”€ half_adder.v
â”‚       â”œâ”€â”€ h_mac.v
â”‚       â”œâ”€â”€ h_mult_8bit.v
â”‚       â””â”€â”€ h_reduction_8input.v
â”œâ”€â”€ sim/
â”‚   â”œâ”€â”€ approx/
â”‚   â”‚   â””â”€â”€ paper_h_mac_approx_tb.v    # Approximate MAC verification testbench
â”‚   â”œâ”€â”€ exact/
â”‚   â”‚   â””â”€â”€ h_mac_tb.v                 # Exact MAC verification testbench
â”‚   â”œâ”€â”€ run_sim_approx.bat             # Automated batch simulation runner (Approx)
â”‚   â””â”€â”€ run_sim_exact.bat              # Automated batch simulation runner (Exact)
â”œâ”œâ”€â”€ synthesis/
â”‚   â””â”€â”€ scripts/
â”‚       â”œâ”€â”€ constraints_approx.sdc     # Approximate MAC boundary timing constraints
â”‚       â”œâ”€â”€ constraints_exact.sdc      # Exact MAC boundary timing constraints
â”‚       â”œâ”€â”€ genus_approx.tcl           # Genus synthesis batch script (approx)
â”‚       â””â”€â”€ genus_exact.tcl            # Genus synthesis batch script (exact)
â”œâ”€â”€ fpga/
â”‚   â”œâ”€â”€ constraints/
â”‚   â”‚   â””â”€â”€ mac_timing.xdc             # Xilinx Design Constraints (XDC)
â”‚   â”œâ”€â”€ reports/
â”‚   â”‚   â”œâ”€â”€ approx/                    # Vivado LUT utilization & timing reports
â”‚   â”‚   â””â”€â”€ exact/                     # Vivado LUT utilization & timing reports
â”‚   â””â”€â”€ scripts/
â”‚       â”œâ”€â”€ run_vivado_approx.tcl      # Batch non-project flow (Approx MAC)
â”‚       â””â”€â”€ run_vivado_exact.tcl       # Batch non-project flow (Exact MAC)

â””â”€â”€ README.md                          # Production sign-off documentation & PPA analysis

