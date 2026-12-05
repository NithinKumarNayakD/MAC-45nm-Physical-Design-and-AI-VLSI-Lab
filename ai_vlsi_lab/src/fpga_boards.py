"""FPGA board catalog, verified onboard pin pools, custom part handling, and board ID guide."""

from __future__ import annotations

import re
from typing import Dict, List, Optional

from .fpga_models import BoardPinSpec, FPGABoard

_PART_RE = re.compile(r"^[A-Za-z0-9_-]{5,40}$")


def _specs(pins: List[str], iostandard: str, prefix: str) -> List[BoardPinSpec]:
    return [BoardPinSpec(pin=p, iostandard=iostandard, label=f"{prefix}{idx}") for idx, p in enumerate(pins)]


def get_fpga_boards() -> List[FPGABoard]:
    """Return common educational Xilinx FPGA boards plus explicit custom options."""
    return [
        FPGABoard(
            key="unselected",
            name="-- Select your FPGA Board (Required) --",
            vendor="Unknown",
            part="",
            family="",
            notes="Select your exact physical board, or choose Custom Board / Part Number below.",
        ),
        FPGABoard(
            key="zedboard",
            name="Avnet ZedBoard (Zynq-7000)",
            vendor="Avnet / AMD-Xilinx",
            part="xc7z020clg484-1",
            family="Zynq-7000",
            default_clock_port="clk",
            default_clock_pin="Y9",
            default_clock_mhz=100.0,
            default_iostandard="LVCMOS33",
            notes=(
                "ZedBoard PL 100 MHz clock on Y9 (LVCMOS33), 8 switches + 5 buttons on Bank 35 (LVCMOS18), "
                "8 LEDs on Bank 33 (LVCMOS33), plus verified Bank 13 Pmod headers JA, JB, JC & JD (LVCMOS33)."
            ),
            clock_spec=BoardPinSpec(pin="Y9", iostandard="LVCMOS33", label="GCLK 100MHz"),
            reset_spec=BoardPinSpec(pin="P16", iostandard="LVCMOS18", label="BTNC"),
            input_pin_pool=(
                _specs(["F22", "G22", "H22", "F21", "H19", "H18", "H17", "M15"], "LVCMOS18", "SW")
                + _specs(["R16", "N15", "R18", "T18", "P16"], "LVCMOS18", "BTN")
                + _specs(["Y11", "AA11", "Y10", "AA9", "AB11", "AB10", "AB9", "AA8"], "LVCMOS33", "JA")
                + _specs(["AB7", "AB6", "Y4", "AA4", "R6", "T6", "T4", "U4"], "LVCMOS33", "JC")
            ),
            output_pin_pool=(
                _specs(["T22", "T21", "U22", "U21", "V22", "W22", "U19", "U14"], "LVCMOS33", "LD")
                + _specs(["W12", "W11", "V10", "W8", "V12", "W10", "V9", "V8"], "LVCMOS33", "JB")
                + _specs(["V7", "W7", "V5", "V4", "W6", "W5", "U6", "U5"], "LVCMOS33", "JD")
            ),
        ),
        FPGABoard(
            key="basys3",
            name="Digilent Basys 3 (Artix-7)",
            vendor="Digilent / AMD-Xilinx",
            part="xc7a35tcpg236-1",
            family="Artix-7",
            default_clock_port="clk",
            default_clock_pin="W5",
            default_clock_mhz=100.0,
            default_iostandard="LVCMOS33",
            notes="Popular university Artix-7 trainer board (100 MHz clock W5, 16 switches, 16 LEDs, LVCMOS33).",
            clock_spec=BoardPinSpec(pin="W5", iostandard="LVCMOS33", label="CLK100MHZ"),
            reset_spec=BoardPinSpec(pin="U18", iostandard="LVCMOS33", label="BTNC"),
            input_pin_pool=(
                _specs(
                    ["V17", "V16", "W16", "W17", "W15", "V15", "W14", "W13", "V2", "T3", "T2", "R3", "W2", "U1", "T1", "R2"],
                    "LVCMOS33",
                    "SW",
                )
                + _specs(["T18", "W19", "T17", "U17", "U18"], "LVCMOS33", "BTN")
                + _specs(["J1", "L2", "J2", "G2", "H1", "K2", "H2", "G3"], "LVCMOS33", "JA")
            ),
            output_pin_pool=(
                _specs(
                    ["U16", "E19", "U19", "V19", "W18", "U15", "U14", "V14", "V13", "V3", "W3", "U3", "P3", "N3", "P1", "L1"],
                    "LVCMOS33",
                    "LD",
                )
                + _specs(["A14", "A16", "B15", "B16", "A15", "A17", "C15", "C16"], "LVCMOS33", "JB")
                + _specs(["K17", "M18", "N17", "P18", "L17", "M19", "P17", "R18"], "LVCMOS33", "JC")
            ),
        ),
        FPGABoard(
            key="arty_a7_35t",
            name="Digilent Arty A7-35T (Artix-7)",
            vendor="Digilent / AMD-Xilinx",
            part="xc7a35ticsg324-1L",
            family="Artix-7",
            default_clock_port="clk",
            default_clock_pin="E3",
            default_clock_mhz=100.0,
            default_iostandard="LVCMOS33",
            notes="Arty A7-35T development board (100 MHz oscillator E3, 4 switches, 4 buttons, 4 LEDs).",
            clock_spec=BoardPinSpec(pin="E3", iostandard="LVCMOS33", label="CLK100MHZ"),
            reset_spec=BoardPinSpec(pin="D9", iostandard="LVCMOS33", label="BTN0"),
            input_pin_pool=(
                _specs(["A8", "C11", "C10", "A10"], "LVCMOS33", "SW")
                + _specs(["C9", "B9", "B8", "D9"], "LVCMOS33", "BTN")
            ),
            output_pin_pool=_specs(["H5", "J5", "T9", "T10"], "LVCMOS33", "LD"),
        ),
        FPGABoard(
            key="arty_a7_100t",
            name="Digilent Arty A7-100T (Artix-7)",
            vendor="Digilent / AMD-Xilinx",
            part="xc7a100tcsg324-1",
            family="Artix-7",
            default_clock_port="clk",
            default_clock_pin="E3",
            default_clock_mhz=100.0,
            default_iostandard="LVCMOS33",
            notes="Arty A7-100T development board (100 MHz oscillator E3, 4 switches, 4 buttons, 4 LEDs).",
            clock_spec=BoardPinSpec(pin="E3", iostandard="LVCMOS33", label="CLK100MHZ"),
            reset_spec=BoardPinSpec(pin="D9", iostandard="LVCMOS33", label="BTN0"),
            input_pin_pool=(
                _specs(["A8", "C11", "C10", "A10"], "LVCMOS33", "SW")
                + _specs(["C9", "B9", "B8", "D9"], "LVCMOS33", "BTN")
            ),
            output_pin_pool=_specs(["H5", "J5", "T9", "T10"], "LVCMOS33", "LD"),
        ),
        FPGABoard(
            key="nexys_a7_100t",
            name="Digilent Nexys A7-100T / Nexys 4 DDR (Artix-7)",
            vendor="Digilent / AMD-Xilinx",
            part="xc7a100tcsg324-1",
            family="Artix-7",
            default_clock_port="clk",
            default_clock_pin="E3",
            default_clock_mhz=100.0,
            default_iostandard="LVCMOS33",
            notes="Nexys A7-100T board (100 MHz clock E3, 16 switches, 16 LEDs).",
            clock_spec=BoardPinSpec(pin="E3", iostandard="LVCMOS33", label="CLK100MHZ"),
            reset_spec=BoardPinSpec(pin="N17", iostandard="LVCMOS33", label="BTNC"),
            input_pin_pool=(
                _specs(
                    ["J15", "L16", "M13", "R15", "R17", "T18", "U18", "R13", "T8", "U8", "R16", "T13", "H6", "U12", "U11", "V10"],
                    "LVCMOS33",
                    "SW",
                )
                + _specs(["M18", "P17", "M17", "P18", "N17"], "LVCMOS33", "BTN")
            ),
            output_pin_pool=_specs(
                ["H17", "K15", "J13", "N14", "R18", "V17", "U17", "U16", "V16", "T15", "U14", "T16", "V15", "V14", "V12", "V11"],
                "LVCMOS33",
                "LD",
            ),
        ),
        FPGABoard(
            key="zybo_z7_10",
            name="Digilent Zybo Z7-10 (Zynq-7000)",
            vendor="Digilent / AMD-Xilinx",
            part="xc7z010clg400-1",
            family="Zynq-7000",
            default_clock_port="clk",
            default_clock_pin="K17",
            default_clock_mhz=125.0,
            default_iostandard="LVCMOS33",
            notes="Zynq-7000 PL 125 MHz clock on K17, 4 switches, 4 buttons, 4 LEDs.",
            clock_spec=BoardPinSpec(pin="K17", iostandard="LVCMOS33", label="SYSCLK"),
            reset_spec=BoardPinSpec(pin="K18", iostandard="LVCMOS33", label="BTN0"),
            input_pin_pool=(
                _specs(["G15", "P15", "W13", "T16"], "LVCMOS33", "SW")
                + _specs(["P16", "K19", "Y16", "K18"], "LVCMOS33", "BTN")
            ),
            output_pin_pool=_specs(["M14", "M15", "G14", "D18"], "LVCMOS33", "LD"),
        ),
        FPGABoard(
            key="pynq_z2",
            name="TUL PYNQ-Z2 (Zynq-7000)",
            vendor="TUL / AMD-Xilinx",
            part="xc7z020clg400-1",
            family="Zynq-7000",
            default_clock_port="clk",
            default_clock_pin="H16",
            default_clock_mhz=125.0,
            default_iostandard="LVCMOS33",
            notes="PYNQ-Z2 PL 125 MHz clock on H16, 2 switches, 4 buttons, 4 LEDs.",
            clock_spec=BoardPinSpec(pin="H16", iostandard="LVCMOS33", label="SYSCLK"),
            reset_spec=BoardPinSpec(pin="D19", iostandard="LVCMOS33", label="BTN0"),
            input_pin_pool=(
                _specs(["M20", "M19"], "LVCMOS33", "SW")
                + _specs(["D20", "L20", "L19", "D19"], "LVCMOS33", "BTN")
            ),
            output_pin_pool=_specs(["R14", "P14", "N16", "M14"], "LVCMOS33", "LD"),
        ),
        FPGABoard(
            key="custom_board",
            name="Custom Board (Enter Board Name + Part Number)",
            vendor="Custom",
            part="",
            family="Custom",
            notes="Choose this if you have a board not listed above and know its FPGA part number.",
        ),
        FPGABoard(
            key="unknown_board",
            name="Board Unknown (Enter FPGA Part Number Only)",
            vendor="Unknown",
            part="",
            family="Custom",
            notes="Choose this if you only know the chip part number printed on the FPGA IC (e.g., xc7a35tcpg236-1).",
        ),
    ]


def get_board_map() -> Dict[str, FPGABoard]:
    return {board.key: board for board in get_fpga_boards()}


def validate_fpga_part(part: str) -> Optional[str]:
    """Validate an FPGA part identifier string safely; returns error message or None."""
    cleaned = (part or "").strip()
    if not cleaned:
        return "FPGA part number is required (for example: `xc7a35tcpg236-1`). Never leave the target device blank."
    if not _PART_RE.match(cleaned):
        return (
            f"Invalid FPGA part format `{cleaned}`. Expected alphanumeric/hyphen/underscore format "
            "such as `xc7a35tcpg236-1` or `xc7z020clg400-1`."
        )
    return None


BOARD_IDENTIFICATION_GUIDE = """
### How to Identify Your FPGA Board & Part Number
1. **Check the PCB Silkscreen**: Look at the text printed directly on the circuit board (e.g., *Basys 3*, *Arty A7*, *Nexys A7*, *PYNQ-Z2*, *ZedBoard*).
2. **Read the FPGA Chip Marking**: Look at the large black Xilinx/AMD IC in the center of the board:
   - Line 1 shows the device & package, e.g. `XC7A35T` + `CPG236` -> Vivado part **`xc7a35tcpg236-1`** (speed grade `-1`, `-1L`, `-2`, etc. is printed on the second line).
3. **Check Your Lab Manual / Vendor Master XDC**: Digilent/Avnet provide a *Master XDC* file listing every switch, LED, button, and clock pin for your exact board.
4. **Use Vivado Hardware Manager**: Connect the USB-JTAG cable, power on the board, and run **Detect Connected Device** in Step 9 to read the exact FPGA device ID automatically.
"""
