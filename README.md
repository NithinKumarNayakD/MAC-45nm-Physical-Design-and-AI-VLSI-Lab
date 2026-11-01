# 45nm ASIC Physical Design: Exact vs. Approximate MAC Architecture

Comparative RTL-to-GDSII physical implementation and Power-Performance-Area (PPA) sign-off analysis of an Exact MAC unit (`h_mac`) versus an Approximate MAC unit (`paper_h_mac_approx`) using Cadence Genus and Innovus in a 45nm CMOS standard cell library.

---

## Architectural Overview

* **Exact MAC (`h_mac`):** Standard 8-bit multiplier stage utilizing accurate partial product generation and exact reduction logic paired with an accurate accumulation stage.
* **Approximate MAC (`paper_h_mac_approx`):** Incorporates approximate 4:2 compressors and segmented reduction schemes in the lower-order bit positions to target energy-efficient, error-resilient workloads.

---

## Sign-Off PPA Comparison (45nm Node)

All post-route physical design metrics extracted from Cadence Innovus 21.15 using the TSMC 45nm `slow_vdd1v0_basicCells` standard cell corner at 0.9V nominal supply:

| Metric / Parameter | Exact MAC (`h_mac`) | Approximate MAC (`paper_h_mac_approx`) | Comparison / Remarks |
| :--- | :--- | :--- | :--- |
| **Technology Node** | TSMC 45nm CMOS | TSMC 45nm CMOS | Planar bulk standard cell |
| **Operating Voltage** | 0.9 V | 0.9 V | Nominal operating rail |
| **Logic Cell Count** | 1,219 instances | 2,241 instances | +83.8% logic complexity in mapped cells |
| **Silicon Area** | 3,216.852 µm² | 5,123.160 µm² | +59.2% physical area overhead |
| **Total Power** | 0.09943 mW (99.43 µW) | Pending sign-off run | Combinational datapath at 0.9V worst-case PVT |
| **Internal Power** | 0.05173 mW (52.03%) | Pending sign-off run | Standard cell internal switching |
| **Switching Power** | 0.04764 mW (47.91%) | Pending sign-off run | Interconnect wire charging |
| **Leakage Power** | 58.36 nW (0.059%) | Pending sign-off run | Planar CMOS static leakage |
| **Total Capacitance** | 3.15609 pF | Pending sign-off run | Summed pin and interconnect capacitance |
| **Geometry (DRC)** | 0 Violations (Clean) | 0 Violations (Clean) | Verified via `verifyGeometry` |
| **Connectivity (LVS)** | 0 Violations (Clean) | 0 Violations (Clean) | Verified via `verifyConnectivity` |
| **CTS Execution** | Bypassed | Bypassed | Purely combinational datapath (0 sequential sinks) |

---

## Key Physical Design Takeaways

1. **Cell Count & Area Trade-Off:** The exact MAC architecture synthesizes efficiently into monolithic compound full-adder cells (`ADDFX1`), whereas the approximate logic breaks symmetry and decomposes into thousands of discrete primitive gates (NAND, NOR, XOR), leading to higher routing congestion and area overhead.
2. **CTS Bypass Rationale:** Both MAC macros function as purely combinational arithmetic blocks situated between pipeline boundary registers. Omitting CTS prevents the physical synthesis engine from inserting redundant clock buffers and artificial tree networks.

---

## Repository Structure

```text
MAC-45nm-physical-design/
├── rtl/
│   ├── exact/               # Exact MAC, Dadda/Baugh-Wooley multipliers, full/half adders
│   └── approx/              # Approximate compressors and truncated reduction stages
├── sim/                     # Verification testbenches and execution scripts
├── synthesis/               # Cadence Genus TCL scripts and SDC timing constraints
├── physical_design/         # Cadence Innovus floorplanning, placement, and routing scripts
└── docs/                    # PPA sign-off metrics, waveforms, and layout captures

---

---

## Functional Verification & SimVision Waveforms

Simulations executed in Cadence SimVision verifying the 8-input parallel MAC datapath with inputs $a_i = 5$, $b_i = -6$, and $\text{acc\_in} = 0$:

### 1. Exact MAC Output (`mac_out = -240`)
$$\text{Expected Result} = 8 \times (5 \times -6) + 0 = -240$$

![Exact MAC Waveform](docs/images/exact_mac_waveform.png)

---

### 2. Approximate MAC Output (`mac_out = -208`)
* **Simulated Output:** `-208`
* **Error Delta:** $+32$ ($13.33\%$ relative error), resulting from lower-order approximate 4:2 compressor reduction.

![Approx MAC Waveform](docs/images/approx_mac_waveform.png)
