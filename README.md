# 45nm ASIC Physical Design: Exact vs. Approximate MAC Architecture

A comparative physical design and logic synthesis implementation of an 8-input Multiply-Accumulate (MAC) accelerator comparing an **Exact Architecture (`h_mac`)** against an **Approximate Architecture (`paper_h_mac_approx`)** using a **45nm CMOS standard-cell library** in **Cadence Genus** and **Cadence Innovus**.

---

## 📊 Post-Route PPA & Sign-Off Summary

* **Technology Node:** 45nm CMOS Standard Cell Library (`slow_vdd1v0_basicCells`)[cite: 24]
* **Operating Supply:** Nominal 0.9V – 1.0V[cite: 24]
* **Design Type:** Combinational Datapath (CTS Bypassed)[cite: 24]

| Metric / Parameter | Exact MAC (`h_mac`) | Approx MAC (`paper_h_mac_approx`) | Delta / Trade-off |
| :--- | :---: | :---: | :---: |
| **Logic Cell Count (Post-Route)** | **1,219 instances**[cite: 24] | 2,241 instances[cite: 24] | +83.8% logic cell overhead[cite: 24] |
| **Silicon Core Area** | **3,216.852 µm²**[cite: 24] | 5,123.160 µm²[cite: 24] | +59.2% area increase[cite: 24] |
| **Synthesis Gate Count** | 1,219 cells[cite: 12] | 2,182 cells[cite: 19] | High gate count in approx[cite: 19] |
| **Synthesis Cell Area** | 3,216.852 µm²[cite: 12] | 5,045.184 µm²[cite: 19] | 56.8% synthesis area increase[cite: 12, 19] |
| **Total Post-Route Power** | **0.09943 mW**[cite: 24] | *Pending Sign-off*[cite: 24] | Optimized datapath power[cite: 24] |
| ↳ *Internal Power* | 0.05173 mW (52.03%)[cite: 24] | *Pending Sign-off*[cite: 24] | — |
| ↳ *Switching Power* | 0.04764 mW (47.91%)[cite: 24] | *Pending Sign-off*[cite: 24] | — |
| ↳ *Leakage Power* | 58.36 nW (0.059%)[cite: 24] | *Pending Sign-off*[cite: 24] | — |
| **Total Capacitance** | **3.15609 pF**[cite: 24] | *Pending Sign-off*[cite: 24] | Lower parasitic load[cite: 24] |
| **Design Rule Check (DRC)** | **0 Violations (Clean)**[cite: 24] | **0 Violations (Clean)**[cite: 24] | Production Sign-off[cite: 24] |
| **LVS / Connectivity** | **0 Violations (Clean)**[cite: 24] | **0 Violations (Clean)**[cite: 24] | Production Sign-off[cite: 24] |

> **Key Architectural Insight:**  
> The Exact MAC synthesizes into dense, regular compound standard-cell macros (`ADDFX1`), whereas the approximate 4:2 compressor scheme disrupts synthesis carry-propagation symmetry, forcing the logic synthesis engine to decompose into discrete NAND/NOR/XOR primitives that expand cell count and routing tracks[cite: 24].

---

## 🛠 EDA Flow & Implementation Snapshots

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

## 📁 Repository Directory Structure

```text
├── docs/
│   ├── images/
│   │   ├── approx/                    # Genus & Innovus approx snapshots
│   │   └── exact/                     # Genus & Innovus exact snapshots
│   └── comparison_report.txt          # Post-route sign-off data log
├── physical_design/
│   ├── gds/                           # Final tapeout layout stream files
│   ├── netlist/                       # Post-route Verilog netlists
│   ├── reports/
│   │   ├── approx/                    # DRC, LVS, Area, Power reports
│   │   └── exact/                     # DRC, LVS, Area, Power reports
│   └── spef/                          # Post-route parasitic extractions
├── rtl/
│   ├── approx/                        # Production Approximate MAC hierarchy
│   │   ├── approx_compressor_4to2.v
│   │   ├── paper_h_mac_approx.v
│   │   └── paper_h_mult_approx_8bit.v
│   └── exact/                         # Production Exact MAC hierarchy
│       ├── full_adder.v
│       ├── half_adder.v
│       ├── h_mac.v
│       ├── h_mult_8bit.v
│       └── h_reduction_8input.v
├── sim/
│   ├── approx/
│   │   └── paper_h_mac_approx_tb.v    # Top-level sign-off testbench
│   └── exact/
│       └── h_mac_tb.v                 # Top-level sign-off testbench
├── synthesis/
│   └── scripts/
│       ├── constraints.sdc            # Timing constraint clock & delay bounds
│       ├── genus_approx.tcl           # Genus synthesis batch script (approx)
│       └── genus_exact.tcl            # Genus synthesis batch script (exact)
└── README.md