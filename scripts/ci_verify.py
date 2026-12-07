#!/usr/bin/env python3
"""
ci_verify.py — Deterministic checks for one stage of a project described by <dir>/kicad-verif.json.

Always verifies the previous gates first. Writes <dir>/.kicad-verif/ci_stage_N.json with every
input hash and finding. Any unexpected condition (tool error, odd report, missing file) is a FAIL.
Set KICAD_CLI to override the kicad-cli executable.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from fnmatch import fnmatchcase
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_pcb as pcbmod  # noqa: E402
import gate_check as gate  # noqa: E402

RISKS = (
    "power_input_protection", "power_sequencing_boot_state", "decoupling_bulk_inrush",
    "part_derating_thermal", "switching_converter_layout", "analog_stability_sensing",
    "esd_exposed_ports", "clock_oscillator", "controlled_impedance_diffpair",
    "return_path_reference", "insulation_creepage", "rf_antenna", "mechanical_fit",
    "test_bringup", "dfm_dfa_fab_capability",
)
PLACEHOLDER_RE = re.compile(r"\b(VERIFY_\w*|TBD|TODO|PLACEHOLDER|UNKNOWN|XXX+)\b", re.IGNORECASE)
F = pcbmod.finding
# Rules whose zero/low value makes DRC "clean" on unmanufacturable copper.
REQUIRED_FAB_RULES = (
    "min_clearance", "min_copper_edge_clearance", "min_track_width",
    "min_through_hole_diameter", "min_via_diameter",
)


def fab_rule_findings(project: dict, minimums: dict) -> list[dict]:
    """KiCad DRC only enforces what Board Setup says; compare it with what the fab can build."""
    rules = project.get("board", {}).get("design_settings", {}).get("rules", {})
    classes = project.get("net_settings", {}).get("classes", [])
    out = []
    for key, wanted in minimums.items():
        have = rules.get(key)
        if key == "min_clearance" and classes:  # net class clearances also enforce spacing
            have = max(have or 0, min(c.get("clearance", 0) for c in classes))
        if have is None or have < wanted - 1e-9:
            out.append(F("FAIL", f"board_setup:{key}", f"Board Setup {key}={have} is looser than fab minimum {wanted}"))
    return out


def cpl_findings(rows: list[dict], footprints: dict, release: dict) -> list[dict]:
    """Every SMD footprint must be in the CPL at the position, angle and side it has on the board."""
    origin = release.get("cpl_origin")
    if not (isinstance(origin, list) and len(origin) == 2 and all(isinstance(v, (int, float)) for v in origin)):
        return [F("FAIL", "cpl:origin", "declare release.cpl_origin: board [x, y] of the CPL's (0,0); CPL Y points up")]
    offsets = release.get("cpl_rotation_offsets", {})
    wanted = {r: f for r, f in footprints.items()
              if "smd" in f["attr"] and not {"exclude_from_pos_files", "dnp"} & set(f["attr"])}
    out, seen = [], set()
    for row in rows:
        try:
            ref = row["Designator"].strip()
            x, y = (float(row[k].strip().removesuffix("mm")) for k in ("Mid X", "Mid Y"))
            rot, side = float(row["Rotation"]), row["Layer"].strip().lower()
        except (KeyError, ValueError, AttributeError) as exc:
            return [F("FAIL", "cpl:format", f"CPL needs Designator, Mid X, Mid Y, Layer, Rotation in mm: {exc}")]
        if ref in seen:
            out.append(F("FAIL", f"cpl:duplicate:{ref}", f"{ref} appears twice"))
        seen.add(ref)
        fp = footprints.get(ref)
        if not fp:
            out.append(F("FAIL", f"cpl:extra:{ref}", f"{ref} is not on the board"))
            continue
        bx, by = origin[0] + x, origin[1] - y
        if abs(bx - fp["x"]) > 0.01 or abs(by - fp["y"]) > 0.01:
            out.append(F("FAIL", f"cpl:position:{ref}", f"{ref} CPL places it at board ({bx:.3f},{by:.3f}), "
                         f"board has ({fp['x']:.3f},{fp['y']:.3f})"))
        if abs((rot - fp["rot"] - offsets.get(ref, 0) + 180) % 360 - 180) > 0.1:
            out.append(F("FAIL", f"cpl:rotation:{ref}", f"{ref} CPL rotation {rot}, board {fp['rot']} "
                         f"(declare assembler corrections in release.cpl_rotation_offsets)"))
        if side.startswith("b") != (fp["side"] == "B.Cu"):
            out.append(F("FAIL", f"cpl:side:{ref}", f"{ref} CPL side '{side}', board {fp['side']}"))
    out += [F("FAIL", f"cpl:missing:{r}", f"SMD footprint {r} is not in the CPL") for r in sorted(set(wanted) - seen)]
    return out


class Check:
    def __init__(self, root: Path, stage: int, review: bool = False):
        self.root, self.stage, self.review = root, stage, review
        self.findings: list[dict[str, str]] = []
        self.files: dict[str, str | None] = {}
        self.profile: dict = {}

    def fail(self, fid: str, msg: str) -> None:
        self.findings.append(F("FAIL", fid, msg))

    def track(self, key: str) -> None:
        self.files[key] = gate.hash_entry(self.root, key)

    def need(self, name: str | None, what: str) -> Path:
        if not name:
            raise RuntimeError(f"kicad-verif.json does not declare {what}")
        path = (self.root / name).resolve()
        if not path.is_relative_to(self.root) or not path.is_file() or not path.stat().st_size:
            raise RuntimeError(f"{what} missing, empty or outside the project: {name}")
        self.track(path.relative_to(self.root).as_posix())
        return path

    def cli(self, *args: str) -> None:
        exe = os.environ.get("KICAD_CLI") or shutil.which("kicad-cli")
        if not exe:
            raise RuntimeError("kicad-cli not found (set KICAD_CLI)")
        res = subprocess.run([exe, *args], capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"kicad-cli {' '.join(args[:3])} exited {res.returncode}: {res.stderr.strip()[-400:]}")

    # ---------------------------------------------------------------- inputs
    def sheets(self, sch: Path) -> None:
        for name in re.findall(r'\(property "Sheetfile" "([^"]+)"', sch.read_text(encoding="utf-8")):
            sub = self.need(os.path.relpath(sch.parent / name, self.root), "hierarchical sheet")
            self.sheets(sub)

    def schematic(self) -> Path:
        sch = self.need(self.profile.get("schematic"), "schematic")
        self.sheets(sch)
        return sch

    def netlist(self, sch: Path) -> tuple[dict, dict]:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "n.net"
            self.cli("sch", "export", "netlist", "-o", str(out), str(sch))
            root = pcbmod.parse_sexpr(out.read_text(encoding="utf-8"))[0]
        comps = {}
        for c in pcbmod.children(pcbmod.child(root, "components") or ["x"], "comp"):
            props = {pcbmod.value(p, "name") for p in pcbmod.children(c, "property")}
            comps[pcbmod.value(c, "ref")] = {"footprint": pcbmod.value(c, "footprint"), "props": props}
        pins = {}
        for n in pcbmod.children(pcbmod.child(root, "nets") or ["x"], "net"):
            for node in pcbmod.children(n, "node"):
                pins[(pcbmod.value(node, "ref"), pcbmod.value(node, "pin"))] = pcbmod.value(n, "name")
        if not comps:
            raise RuntimeError("schematic netlist has no components")
        return comps, pins

    def netlist_vs_board(self, comps: dict, pins: dict, board: dict) -> None:
        """Independent parity proof: does not rely on KiCad finding the schematic by file name."""
        pad_nets: dict[tuple[str, str], set[str]] = {}
        for p in board["pads"]:
            pad_nets.setdefault((p["ref"], p["num"]), set()).add(p["net"])
        for ref, c in comps.items():
            if "exclude_from_board" in c["props"]:
                continue
            fp = board["footprints"].get(ref)
            if not fp:
                self.fail(f"netlist:missing:{ref}", f"{ref} is in the schematic but not on the board")
            elif c["footprint"] and c["footprint"].split(":")[-1] != fp["name"].split(":")[-1]:
                self.fail(f"netlist:footprint:{ref}", f"{ref} footprint {fp['name']} != schematic {c['footprint']}")
        for (ref, pin), net in pins.items():
            if ref not in board["footprints"]:
                continue
            got = pad_nets.get((ref, pin))
            if got is None:
                self.fail(f"netlist:nopad:{ref}.{pin}", f"{ref} has no pad {pin}")
            elif got != {net} and not (net.startswith("unconnected-") and got == {""}):
                self.fail(f"netlist:net:{ref}.{pin}", f"{ref}.{pin} board net {sorted(got)} != schematic '{net}'")

    # ---------------------------------------------------------------- checks
    def bom(self, name: str | None, comps: dict) -> None:
        path = self.need(name, "BOM")
        cfg = self.profile.get("bom_columns", {})
        ref_col, required = cfg.get("reference", "Reference"), cfg.get("required", ["MPN"])
        with path.open(encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.DictReader(fh))
        listed: set[str] = set()
        for i, row in enumerate(rows, 2):
            if ref_col not in row or any(c not in row for c in required):
                raise RuntimeError(f"BOM needs columns {[ref_col, *required]} (see bom_columns)")
            listed.update(r for r in re.split(r"[,\s]+", row[ref_col] or "") if r)
            for col in required:
                if not (row[col] or "").strip():
                    self.fail(f"bom:empty:{i}", f"BOM line {i}: '{col}' is empty")
            hit = PLACEHOLDER_RE.search(" ".join(str(v) for v in row.values()))
            if hit:
                self.fail(f"bom:placeholder:{i}", f"BOM line {i}: placeholder '{hit.group(0)}'")
        wanted = {r for r, c in comps.items() if "exclude_from_bom" not in c["props"] and "dnp" not in c["props"]}
        for ref in sorted(wanted - listed):
            self.fail(f"bom:missing:{ref}", f"{ref} is not covered by the BOM (list every reference, no ranges)")
        for ref in sorted(listed - set(comps)):
            self.fail(f"bom:extra:{ref}", f"BOM lists {ref} which is not in the schematic")

    def kicad_report(self, kind: str, target: Path, parity: bool = False, allow_unconnected: bool = False) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "r.json"
            if kind == "erc":
                self.cli("sch", "erc", "--format", "json", "--severity-all", "-o", str(out), str(target))
            else:
                extra = ["--schematic-parity"] if parity else []
                self.cli("pcb", "drc", "--format", "json", "--severity-all", "--all-track-errors",
                         "--refill-zones", *extra, "-o", str(out), str(target))
            data = json.loads(out.read_text(encoding="utf-8"))
        keys = ("sheets",) if kind == "erc" else ("violations", "unconnected_items", "schematic_parity")
        if any(k not in data for k in keys):
            raise RuntimeError(f"unexpected {kind} report shape; refusing to treat it as clean")
        if kind == "erc":
            items = [v for s in data["sheets"] for v in s.get("violations", [])]
        else:
            items = data["violations"] + (data["schematic_parity"] if parity else [])
        for v in items:
            sev = "FAIL" if v.get("severity") == "error" and not v.get("excluded") else "WARN"
            self.findings.append(F(sev, f"{kind}:{v.get('type')}", v.get("description", "")))
        if kind == "drc" and not allow_unconnected and data["unconnected_items"]:
            self.fail("drc:unconnected_items", f"{len(data['unconnected_items'])} unconnected item(s)")
        for ig in data.get("ignored_checks", []):
            self.findings.append(F("WARN", f"ignored:{ig.get('key')}", f"{kind} check disabled: {ig.get('description')}"))

    def apply_waivers(self) -> list[dict]:
        waivers = []
        for s in range(self.stage + 1):
            path = self.root / "waivers" / f"stage-{s}.json"
            if path.is_file():
                waivers += json.loads(path.read_text(encoding="utf-8"))
        self.track(f"waivers/stage-{self.stage}.json")
        for w in waivers:
            if not w.get("id") or not str(w.get("reason", "")).strip() or not str(w.get("approved_by", "")).strip():
                self.fail("waiver:incomplete", f"waiver needs id, reason, approved_by: {w}")
        for f in self.findings:
            if f["severity"] == "WARN":
                hit = next((w for w in waivers if fnmatchcase(f["id"], w.get("id", ""))), None)
                if hit:
                    f["severity"] = "WAIVED"
                    f["message"] += f" — waived: {hit.get('reason')}"
        return self.findings

    # ---------------------------------------------------------------- stages
    def run(self) -> None:
        if self.stage and not self.review:
            errors = gate.chain_errors(self.root, self.stage - 1)
            if errors:
                raise RuntimeError(f"previous gate invalid: {errors[0]}")
        profile_path = self.need("kicad-verif.json", "board profile")
        self.profile = json.loads(profile_path.read_text(encoding="utf-8"))
        pro = self.profile.get("project")
        getattr(self, f"stage{self.stage}")(pro)

    def stage0(self, pro: str | None) -> None:
        self.need(self.profile.get("requirements"), "requirements document")
        risks = self.profile.get("risks", {})
        for key in RISKS:
            r = risks.get(key, {})
            if not isinstance(r.get("applies"), bool) or not str(r.get("note", "")).strip():
                self.fail(f"risk:{key}", f"decide risks.{key}: applies true/false plus a note (limits or why not)")
        if not self.profile.get("ground_nets"):
            self.fail("profile:ground_nets", "declare ground_nets (reference net names)")
        for key in REQUIRED_FAB_RULES:
            value = self.profile.get("fab_minimums", {}).get(key)
            if not isinstance(value, (int, float)) or value <= 0:
                self.fail(f"profile:fab_minimums:{key}", f"declare fab_minimums.{key} (mm) from the fab's capability page")

        if not str(self.profile.get("fab_process", "")).strip():
            self.fail("profile:fab_process", "state the fab process (layers, copper weight, finish) and capability URL")

    def stage1(self, pro: str | None) -> None:
        self.need(pro, "project (.kicad_pro)")
        self.files.pop(pro, None)
        self.track(f"{pro}#erc")
        sch = self.schematic()
        self.kicad_report("erc", sch)
        comps, _ = self.netlist(sch)
        self.bom(self.profile.get("bom"), comps)

    def board_setup(self, pro: str) -> None:
        project = json.loads((self.root / pro).read_text(encoding="utf-8"))
        self.findings += fab_rule_findings(project, self.profile.get("fab_minimums", {}))

    def board_inputs(self) -> tuple[Path, Path, dict]:
        sch = self.schematic()
        pcb = self.need(self.profile.get("pcb"), "pcb")
        return sch, pcb, pcbmod.load_board(pcb)

    def stage2(self, pro: str | None) -> None:
        self.need(pro, "project (.kicad_pro)")
        self.files.pop(pro, None)
        self.track(f"{pro}#board,net_settings")
        self.board_setup(pro)
        self.track(str(Path(pro).with_suffix(".kicad_dru")))
        sch, pcb, board = self.board_inputs()
        # The PCB itself keeps changing during routing; stage 2 locks its placement manifest instead.
        self.files.pop(pcb.relative_to(self.root).as_posix(), None)
        comps, pins = self.netlist(sch)
        self.netlist_vs_board(comps, pins, board)
        self.kicad_report("drc", pcb, allow_unconnected=True)
        self.findings += pcbmod.placement_checks(board, self.profile)
        manifest = self.root / gate.STATE / "stage-2-placement.json"
        if self.review:
            return  # never create or overwrite a baseline in review mode
        manifest.write_text(json.dumps(board["manifest"], indent=1, sort_keys=True) + "\n", encoding="utf-8")
        self.track(f"{gate.STATE}/{manifest.name}")

    def stage3(self, pro: str | None, parity: bool = False) -> tuple[dict, Path, dict]:
        self.need(pro, "project (.kicad_pro)")
        self.files.pop(pro, None)  # GUI rewrites cosmetic keys; hash only what affects checks
        self.track(f"{pro}#board,net_settings,erc")
        self.board_setup(pro)
        dru = str(Path(pro).with_suffix(".kicad_dru"))
        self.track(dru)
        sch, pcb, board = self.board_inputs()
        if parity and (sch.with_suffix("") != pcb.with_suffix("") or Path(pro).stem != pcb.stem):
            self.fail("parity:names", "KiCad parity needs .kicad_sch/.kicad_pcb/.kicad_pro with the same name and folder")
        comps, pins = self.netlist(sch)
        self.netlist_vs_board(comps, pins, board)
        self.kicad_report("drc", pcb, parity=parity)
        self.findings += pcbmod.routing_checks(board, self.profile)
        locked = self.root / gate.STATE / "stage-2-placement.json"
        if self.review:
            pass  # no approved placement baseline exists for a retrospective review
        elif json.loads(locked.read_text(encoding="utf-8")) != json.loads(json.dumps(board["manifest"])):
            self.fail("placement:drift", "outline/keepouts/footprints differ from the locked stage 2 manifest")
        report = self.root / gate.STATE / f"audit_stage_{self.stage}_pcb.md"
        report.write_text(pcbmod.metrics_report(pcb, board, self.findings), encoding="utf-8")
        return comps, pcb, board

    def stage4(self, pro: str | None) -> None:
        comps, pcb, board = self.stage3(pro, parity=True)
        release = self.profile.get("release", {})
        self.bom(release.get("bom") or self.profile.get("bom"), comps)
        if release.get("assembly", False):
            with self.need(release.get("cpl"), "placement (CPL) file").open(encoding="utf-8-sig", newline="") as fh:
                self.findings += cpl_findings(list(csv.DictReader(fh)), board["footprints"], release)
        self.need(release.get("fab_notes"), "fab notes (stackup, copper, finish, via treatment)")
        fab = self.root / gate.STATE / "fab"  # owned by this tool; never a user folder
        shutil.rmtree(fab, ignore_errors=True)
        fab.mkdir()
        self.cli("pcb", "export", "gerbers", "--check-zones", "-o", f"{fab}/", str(pcb))
        self.cli("pcb", "export", "drill", "--excellon-separate-th", "-o", f"{fab}/", str(pcb))
        outputs = sorted(p for p in fab.iterdir() if p.is_file())
        if not outputs:
            self.fail("release:fab", "no fabrication outputs were generated")
        for p in outputs:
            self.track(f"{gate.STATE}/fab/{p.name}")
        for name in release.get("extra_files", []):
            self.need(name, "release file")


def main() -> int:
    ap = argparse.ArgumentParser(description="kicad-verif deterministic stage checks")
    ap.add_argument("--dir", type=Path, required=True, help="project directory containing kicad-verif.json")
    ap.add_argument("--stage", type=int, required=True, choices=range(5))
    ap.add_argument("--review", action="store_true",
                    help="audit an existing board: skip gate checks; the report cannot be used to lock")
    args = ap.parse_args()
    root = args.dir.resolve()
    (root / gate.STATE).mkdir(parents=True, exist_ok=True)
    check = Check(root, args.stage, args.review)
    try:
        check.run()
    except Exception as exc:  # fail closed
        check.fail("ci:error", f"{type(exc).__name__}: {exc}")
    findings = check.apply_waivers()
    status = "FAIL" if any(f["severity"] in ("FAIL", "WARN") for f in findings) else "PASS"
    report = {"stage": args.stage, "mode": "review" if args.review else "gate", "status": status, "timestamp": datetime.now(timezone.utc).isoformat(),
              "inputs_digest": gate.digest(check.files), "files": check.files, "findings": findings}
    out = gate.ci_path(root, args.stage)
    if args.review:
        out = out.with_name(f"review_stage_{args.stage}.json")
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    shown = [f for f in findings if f["severity"] != "WAIVED"]
    for f in shown[:60]:
        print(f"  [{f['severity']}] {f['id']}: {f['message']}")
    if len(shown) > 60:
        print(f"  ... {len(shown) - 60} more in {out}")
    print(f"[CI {status}] stage {args.stage} — INPUTS: {report['inputs_digest']}")
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
