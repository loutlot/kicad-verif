#!/usr/bin/env python3
"""
audit_pcb.py — Dependency-free physical & DFM audit runner for KiCad (.kicad_pcb).

Extracts objective physical metrics AND runs deterministic CI checks (--strict)
to catch real-world PCB failure modes without relying solely on LLM review:
  1. Per-net total trace length, min/max trace width, layers used, and via count
  2. Copper pour (zone) checks: F.Cu GND pour presence, fillet smoothing, island removal
  3. Via-in-Pad detection & SMD pad-edge to via-copper-edge solder-mask dam (>= 0.30 mm)
  4. 90-degree sharp bend detection on trace segments
  5. Reference designator numeric suffix check (e.g., flags 'Q_REV', 'D_TVS')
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
    for m in re.finditer(r'\(segment\b', text):
        chunk = text[m.start() : m.start() + 300]
        sm = re.search(r'\(start\s+([-\d.]+)\s+([-\d.]+)\)\s+\(end\s+([-\d.]+)\s+([-\d.]+)\)', chunk)
        wm = re.search(r'\(width\s+([-\d.]+)\)', chunk)
        lm = re.search(r'\(layer\s+"([^"]+)"\)', chunk)
        nm = re.search(r'\(net\s+(\d+)\)', chunk)
        if not (sm and wm and lm and nm):
            continue
        x1, y1, x2, y2 = float(sm.group(1)), float(sm.group(2)), float(sm.group(3)), float(sm.group(4))
        segs.append(
            {
                "x1": x1,
                "y1": y1,
                "x2": x2,
                "y2": y2,
                "length": math.hypot(x2 - x1, y2 - y1),
                "width": float(wm.group(1)),
                "layer": lm.group(1),
                "net": int(nm.group(1)),
            }
        )
    return segs


def parse_vias(text: str) -> list[dict]:
    vias = []
    for m in re.finditer(r'\(via\b', text):
        chunk = text[m.start() : m.start() + 300]
        am = re.search(r'\(at\s+([-\d.]+)\s+([-\d.]+)\)', chunk)
        sm = re.search(r'\(size\s+([-\d.]+)\)', chunk)
        dm = re.search(r'\(drill\s+([-\d.]+)\)', chunk)
        nm = re.search(r'\(net\s+(\d+)\)', chunk)
        if not (am and sm and dm and nm):
            continue
        vias.append(
            {
                "x": float(am.group(1)),
                "y": float(am.group(2)),
                "size": float(sm.group(1)),
                "drill": float(dm.group(1)),
                "net": int(nm.group(1)),
            }
        )
    return vias


def parse_zones(text: str) -> list[dict]:
    zones = []
    for m in re.finditer(r'\(zone\b', text):
        start = m.start()
        snippet = text[start : start + 1800]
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


def parse_smd_pads_and_refs(text: str) -> tuple[list[dict], list[str]]:
    """Extract global-coordinate SMD pads (for Via-in-Pad / dam checks) and footprint refs."""
    pads: list[dict] = []
    bad_refs: list[str] = []

    fp_starts = [m.start() for m in re.finditer(r'\(footprint\s+"', text)]
    fp_starts.append(len(text))

    for i in range(len(fp_starts) - 1):
        block = text[fp_starts[i] : fp_starts[i + 1]]
        at_m = re.search(r'\(at\s+([-\d.]+)\s+([-\d.]+)(?:\s+([-\d.]+))?\)', block)
        if not at_m:
            continue
        fx, fy = float(at_m.group(1)), float(at_m.group(2))
        frot = float(at_m.group(3)) if at_m.group(3) else 0.0
        rad = math.radians(-frot)
        cos_r, sin_r = math.cos(rad), math.sin(rad)

        ref_m = re.search(r'\(property\s+"Reference"\s+"([^"]+)"', block)
        if not ref_m:
            ref_m = re.search(r'\(fp_text\s+reference\s+"([^"]+)"', block)
        ref = ref_m.group(1) if ref_m else "UNKNOWN"
        if ref not in ("UNKNOWN", "REF**", "") and not re.search(r'\d$', ref):
            bad_refs.append(ref)

        for pm in re.finditer(
            r'\(pad\s+"([^"]*)"\s+smd\s+\w+\s+\(at\s+([-\d.]+)\s+([-\d.]+)(?:\s+[-\d.]+)?\)\s+\(size\s+([-\d.]+)\s+([-\d.]+)\)',
            block,
        ):
            px, py = float(pm.group(2)), float(pm.group(3))
            pw, ph = float(pm.group(4)), float(pm.group(5))
            gx = fx + px * cos_r - py * sin_r
            gy = fy + px * sin_r + py * cos_r
            pads.append(
                {
                    "ref": ref,
                    "pad": pm.group(1),
                    "x": gx,
                    "y": gy,
                    "r": max(pw, ph) / 2.0,
                    "half_w": pw / 2.0,
                    "half_h": ph / 2.0,
                }
            )
    return pads, sorted(set(bad_refs))


def check_via_pad_clearances(
    vias: list[dict], pads: list[dict], min_dam_mm: float
) -> tuple[list[str], list[str]]:
    via_in_pad: list[str] = []
    dam_violations: list[str] = []
    for v in vias:
        vr = v["size"] / 2.0
        for p in pads:
            dist = math.hypot(v["x"] - p["x"], v["y"] - p["y"])
            edge_gap = dist - p["r"] - vr
            if dist < p["r"]:
                via_in_pad.append(
                    f"Via ({v['x']:.2f}, {v['y']:.2f}) inside SMD pad {p['ref']}.{p['pad']} (dist={dist:.2f} mm)"
                )
            elif edge_gap < min_dam_mm:
                dam_violations.append(
                    f"Via ({v['x']:.2f}, {v['y']:.2f}) too close to {p['ref']}.{p['pad']} "
                    f"(copper edge gap≈{edge_gap:.2f} mm < {min_dam_mm:.2f} mm)"
                )
    return via_in_pad, dam_violations


def check_90_degree_bends(segs: list[dict]) -> int:
    """Count sharp 90-degree bends between connected segments on the same net & layer."""
    by_node: dict[tuple[int, str, int, int], list[tuple[float, float]]] = defaultdict(list)
    for s in segs:
        if s["length"] < 0.05:
            continue
        dx = (s["x2"] - s["x1"]) / s["length"]
        dy = (s["y2"] - s["y1"]) / s["length"]
        k1 = (s["net"], s["layer"], round(s["x1"] * 100), round(s["y1"] * 100))
        k2 = (s["net"], s["layer"], round(s["x2"] * 100), round(s["y2"] * 100))
        by_node[k1].append((dx, dy))
        by_node[k2].append((-dx, -dy))

    bends_90 = 0
    for vecs in by_node.values():
        if len(vecs) == 2:
            dot = vecs[0][0] * vecs[1][0] + vecs[0][1] * vecs[1][1]
            if abs(dot) < 0.05:  # ~90 degrees
                bends_90 += 1
    return bends_90


def generate_report(
    pcb_path: Path,
    min_dam_mm: float = 0.30,
    require_fcu_pour: bool = True,
) -> tuple[str, list[str]]:
    text = pcb_path.read_text(encoding="utf-8", errors="replace")
    nets = parse_nets(text)
    segs = parse_segments(text)
    vias = parse_vias(text)
    zones = parse_zones(text)
    pads, bad_refs = parse_smd_pads_and_refs(text)
    via_in_pad, dam_violations = check_via_pad_clearances(vias, pads, min_dam_mm)
    bends_90 = check_90_degree_bends(segs)

    failures: list[str] = []
    if via_in_pad:
        failures.append(f"Via-in-Pad violations: {len(via_in_pad)} (forbidden on standard 4-layer PCBs)")
    if dam_violations:
        failures.append(f"Solder-mask dam < {min_dam_mm:.2f} mm: {len(dam_violations)} occurrences")
    if bad_refs:
        failures.append(f"Non-numeric reference designators: {', '.join(bad_refs)}")
    if require_fcu_pour and zones:
        fcu_gnd = any(z["layer"] == "F.Cu" and "GND" in z["net_name"].upper() for z in zones)
        if not fcu_gnd:
            failures.append("Missing F.Cu GND/PGND copper pour (required for EMI shielding & heat spreading)")
    for z in zones:
        if z["smoothing"] != "fillet":
            failures.append(f"Zone {z['layer']} ({z['net_name']}) missing fillet smoothing (smoothing={z['smoothing']})")
        if z["island_removal_mode"] == 0:
            failures.append(f"Zone {z['layer']} ({z['net_name']}) has island_removal_mode=0 (floating copper allowed)")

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
        f"- **Via-in-Pad Violations**: {len(via_in_pad)}",
        f"- **Solder-Mask Dam (<{min_dam_mm:.2f} mm) Warnings**: {len(dam_violations)}",
        f"- **Sharp 90° Trace Bends**: {bends_90}",
        f"- **Non-Numeric Ref Designators**: {len(bad_refs)}",
        "",
        "## Automated CI Checks",
    ]
    if failures:
        for f in failures:
            lines.append(f"- [FAIL] {f}")
    else:
        lines.append("- [PASS] All automated physical/DFM checks passed.")

    lines.extend(
        [
            "",
            "## Copper Zones (Pours & EMI Check)",
            "| Layer | Net | Smoothing | Island Removal Mode |",
            "| :--- | :--- | :--- | :--- |",
        ]
    )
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

    return "\n".join(lines) + "\n", failures


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate physical PCB audit report & run CI checks")
    parser.add_argument("pcb", help="Path to .kicad_pcb file")
    parser.add_argument("--out", help="Optional output markdown file path")
    parser.add_argument("--min-dam", type=float, default=0.30, help="Min copper-edge dam (mm, default 0.30)")
    parser.add_argument("--no-fcu-pour", action="store_true", help="Do not require F.Cu GND pour")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero if any automated CI check fails")
    args = parser.parse_args()

    pcb_path = Path(args.pcb).resolve()
    if not pcb_path.exists():
        print(f"[ERROR] PCB file not found: {pcb_path}", file=sys.stderr)
        return 1

    report, failures = generate_report(
        pcb_path,
        min_dam_mm=args.min_dam,
        require_fcu_pour=not args.no_fcu_pour,
    )
    if args.out:
        out_path = Path(args.out).resolve()
        out_path.write_text(report, encoding="utf-8")
        print(f"[OK] Audit report written to {out_path}")
    else:
        print(report)

    if args.strict and failures:
        print(f"[CI FAIL] {len(failures)} automated physical audit failure(s).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
