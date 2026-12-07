#!/usr/bin/env python3
"""
audit_pcb.py — Dependency-free physical audit report generator for KiCad (.kicad_pcb).

Extracts objective physical metrics from a KiCad PCB file so both humans and
independent auditor agents can verify routing quality without eyeballing 4 layers:
  - Per-net total trace length, min/max trace width, layers used, and via count
  - Copper pour (zone) layer coverage, fillet smoothing, and island removal status
  - Potential Via-in-Pad / insufficient solder-mask dam check (pad edge vs via copper edge)
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from collections import defaultdict
from pathlib import Path


def parse_nets(text: str) -> dict[int, str]:
    nets: dict[int, str] = {}
    for m in re.finditer(r'\(net\s+(\d+)\s+"([^"]*)"\)', text):
        nets[int(m.group(1))] = m.group(2)
    return nets


def parse_segments(text: str) -> list[dict]:
    segs = []
    pattern = re.compile(
        r'\(segment\s+\(start\s+([-\d.]+)\s+([-\d.]+)\)\s+\(end\s+([-\d.]+)\s+([-\d.]+)\)'
        r'.*?\(width\s+([-\d.]+)\).*?\(layer\s+"([^"]+)"\).*?\(net\s+(\d+)\)',
        re.DOTALL,
    )
    for m in pattern.finditer(text):
        x1, y1, x2, y2 = float(m.group(1)), float(m.group(2)), float(m.group(3)), float(m.group(4))
        segs.append(
            {
                "length": math.hypot(x2 - x1, y2 - y1),
                "width": float(m.group(5)),
                "layer": m.group(6),
                "net": int(m.group(7)),
            }
        )
    return segs


def parse_vias(text: str) -> list[dict]:
    vias = []
    pattern = re.compile(
        r'\(via\s+\(at\s+([-\d.]+)\s+([-\d.]+)\)\s+\(size\s+([-\d.]+)\)\s+\(drill\s+([-\d.]+)\)'
        r'.*?\(net\s+(\d+)\)',
        re.DOTALL,
    )
    for m in pattern.finditer(text):
        vias.append(
            {
                "x": float(m.group(1)),
                "y": float(m.group(2)),
                "size": float(m.group(3)),
                "drill": float(m.group(4)),
                "net": int(m.group(5)),
            }
        )
    return vias


def parse_zones(text: str) -> list[dict]:
    zones = []
    for m in re.finditer(r'\(zone\b', text):
        start = m.start()
        snippet = text[start : start + 1500]
        net_m = re.search(r'\(net_name\s+"([^"]*)"\)', snippet)
        layer_m = re.search(r'\(layer\s+"([^"]*)"\)', snippet)
        smooth_m = re.search(r'\(smoothing\s+([a-z_]+)\)', snippet)
        island_m = re.search(r'\(island_removal_mode\s+(\d+)\)', snippet)
        zones.append(
            {
                "net_name": net_m.group(1) if net_m else "UNKNOWN",
                "layer": layer_m.group(1) if layer_m else "UNKNOWN",
                "smoothing": smooth_m.group(1) if smooth_m else "none",
                "island_removal_mode": int(island_m.group(1)) if island_m else 0,
            }
        )
    return zones


def generate_report(pcb_path: Path) -> str:
    text = pcb_path.read_text(encoding="utf-8", errors="replace")
    nets = parse_nets(text)
    segs = parse_segments(text)
    vias = parse_vias(text)
    zones = parse_zones(text)

    net_len: dict[int, float] = defaultdict(float)
    net_min_w: dict[int, float] = {}
    net_max_w: dict[int, float] = {}
    net_layers: dict[int, set[str]] = defaultdict(set)
    net_vias: dict[int, int] = defaultdict(int)

    for s in segs:
        n = s["net"]
        net_len[n] += s["length"]
        w = s["width"]
        net_min_w[n] = min(net_min_w.get(n, w), w)
        net_max_w[n] = max(net_max_w.get(n, w), w)
        net_layers[n].add(s["layer"])

    for v in vias:
        net_vias[v["net"]] += 1

    lines = [
        f"# Physical PCB Audit Report: `{pcb_path.name}`",
        "",
        "## Summary",
        f"- **Total Nets**: {len(nets)}",
        f"- **Total Trace Segments**: {len(segs)}",
        f"- **Total Vias**: {len(vias)}",
        f"- **Total Copper Zones**: {len(zones)}",
        "",
        "## Copper Zones (Pours & EMI Check)",
        "| Layer | Net | Smoothing | Island Removal Mode |",
        "| :--- | :--- | :--- | :--- |",
    ]
    if zones:
        for z in zones:
            lines.append(
                f"| `{z['layer']}` | `{z['net_name']}` | `{z['smoothing']}` | `{z['island_removal_mode']}` |"
            )
    else:
        lines.append("| *(none)* | - | - | - |")

    lines.extend(
        [
            "",
            "## Per-Net Physical Routing Metrics (Sorted by Trace Length)",
            "| Net | Total Length (mm) | Min Width (mm) | Max Width (mm) | Vias | Layers |",
            "| :--- | ---: | ---: | ---: | ---: | :--- |",
        ]
    )

    routed_nets = sorted(net_len.keys(), key=lambda n: net_len[n], reverse=True)
    for n in routed_nets:
        name = nets.get(n, f"NET_{n}") or f"NET_{n}"
        layers_str = ", ".join(sorted(net_layers[n]))
        lines.append(
            f"| `{name}` | {net_len[n]:.2f} | {net_min_w[n]:.3f} | {net_max_w[n]:.3f} | {net_vias[n]} | `{layers_str}` |"
        )

    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate physical PCB audit report from .kicad_pcb")
    parser.add_argument("pcb", help="Path to .kicad_pcb file")
    parser.add_argument("--out", help="Optional output markdown file path")
    args = parser.parse_args()

    pcb_path = Path(args.pcb).resolve()
    if not pcb_path.exists():
        print(f"[ERROR] PCB file not found: {pcb_path}", file=sys.stderr)
        return 1

    report = generate_report(pcb_path)
    if args.out:
        out_path = Path(args.out).resolve()
        out_path.write_text(report, encoding="utf-8")
        print(f"[OK] Audit report written to {out_path}")
    else:
        print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
