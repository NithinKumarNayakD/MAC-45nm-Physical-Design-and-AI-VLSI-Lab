"""Lightweight, safe VCD (Value Change Dump) parser for beginner-friendly signal inspection."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Tuple


@dataclass
class ParsedVCD:
    """Parsed signal definitions and sampled time-value rows from a VCD file."""

    timescale: str
    signals: List[str]
    rows: List[Dict[str, str]]  # Each row has "time" and signal_name -> value


def parse_vcd(vcd_text: str, max_rows: int = 200) -> ParsedVCD:
    """Parse standard 4-state VCD text into tabular signal transitions."""
    if not vcd_text or not vcd_text.strip():
        return ParsedVCD(timescale="unknown", signals=[], rows=[])

    timescale = "1ns"
    id_to_name: Dict[str, str] = {}
    signals: List[str] = []
    current_values: Dict[str, str] = {}
    rows: List[Dict[str, str]] = []

    lines = vcd_text.splitlines()
    in_definitions = True
    current_time = "0"
    pending_timescale = False

    for raw in lines:
        line = raw.strip()
        if not line:
            continue

        if pending_timescale:
            timescale = line.replace("$end", "").strip() or timescale
            pending_timescale = False
            continue

        if line.startswith("$timescale"):
            rest = line.replace("$timescale", "").replace("$end", "").strip()
            if rest:
                timescale = rest
            else:
                pending_timescale = True
            continue

        if line.startswith("$var"):
            parts = line.split()
            # Format: $var <type> <size> <id> <ref> [<bit_range>] $end
            if len(parts) >= 5:
                var_id = parts[3]
                var_name = parts[4]
                if var_id not in id_to_name:
                    id_to_name[var_id] = var_name
                    signals.append(var_name)
                    current_values[var_name] = "x"
            continue

        if line.startswith("$enddefinitions"):
            in_definitions = False
            continue

        if in_definitions or line.startswith("$"):
            continue

        if line.startswith("#"):
            if rows or any(v != "x" for v in current_values.values()):
                pass
            current_time = line[1:].strip()
            continue

        # Scalar value change: e.g. 0!, 1", x#, z$
        if line[0] in {"0", "1", "x", "X", "z", "Z"} and len(line) >= 2:
            val = line[0]
            var_id = line[1:].strip()
            if var_id in id_to_name:
                current_values[id_to_name[var_id]] = val
        # Vector value change: e.g. b1010 ! or r1.5 "
        elif line[0] in {"b", "B", "r", "R"}:
            parts = line.split()
            if len(parts) == 2:
                val_bits = parts[0][1:]
                var_id = parts[1]
                if var_id in id_to_name:
                    current_values[id_to_name[var_id]] = val_bits

        # Record snapshot at current timestamp (update existing row for same timestamp)
        if len(rows) < max_rows:
            if rows and rows[-1]["time"] == current_time:
                for sig in signals:
                    rows[-1][sig] = current_values.get(sig, "x")
            else:
                snapshot = {"time": current_time}
                for sig in signals:
                    snapshot[sig] = current_values.get(sig, "x")
                rows.append(snapshot)

    return ParsedVCD(timescale=timescale, signals=signals, rows=rows)
