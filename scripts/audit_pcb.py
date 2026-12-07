#!/usr/bin/env python3
"""
audit_pcb.py — Dependency-free .kicad_pcb parser and board-profile checks (KiCad 9/10).

Complements (does not replace) KiCad DRC. Every board-specific limit comes from
kicad-verif.json; nothing here assumes a particular product, stackup or fab.

Severity:
  FAIL  violates a limit this board declared, or an unusable board. Not waivable.
  WARN  general best practice. Blocks until fixed or waived with a recorded reason.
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

TOKEN_RE = re.compile(r'\s*(?:(\()|(\))|"((?:\\.|[^"\\])*)"|([^\s()"]+))')


def parse_sexpr(text: str) -> list[Any]:
    stack: list[list[Any]] = [[]]
    pos, end = 0, len(text.rstrip())
    while pos < end:
        m = TOKEN_RE.match(text, pos)
        if not m:
            raise ValueError(f"malformed S-expression near byte {pos}")
        pos = m.end()
        if m.group(1):
            new: list[Any] = []
            stack[-1].append(new)
            stack.append(new)
        elif m.group(2):
            if len(stack) == 1:
                raise ValueError("unbalanced ')' in S-expression")
            stack.pop()
        elif m.group(3) is not None:
            stack[-1].append(m.group(3).replace('\\"', '"').replace("\\\\", "\\"))
        else:
            stack[-1].append(m.group(4))
    if len(stack) != 1:
        raise ValueError("truncated S-expression: unclosed '('")
    return stack[0]


def children(node: list[Any], tag: str) -> list[list[Any]]:
    return [c for c in node[1:] if isinstance(c, list) and c and c[0] == tag]


def child(node: list[Any], tag: str) -> list[Any] | None:
    found = children(node, tag)
    return found[0] if found else None


def value(node: list[Any], tag: str, default: str = "") -> str:
    c = child(node, tag)
    return str(c[1]) if c and len(c) > 1 else default


def strip(node: Any, drop: tuple[str, ...]) -> Any:
    if not isinstance(node, list):
        return node
    return [strip(c, drop) for c in node if not (isinstance(c, list) and c and c[0] in drop)]


def load_board(pcb: Path) -> dict[str, Any]:
    roots = parse_sexpr(pcb.read_text(encoding="utf-8"))
    if len(roots) != 1 or not roots[0] or roots[0][0] != "kicad_pcb":
        raise ValueError("not a KiCad PCB file")
    board = roots[0]
    net_map = {str(n[1]): str(n[2]) for n in children(board, "net") if len(n) >= 3}

    def net_of(node: list[Any]) -> str:
        named = child(node, "net_name")
        if named and len(named) > 1:
            return str(named[1])
        n = child(node, "net")
        if not n or len(n) < 2:
            return ""
        if len(n) >= 3:  # KiCad 9 pad: (net 3 "name")
            return str(n[2])
        return net_map.get(str(n[1]), str(n[1]))

    layers_node = child(board, "layers") or ["layers"]
    copper = [str(l[1]) for l in layers_node[1:] if isinstance(l, list) and str(l[1]).endswith(".Cu")]

    segments = []
    for tag in ("segment", "arc"):
        for s in children(board, tag):
            pts = [child(s, k) for k in (("start", "mid", "end") if tag == "arc" else ("start", "end"))]
            if not all(pts):
                continue
            xy = [(float(p[1]), float(p[2])) for p in pts]
            segments.append({
                "start": xy[0], "end": xy[-1], "arc": tag == "arc",
                "length": sum(math.dist(a, b) for a, b in zip(xy, xy[1:])),
                "width": float(value(s, "width", "0")),
                "layer": value(s, "layer"),
                "net": net_of(s),
            })

    vias = []
    for v in children(board, "via"):
        at = child(v, "at")
        ly = child(v, "layers")
        vias.append({
            "x": float(at[1]), "y": float(at[2]),
            "size": float(value(v, "size", "0")), "drill": float(value(v, "drill", "0")),
            "layers": [str(x) for x in ly[1:]] if ly else [],
            "net": net_of(v),
        })

    zones = []
    for z in children(board, "zone"):
        if child(z, "keepout"):
            continue
        ly, lys = child(z, "layer"), child(z, "layers")
        fill = child(z, "fill") or ["fill"]
        zones.append({
            "net": net_of(z),
            "layers": [str(x) for x in (ly or lys or ["", ""])[1:]],
            "island_mode": int(value(fill, "island_removal_mode", "0")),
            "filled_layers": sorted({value(p, "layer") for p in children(z, "filled_polygon")}),
        })

    footprints, pads = {}, []
    drop = ("uuid", "tstamp", "net", "pinfunction", "pintype")
    manifest_fps = []
    for fp in children(board, "footprint"):
        at = child(fp, "at")
        fx, fy = float(at[1]), float(at[2])
        rot = float(at[3]) if len(at) > 3 else 0.0
        ref = next((str(p[2]) for p in children(fp, "property") if p[1] == "Reference"), "")
        attr = child(fp, "attr") or ["attr"]
        footprints[ref] = {"name": str(fp[1]), "side": value(fp, "layer"), "x": fx, "y": fy, "rot": rot % 360,
                           "attr": [str(v) for v in attr[1:]]}
        c, s = math.cos(math.radians(-rot)), math.sin(math.radians(-rot))
        for pad in children(fp, "pad"):
            p_at, size = child(pad, "at"), child(pad, "size")
            px, py = float(p_at[1]), float(p_at[2])
            ly = child(pad, "layers")
            pads.append({
                "ref": ref, "num": str(pad[1]), "type": str(pad[2]), "shape": str(pad[3]),
                "x": fx + px * c - py * s, "y": fy + px * s + py * c,
                "w": float(size[1]), "h": float(size[2]),
                "angle": float(p_at[3]) if len(p_at) > 3 else 0.0,
                "rratio": float(value(pad, "roundrect_rratio", "0.25")),
                "layers": [str(x) for x in ly[1:]] if ly else [],
                "net": net_of(pad),
            })
        edge = [strip(g, drop) for g in fp[1:] if isinstance(g, list) and g and str(g[0]).startswith("fp_")
                and value(g, "layer") == "Edge.Cuts"]
        manifest_fps.append({
            "ref": ref, "name": str(fp[1]), "at": [fx, fy, rot % 360], "side": value(fp, "layer"),
            "pads": sorted((strip(p, drop) for p in children(fp, "pad")), key=json.dumps),
            "edge": sorted(edge, key=json.dumps),
        })

    outline = [strip(g, drop) for g in board[1:] if isinstance(g, list) and g and str(g[0]).startswith("gr_")
               and value(g, "layer") == "Edge.Cuts"]
    keepouts = [strip(z, drop) for z in children(board, "zone") if child(z, "keepout")]
    manifest = {
        "copper_layers": copper,
        "outline": sorted(outline, key=json.dumps),
        "keepouts": sorted(keepouts, key=json.dumps),
        "footprints": sorted(manifest_fps, key=lambda f: json.dumps([f["ref"], f["at"]])),
    }
    return {"copper": copper, "segments": segments, "vias": vias, "zones": zones,
            "pads": pads, "footprints": footprints, "manifest": manifest}


def pad_core(pad: dict[str, Any]) -> tuple[list[tuple[float, float]], float]:
    """A pad as a convex core polygon grown by a corner radius (rect, roundrect, circle, oval)."""
    hw, hh = pad["w"] / 2, pad["h"] / 2
    r = {"circle": min(hw, hh), "oval": min(hw, hh),
         "roundrect": pad.get("rratio", 0.25) * min(pad["w"], pad["h"])}.get(pad["shape"], 0.0)
    a = math.radians(pad["angle"])
    c, s = math.cos(a), math.sin(a)
    corners = [(-(hw - r), -(hh - r)), (hw - r, -(hh - r)), (hw - r, hh - r), (-(hw - r), hh - r)]
    return [(pad["x"] + x * c + y * s, pad["y"] - x * s + y * c) for x, y in corners], r


def _point_segment(p: tuple, a: tuple, b: tuple) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = 0.0 if n == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


def _edges(poly: list) -> list:
    return list(zip(poly, poly[1:] + poly[:1]))


def _inside(p: tuple, poly: list) -> bool:
    cross = [(b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) for a, b in _edges(poly)]
    return all(v > 1e-12 for v in cross) or all(v < -1e-12 for v in cross)


def pad_edge_distance(x: float, y: float, pad: dict[str, Any]) -> float:
    """Signed distance from a point to a pad outline (negative = inside)."""
    poly, r = pad_core(pad)
    d = min(_point_segment((x, y), a, b) for a, b in _edges(poly))
    return (-d if _inside((x, y), poly) else d) - r


def pad_gap(p: dict[str, Any], q: dict[str, Any]) -> float:
    """Copper edge-to-edge distance between two pads (0 if they touch or overlap)."""
    (a, ra), (b, rb) = pad_core(p), pad_core(q)
    if any(_inside(v, b) for v in a) or any(_inside(v, a) for v in b):
        return 0.0
    d = min([_point_segment(v, e, f) for v in a for e, f in _edges(b)]
            + [_point_segment(v, e, f) for v in b for e, f in _edges(a)])
    return max(d - ra - rb, 0.0)


def finding(sev: str, fid: str, msg: str) -> dict[str, str]:
    return {"severity": sev, "id": fid, "message": msg}


def placement_checks(board: dict[str, Any], profile: dict[str, Any]) -> list[dict[str, str]]:
    out = []
    by_pin: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p in board["pads"]:
        by_pin[f"{p['ref']}.{p['num']}"].append(p)
    for rule in profile.get("pad_distance_rules", []):
        a, b, limit = rule["from"], rule["to"], float(rule["max_mm"])
        if not by_pin.get(a) or not by_pin.get(b):
            out.append(finding("FAIL", f"pad_distance:{a}:{b}", f"pad not found for rule {a} -> {b}"))
            continue
        nets_a, nets_b = {p.get("net") for p in by_pin[a]}, {q.get("net") for q in by_pin[b]}
        if not nets_a & nets_b and not rule.get("different_nets"):
            out.append(finding("FAIL", f"pad_distance:{a}:{b}",
                               f"{a} and {b} are on different nets; wrong pin in the rule? (or set different_nets)"))
            continue
        dist = min(pad_gap(p, q) for p in by_pin[a] for q in by_pin[b])
        if dist > limit:
            out.append(finding("FAIL", f"pad_distance:{a}:{b}", f"{a} -> {b} is {dist:.2f} mm > {limit} mm"))
    return out


def sharp_angles(segments: list[dict[str, Any]], limit_deg: float) -> list[tuple[str, str, float, float]]:
    """Bends sharper than limit_deg; at 3+ way junctions only acute branches (a square tee is normal)."""
    nodes: dict[tuple, list[float]] = defaultdict(list)
    for s in segments:
        if s["arc"] or s["length"] < 1e-3:
            continue
        for a, b in ((s["start"], s["end"]), (s["end"], s["start"])):
            heading = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
            nodes[(s["net"], s["layer"], round(a[0], 3), round(a[1], 3))].append(heading)
    out = []
    for (net, _layer, x, y), headings in nodes.items():
        angles = [abs((p - q + 180) % 360 - 180) for i, p in enumerate(headings) for q in headings[i + 1:]]
        limit = limit_deg if len(headings) == 2 else min(limit_deg, 90)
        if angles and min(angles) < limit - 0.5:
            out.append((net, _layer, x, y))
    return out


def routing_checks(board: dict[str, Any], profile: dict[str, Any]) -> list[dict[str, str]]:
    out = placement_checks(board, profile)
    copper, zones = board["copper"], board["zones"]
    if not board["pads"] or not copper:
        out.append(finding("FAIL", "parse:empty", "no pads or copper layers parsed"))

    # Reference/ground pour: expected on every copper layer unless a reason is recorded.
    grounds = set(profile.get("ground_nets", []))
    all_nets = {p["net"] for p in board["pads"]} | {z["net"] for z in zones}
    for g in sorted(grounds - all_nets):
        out.append(finding("FAIL", f"ground_net:{g}", f"declared ground net '{g}' does not exist"))
    for layer in copper:
        if not any(z["net"] in grounds and layer in z["filled_layers"] for z in zones):
            out.append(finding("WARN", f"pour_missing:{layer}",
                               f"{layer} has no filled ground pour (waive with a reason: antenna/sensing keepout, "
                               "isolation, impedance control, dedicated power plane, ...)"))
    for req in profile.get("required_pours", []):
        if not any(z["net"] == req["net"] and req["layer"] in z["filled_layers"] for z in zones):
            out.append(finding("FAIL", f"required_pour:{req['layer']}:{req['net']}",
                               f"required pour {req['net']} on {req['layer']} is missing or unfilled"))
    for z in zones:
        label = f"{','.join(z['layers'])}:{z['net']}"
        if not z["filled_layers"]:
            out.append(finding("FAIL", f"zone_unfilled:{label}", f"zone {label} has no filled copper"))
        if z["island_mode"] == 1:
            out.append(finding("WARN", f"islands_kept:{label}", f"zone {label} never removes unconnected islands"))

    # Per-net limits declared by the board.
    for net, rule in profile.get("net_rules", {}).items():
        segs = [s for s in board["segments"] if s["net"] == net]
        vias = [v for v in board["vias"] if v["net"] == net]
        if net not in all_nets:
            out.append(finding("FAIL", f"net_rule:{net}", f"net_rules names unknown net '{net}'"))
            continue
        if "min_width_mm" in rule:
            narrow = [s for s in segs if s["width"] < rule["min_width_mm"] - 1e-6]
            # Declared exceptions: pin escapes, low-current sense branches. Each has its own bounds and reason.
            for ex in rule.get("narrow_exceptions", []):
                covered = [s for s in narrow if s["width"] >= ex["min_width_mm"] - 1e-6
                           and s["layer"] in ex.get("layers", [s["layer"]])]
                if str(ex.get("reason", "")).strip() and sum(s["length"] for s in covered) <= ex["max_total_length_mm"]:
                    narrow = [s for s in narrow if s not in covered]
            if narrow:
                out.append(finding("FAIL", f"net_width:{net}",
                                   f"{net} has {sum(s['length'] for s in narrow):.2f} mm below {rule['min_width_mm']} mm "
                                   f"(narrowest {min(s['width'] for s in narrow)})"))
        if "layers" in rule:
            bad = {s["layer"] for s in segs} - set(rule["layers"])
            if bad:
                out.append(finding("FAIL", f"net_layers:{net}", f"{net} routed on {sorted(bad)}"))
        if "max_vias" in rule and len(vias) > rule["max_vias"]:
            out.append(finding("FAIL", f"net_vias:{net}", f"{net} has {len(vias)} vias > {rule['max_vias']}"))
        length = sum(s["length"] for s in segs)
        if "max_length_mm" in rule and length > rule["max_length_mm"]:
            out.append(finding("FAIL", f"net_length:{net}", f"{net} is {length:.2f} mm > {rule['max_length_mm']} mm"))

    # Optional house style: no bends or branches sharper than the declared angle.
    if profile.get("min_trace_angle_deg"):
        for net, layer, x, y in sharp_angles(board["segments"], profile["min_trace_angle_deg"]):
            if any(p["net"] == net and (layer in p["layers"] or "*.Cu" in p["layers"])
                   and pad_edge_distance(x, y, p) <= 0 for p in board["pads"]):
                continue  # hidden inside the pad copper
            out.append(finding("WARN", f"trace_angle:{net}", f"{net} on {layer} has a sharp angle at ({x},{y})"))

    # Via drill opening on a solderable SMD land. Allowed only if the fab process fills/caps it.
    policy = profile.get("via_in_pad", "forbid")
    gap_min = profile.get("min_via_to_pad_gap_mm")
    for v in board["vias"]:
        for p in board["pads"]:
            outer = [l for l in ("F.Cu", "B.Cu") if l in p["layers"] or "*.Cu" in p["layers"]]
            through = set(v["layers"]) >= {"F.Cu", "B.Cu"}
            if p["type"] != "smd" or not outer or not (through or set(outer) & set(v["layers"])):
                continue
            d = pad_edge_distance(v["x"], v["y"], p)
            where = f"{p['ref']}.{p['num']}"
            if d < v["drill"] / 2 and policy != "allow_filled_capped":
                out.append(finding("WARN" if p["shape"] == "custom" else "FAIL", f"via_in_pad:{where}",
                                   f"via at ({v['x']:.2f},{v['y']:.2f}) drill overlaps SMD pad {where}"))
            elif gap_min is not None and d >= v["drill"] / 2 and d - v["size"] / 2 < gap_min:
                out.append(finding("WARN", f"via_pad_gap:{where}",
                                   f"via copper to pad {where} gap {d - v['size'] / 2:.2f} < {gap_min} mm"))
    return out


def metrics_report(pcb: Path, board: dict[str, Any], findings: list[dict[str, str]]) -> str:
    stats: dict[str, dict[str, Any]] = defaultdict(lambda: {"len": 0.0, "w": [], "vias": 0, "layers": set()})
    for s in board["segments"]:
        e = stats[s["net"]]
        e["len"] += s["length"]
        e["w"].append(s["width"])
        e["layers"].add(s["layer"])
    for v in board["vias"]:
        stats[v["net"]]["vias"] += 1
    lines = [f"# PCB audit: `{pcb.name}`", "",
             f"Copper layers: {', '.join(board['copper'])} / segments: {len(board['segments'])} / "
             f"vias: {len(board['vias'])} / zones: {len(board['zones'])}", "", "## Findings"]
    lines += [f"- [{f['severity']}] `{f['id']}` {f['message']}" for f in findings] or ["- none"]
    lines += ["", "## Per-net metrics (advisory)", "| Net | Length mm | Min W | Max W | Vias | Layers |",
              "| :-- | --: | --: | --: | --: | :-- |"]
    for net, e in sorted(stats.items(), key=lambda kv: -kv[1]["len"]):
        w = e["w"] or [0]
        lines.append(f"| `{net}` | {e['len']:.2f} | {min(w)} | {max(w)} | {e['vias']} | {', '.join(sorted(e['layers']))} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="Advisory PCB report. Gating is done by ci_verify.py.")
    ap.add_argument("pcb", type=Path)
    ap.add_argument("--profile", type=Path, help="kicad-verif.json")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--strict", action="store_true", help="exit 1 on any FAIL or WARN (waivers not applied)")
    args = ap.parse_args()
    profile = json.loads(args.profile.read_text(encoding="utf-8")) if args.profile else {}
    board = load_board(args.pcb)
    findings = routing_checks(board, profile)
    report = metrics_report(args.pcb, board, findings)
    if args.out:
        args.out.write_text(report, encoding="utf-8")
    else:
        print(report)
    return 1 if args.strict and findings else 0


if __name__ == "__main__":
    sys.exit(main())
