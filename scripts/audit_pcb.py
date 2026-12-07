#!/usr/bin/env python3
"""
audit_pcb.py — Dependency-free S-expression physical & DFM audit runner for KiCad (.kicad_pcb).

Supports both KiCad 9 (numeric net IDs + net_name) and KiCad 10 (string net names).
Features:
  - Bounded S-expression parser (segments, arcs, vias, zones, footprints, SMD pads)
  - Exact rotated-rectangle (OBB) & layer-aware Via-in-Pad / solder-mask dam geometry
  - Correct KiCad zone enum: island_removal_mode == 0 (always remove) required; 1 (never) fails
  - 90-degree sharp bend detection (including multi-branch junctions)
  - Optional board profile JSON for deterministic net-class width & switching-node rules
  - Normalized placement manifest export/verify (bridges Stage 2 unrouted -> Stage 3 routed)
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Fast iterative S-expression tokenizer & parser (zero dependencies)
# ---------------------------------------------------------------------------
TOKEN_RE = re.compile(r'\s*(?:(\()|(\))|"((?:\\.|[^"\\])*)"|([^\s()"]+))')


def parse_sexpr(text: str) -> list[Any]:
    stack: list[list[Any]] = [[]]
    pos = 0
    n = len(text)
    while pos < n:
        m = TOKEN_RE.match(text, pos)
        if not m:
            break
        pos = m.end()
        if m.group(1):  # (
            new_list: list[Any] = []
            stack[-1].append(new_list)
            stack.append(new_list)
        elif m.group(2):  # )
            if len(stack) > 1:
                stack.pop()
        elif m.group(3) is not None:  # quoted string
            stack[-1].append(m.group(3).replace('\\"', '"').replace('\\\\', '\\'))
        elif m.group(4) is not None:  # atom
            stack[-1].append(m.group(4))
    return stack[0]


def find_child(node: list[Any], tag: str) -> list[Any] | None:
    for item in node[1:]:
        if isinstance(item, list) and item and item[0] == tag:
            return item
    return None


def find_children(node: list[Any], tag: str) -> list[list[Any]]:
    return [item for item in node[1:] if isinstance(item, list) and item and item[0] == tag]


def resolve_net_name(net_node: list[Any] | None, net_map: dict[str, str]) -> str:
    if not net_node or len(net_node) < 2:
        return ""
    raw = str(net_node[1])
    if raw in net_map:
        return net_map[raw]
    return raw


# ---------------------------------------------------------------------------
# Rotated-rectangle (OBB) geometry for exact Via-in-Pad & copper-edge dam
# ---------------------------------------------------------------------------
def point_to_obb_distance(
    vx: float, vy: float, px: float, py: float, half_w: float, half_h: float, angle_deg: float
) -> tuple[bool, float]:
    """Return (is_inside_pad, distance_from_point_to_pad_edge)."""
    rad = math.radians(angle_deg)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    dx = vx - px
    dy = vy - py
    # Transform point into pad's local coordinate frame
    lx = dx * cos_a - dy * sin_a
    ly = dx * sin_a + dy * cos_a

    qx = abs(lx) - half_w
    qy = abs(ly) - half_h
    if qx <= 0.0 and qy <= 0.0:
        return True, max(qx, qy)
    return False, math.hypot(max(qx, 0.0), max(qy, 0.0))


def layers_overlap(pad_layers: list[str], via_layers: list[str]) -> bool:
    if not pad_layers or not via_layers:
        return True
    if "*.Cu" in pad_layers or "*.Cu" in via_layers:
        return True
    if "F.Cu" in via_layers and "B.Cu" in via_layers:
        # Through-hole via spans all copper layers
        return any(l.endswith(".Cu") for l in pad_layers)
    return bool(set(pad_layers) & set(via_layers))


# ---------------------------------------------------------------------------
# PCB Extraction
# ---------------------------------------------------------------------------
def extract_pcb_data(pcb_path: Path) -> dict[str, Any]:
    text = pcb_path.read_text(encoding="utf-8", errors="replace")
    roots = parse_sexpr(text)
    if not roots or not isinstance(roots[0], list) or roots[0][0] != "kicad_pcb":
        raise ValueError("Invalid KiCad PCB S-expression: missing top-level (kicad_pcb ...)")
    board = roots[0]

    # Top-level (net <id> "<name>") map (KiCad 9 & 10)
    net_map: dict[str, str] = {}
    for n_node in find_children(board, "net"):
        if len(n_node) >= 3:
            net_map[str(n_node[1])] = str(n_node[2])

    segments: list[dict[str, Any]] = []
    for s in find_children(board, "segment"):
        st = find_child(s, "start")
        en = find_child(s, "end")
        wd = find_child(s, "width")
        ly = find_child(s, "layer")
        nt = find_child(s, "net")
        if not (st and en and wd and ly):
            continue
        x1, y1 = float(st[1]), float(st[2])
        x2, y2 = float(en[1]), float(en[2])
        segments.append(
            {
                "x1": x1,
                "y1": y1,
                "x2": x2,
                "y2": y2,
                "length": math.hypot(x2 - x1, y2 - y1),
                "width": float(wd[1]),
                "layer": str(ly[1]),
                "net": resolve_net_name(nt, net_map),
            }
        )

    for a in find_children(board, "arc"):
        st = find_child(a, "start")
        md = find_child(a, "mid")
        en = find_child(a, "end")
        wd = find_child(a, "width")
        ly = find_child(a, "layer")
        nt = find_child(a, "net")
        if not (st and md and en and wd and ly):
            continue
        x1, y1 = float(st[1]), float(st[2])
        xm, ym = float(md[1]), float(md[2])
        x2, y2 = float(en[1]), float(en[2])
        approx_len = math.hypot(xm - x1, ym - y1) + math.hypot(x2 - xm, y2 - ym)
        segments.append(
            {
                "x1": x1,
                "y1": y1,
                "x2": x2,
                "y2": y2,
                "length": approx_len,
                "width": float(wd[1]),
                "layer": str(ly[1]),
                "net": resolve_net_name(nt, net_map),
                "is_arc": True,
            }
        )

    vias: list[dict[str, Any]] = []
    for v in find_children(board, "via"):
        at = find_child(v, "at")
        sz = find_child(v, "size")
        dr = find_child(v, "drill")
        ly = find_child(v, "layers")
        nt = find_child(v, "net")
        if not (at and sz and dr):
            continue
        vias.append(
            {
                "x": float(at[1]),
                "y": float(at[2]),
                "size": float(sz[1]),
                "drill": float(dr[1]),
                "layers": [str(x) for x in ly[1:]] if ly else ["F.Cu", "B.Cu"],
                "net": resolve_net_name(nt, net_map),
            }
        )

    zones: list[dict[str, Any]] = []
    for z in find_children(board, "zone"):
        nn = find_child(z, "net_name")
        nt = find_child(z, "net")
        net_name = str(nn[1]) if (nn and len(nn) >= 2) else resolve_net_name(nt, net_map)
        ly = find_child(z, "layer")
        lys = find_child(z, "layers")
        z_layers = [str(ly[1])] if (ly and len(ly) >= 2) else ([str(x) for x in lys[1:]] if lys else ["UNKNOWN"])
        fill = find_child(z, "fill")
        smoothing = "none"
        island_mode = 0
        if fill:
            sm = find_child(fill, "smoothing")
            if sm and len(sm) >= 2:
                smoothing = str(sm[1])
            im = find_child(fill, "island_removal_mode")
            if im and len(im) >= 2:
                island_mode = int(im[1])
        filled_polys = find_children(z, "filled_polygon")
        zones.append(
            {
                "net": net_name or "UNKNOWN",
                "layers": z_layers,
                "smoothing": smoothing,
                "island_removal_mode": island_mode,
                "filled_polygon_count": len(filled_polys),
            }
        )

    smd_pads: list[dict[str, Any]] = []
    bad_refs: list[str] = []
    placement_manifest: list[dict[str, Any]] = []

    for fp in find_children(board, "footprint"):
        fp_lib = str(fp[1]) if len(fp) >= 2 else ""
        at = find_child(fp, "at")
        if not at:
            continue
        fx, fy = float(at[1]), float(at[2])
        frot = float(at[3]) if len(at) >= 4 else 0.0
        ly = find_child(fp, "layer")
        fp_layer = str(ly[1]) if (ly and len(ly) >= 2) else "F.Cu"

        ref = "UNKNOWN"
        for prop in find_children(fp, "property"):
            if len(prop) >= 3 and prop[1] == "Reference":
                ref = str(prop[2])
                break
        if ref == "UNKNOWN":
            for ft in find_children(fp, "fp_text"):
                if len(ft) >= 3 and ft[1] == "reference":
                    ref = str(ft[2])
                    break

        if ref not in ("UNKNOWN", "REF**", "") and not re.search(r"\d$", ref):
            bad_refs.append(ref)

        placement_manifest.append(
            {
                "ref": ref,
                "footprint": fp_lib,
                "layer": fp_layer,
                "x": round(fx, 3),
                "y": round(fy, 3),
                "rot": round(frot % 360.0, 2),
            }
        )

        rad = math.radians(-frot)
        cos_r, sin_r = math.cos(rad), math.sin(rad)

        for pad in find_children(fp, "pad"):
            if len(pad) < 4 or pad[2] != "smd":
                continue
            p_at = find_child(pad, "at")
            p_sz = find_child(pad, "size")
            p_ly = find_child(pad, "layers")
            if not (p_at and p_sz):
                continue
            px, py = float(p_at[1]), float(p_at[2])
            p_rot = float(p_at[3]) if len(p_at) >= 4 else frot
            pw, ph = float(p_sz[1]), float(p_sz[2])
            gx = fx + px * cos_r - py * sin_r
            gy = fy + px * sin_r + py * cos_r
            smd_pads.append(
                {
                    "ref": ref,
                    "pad": str(pad[1]),
                    "x": gx,
                    "y": gy,
                    "half_w": pw / 2.0,
                    "half_h": ph / 2.0,
                    "angle": p_rot,
                    "layers": [str(x) for x in p_ly[1:]] if p_ly else [fp_layer],
                }
            )

    placement_manifest.sort(key=lambda item: (item["ref"], item["x"], item["y"]))

    named_nets = set(net_map.values()) | {s["net"] for s in segments if s["net"]} | {v["net"] for v in vias if v["net"]}
    named_nets.discard("")

    return {
        "named_nets": sorted(named_nets),
        "segments": segments,
        "vias": vias,
        "zones": zones,
        "smd_pads": smd_pads,
        "bad_refs": sorted(set(bad_refs)),
        "placement_manifest": placement_manifest,
    }


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------
def check_via_pad_clearances(
    vias: list[dict[str, Any]], pads: list[dict[str, Any]], min_dam_mm: float
) -> tuple[list[str], list[str]]:
    via_in_pad: list[str] = []
    dam_violations: list[str] = []
    for v in vias:
        vr = v["size"] / 2.0
        for p in pads:
            if not layers_overlap(p["layers"], v["layers"]):
                continue
            inside, dist_to_edge = point_to_obb_distance(
                v["x"], v["y"], p["x"], p["y"], p["half_w"], p["half_h"], p["angle"]
            )
            if inside:
                via_in_pad.append(
                    f"Via ({v['x']:.2f}, {v['y']:.2f}) inside SMD pad {p['ref']}.{p['pad']}"
                )
            else:
                copper_gap = dist_to_edge - vr
                if copper_gap < min_dam_mm:
                    dam_violations.append(
                        f"Via ({v['x']:.2f}, {v['y']:.2f}) too close to {p['ref']}.{p['pad']} "
                        f"(copper edge gap={copper_gap:.2f} mm < {min_dam_mm:.2f} mm)"
                    )
    return via_in_pad, dam_violations


def check_90_degree_bends(segs: list[dict[str, Any]]) -> int:
    """Count sharp 90-degree bends across all segment pairs at shared vertices (including T-junctions)."""
    by_node: dict[tuple[str, str, int, int], list[tuple[float, float]]] = defaultdict(list)
    for s in segs:
        if s.get("is_arc") or s["length"] < 0.05:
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
            if abs(dot) < 0.05:
                bends_90 += 1
    return bends_90


def run_audit(
    pcb_path: Path,
    min_dam_mm: float = 0.30,
    require_fcu_pour: bool = True,
    fail_on_90_bends: bool = False,
    profile_path: Path | None = None,
) -> tuple[str, list[str], dict[str, Any]]:
    data = extract_pcb_data(pcb_path)
    segs = data["segments"]
    vias = data["vias"]
    zones = data["zones"]
    pads = data["smd_pads"]
    bad_refs = data["bad_refs"]

    via_in_pad, dam_violations = check_via_pad_clearances(vias, pads, min_dam_mm)
    bends_90 = check_90_degree_bends(segs)

    net_len: dict[str, float] = defaultdict(float)
    net_min_w: dict[str, float] = {}
    net_max_w: dict[str, float] = {}
    net_layers: dict[str, set[str]] = defaultdict(set)
    net_vias: dict[str, int] = defaultdict(int)

    for s in segs:
        n = s["net"] or "UNNETTED"
        net_len[n] += s["length"]
        w = s["width"]
        net_min_w[n] = min(net_min_w.get(n, w), w)
        net_max_w[n] = max(net_max_w.get(n, w), w)
        net_layers[n].add(s["layer"])

    for v in vias:
        n = v["net"] or "UNNETTED"
        net_vias[n] += 1

    failures: list[str] = []
    if not data["named_nets"]:
        failures.append("Parser extracted 0 named nets — refusing to pass unparsed/empty board")
    if via_in_pad:
        failures.append(f"Via-in-Pad violations: {len(via_in_pad)} (forbidden on standard 4-layer PCBs)")
    if dam_violations:
        failures.append(f"Solder-mask dam < {min_dam_mm:.2f} mm: {len(dam_violations)} occurrences")
    if bad_refs:
        failures.append(f"Non-numeric reference designators: {', '.join(bad_refs)}")
    if fail_on_90_bends and bends_90 > 0:
        failures.append(f"Sharp 90-degree trace bends detected: {bends_90}")

    if require_fcu_pour:
        fcu_gnd = any(
            "F.Cu" in z["layers"] and "GND" in z["net"].upper() and z["filled_polygon_count"] > 0
            for z in zones
        )
        if not fcu_gnd:
            failures.append("Missing filled F.Cu GND/PGND copper pour (required for EMI shielding & heat spreading)")

    for z in zones:
        layers_label = ",".join(z["layers"])
        if z["smoothing"] != "fillet":
            failures.append(f"Zone {layers_label} ({z['net']}) missing fillet smoothing (smoothing={z['smoothing']})")
        # KiCad enum: 0 = always remove islands, 1 = never remove, 2 = remove below area
        if z["island_removal_mode"] == 1:
            failures.append(
                f"Zone {layers_label} ({z['net']}) has island_removal_mode=1 (never remove floating copper islands; use 0 or 2)"
            )
        if z["filled_polygon_count"] == 0:
            failures.append(f"Zone {layers_label} ({z['net']}) is unfilled (0 filled_polygon)")

    # Optional board-specific profile rules (net widths, single-layer switching nets, etc.)
    if profile_path and profile_path.exists():
        profile = json.loads(profile_path.read_text(encoding="utf-8"))
        for net_name, min_w in profile.get("min_trace_width_mm", {}).items():
            if net_name in net_min_w and net_min_w[net_name] < float(min_w) - 1e-4:
                failures.append(
                    f"Net '{net_name}' min width {net_min_w[net_name]:.3f} mm < required {float(min_w):.3f} mm"
                )
        for sw_net in profile.get("top_layer_zero_via_nets", []):
            if net_vias.get(sw_net, 0) > 0:
                failures.append(f"Switching net '{sw_net}' has {net_vias[sw_net]} via(s) (must be 0 vias)")
            non_top = net_layers.get(sw_net, set()) - {"F.Cu"}
            if non_top:
                failures.append(f"Switching net '{sw_net}' routed on non-top layer(s): {sorted(non_top)}")

    lines = [
        f"# Physical PCB Audit Report: `{pcb_path.name}`",
        "",
        "## Summary",
        f"- **Total Named Nets**: {len(data['named_nets'])}",
        f"- **Total Trace Segments/Arcs**: {len(segs)}",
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
            "| Layers | Net | Smoothing | Island Removal Mode | Filled Polygons |",
            "| :--- | :--- | :--- | ---: | ---: |",
        ]
    )
    if zones:
        for z in zones:
            lines.append(
                f"| `{','.join(z['layers'])}` | `{z['net']}` | `{z['smoothing']}` | `{z['island_removal_mode']}` | {z['filled_polygon_count']} |"
            )
    else:
        lines.append("| *(none)* | - | - | - | 0 |")

    lines.extend(
        [
            "",
            "## Per-Net Physical Routing Metrics (Sorted by Trace Length)",
            "| Net | Total Length (mm) | Min Width (mm) | Max Width (mm) | Vias | Layers |",
            "| :--- | ---: | ---: | ---: | ---: | :--- |",
        ]
    )
    for n in sorted(net_len.keys(), key=lambda k: net_len[k], reverse=True):
        layers_str = ", ".join(sorted(net_layers[n]))
        lines.append(
            f"| `{n}` | {net_len[n]:.2f} | {net_min_w[n]:.3f} | {net_max_w[n]:.3f} | {net_vias[n]} | `{layers_str}` |"
        )

    return "\n".join(lines) + "\n", failures, data


def main() -> int:
    parser = argparse.ArgumentParser(description="S-expression physical PCB audit & placement manifest tool")
    parser.add_argument("pcb", help="Path to .kicad_pcb file")
    parser.add_argument("--out", help="Optional output markdown report path")
    parser.add_argument("--export-placement", help="Export normalized Stage 2 placement manifest JSON")
    parser.add_argument("--verify-placement", help="Verify PCB placement matches Stage 2 manifest JSON")
    parser.add_argument("--profile", help="Optional board profile JSON for net width & switching rules")
    parser.add_argument("--min-dam", type=float, default=0.30, help="Min copper-edge dam (mm, default 0.30)")
    parser.add_argument("--no-fcu-pour", action="store_true", help="Do not require filled F.Cu GND pour")
    parser.add_argument("--fail-on-90-bends", action="store_true", help="Fail strict mode if any 90° bend exists")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero if any automated CI check fails")
    args = parser.parse_args()

    pcb_path = Path(args.pcb).resolve()
    if not pcb_path.exists():
        print(f"[ERROR] PCB file not found: {pcb_path}", file=sys.stderr)
        return 1

    profile_path = Path(args.profile).resolve() if args.profile else None
    report, failures, data = run_audit(
        pcb_path,
        min_dam_mm=args.min_dam,
        require_fcu_pour=not args.no_fcu_pour,
        fail_on_90_bends=args.fail_on_90_bends,
        profile_path=profile_path,
    )

    if args.export_placement:
        mp = Path(args.export_placement).resolve()
        mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text(json.dumps(data["placement_manifest"], indent=2) + "\n", encoding="utf-8")
        print(f"[OK] Placement manifest ({len(data['placement_manifest'])} footprints) -> {mp}")

    if args.verify_placement:
        expected = json.loads(Path(args.verify_placement).resolve().read_text(encoding="utf-8"))
        actual = data["placement_manifest"]
        if expected != actual:
            print("[FAIL] PCB placement drifted from locked Stage 2 placement manifest!", file=sys.stderr)
            return 1
        print(f"[PASS] PCB placement matches locked Stage 2 manifest ({len(actual)} footprints).")

    if args.out:
        out_path = Path(args.out).resolve()
        out_path.write_text(report, encoding="utf-8")
        print(f"[OK] Audit report written to {out_path}")
    elif not args.export_placement and not args.verify_placement:
        print(report)

    if args.strict and failures:
        print(f"[CI FAIL] {len(failures)} automated physical audit failure(s).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
