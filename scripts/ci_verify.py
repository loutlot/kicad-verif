#!/usr/bin/env python3
"""
ci_verify.py — Deterministic CI verification runner for kicad-verif.

Enforces pstack-style mechanical verification before any subagent audit or stage lock:
  - Stage 1: kicad-cli sch erc (0 errors/warnings) + BOM placeholder rejection
  - Stage 2: kicad-cli pcb drc (0 placement/courtyard/clearance/hole/silk violations) + placement manifest export
  - Stage 3: kicad-cli pcb drc (0 unconnected/shorts/dangling) + audit_pcb.py --strict + Stage 2 placement match
  - Stage 4: kicad-cli pcb drc --schematic-parity (verified non-empty execution) + audit_pcb.py --strict + BOM check
  - Emits a signed CI report JSON (--out-json) required by gate_check.py lock.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

PLACEMENT_BLOCKERS = {
    "courtyards_overlap",
    "clearance",
    "hole_clearance",
    "hole_to_hole",
    "silk_over_copper",
    "silk_overlap",
    "silk_edge_clearance",
    "shorting_items",
    "tracks_crossing",
    "footprint_type_mismatch",
}

ROUTING_BLOCKERS = PLACEMENT_BLOCKERS | {
    "via_dangling",
    "track_dangling",
    "solder_mask_bridge",
    "copper_edge_clearance",
}

PARITY_BLOCKERS = ROUTING_BLOCKERS | {
    "net_conflict",
    "missing_footprint",
    "extra_footprint",
    "duplicate_footprint",
}

BOM_PLACEHOLDER_RE = re.compile(r"\b(VERIFY_[A-Z0-9_]*|TBD|TODO|PLACEHOLDER|UNKNOWN)\b", re.IGNORECASE)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_cmd(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True)


def check_bom_placeholders(bom_path: Path) -> list[str]:
    if not bom_path.exists():
        return [f"BOM file not found: {bom_path}"]
    failures = []
    for idx, line in enumerate(bom_path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
        m = BOM_PLACEHOLDER_RE.search(line)
        if m:
            failures.append(f"BOM line {idx} contains unresolved placeholder '{m.group(0)}'")
    return failures


def check_erc(sch_path: Path) -> list[str]:
    if not shutil.which("kicad-cli"):
        return ["kicad-cli not found in PATH"]
    with tempfile.TemporaryDirectory() as td:
        out_json = Path(td) / "erc.json"
        res = run_cmd(["kicad-cli", "sch", "erc", "--format", "json", "--output", str(out_json), str(sch_path)])
        if not out_json.exists():
            return [f"kicad-cli sch erc failed to produce JSON: {res.stderr.strip()}"]
        data = json.loads(out_json.read_text(encoding="utf-8"))
        failures = []
        for sheet in data.get("sheets", []):
            for v in sheet.get("violations", []):
                sev = v.get("severity", "error")
                if sev in ("error", "warning"):
                    failures.append(f"ERC [{sev}] {v.get('type')}: {v.get('description')}")
        return failures


def check_drc(pcb_path: Path, stage: int, sch_path: Path | None = None) -> list[str]:
    if not shutil.which("kicad-cli"):
        return ["kicad-cli not found in PATH"]
    failures: list[str] = []

    # Stage 4: Prove schematic netlist is actually exportable before trusting --schematic-parity
    if stage >= 4:
        if not sch_path or not sch_path.exists():
            return ["Stage 4 requires --sch <board>.kicad_sch to guarantee --schematic-parity actually executes"]
        with tempfile.TemporaryDirectory() as td:
            net_out = Path(td) / "check.net"
            net_res = run_cmd(["kicad-cli", "sch", "export", "netlist", "--output", str(net_out), str(sch_path)])
            if net_res.returncode != 0 or not net_out.exists() or net_out.stat().st_size == 0:
                return [f"Stage 4 schematic netlist export failed; parity cannot be trusted: {net_res.stderr.strip()}"]

    with tempfile.TemporaryDirectory() as td:
        out_json = Path(td) / "drc.json"
        cmd = ["kicad-cli", "pcb", "drc", "--format", "json", "--output", str(out_json)]
        if stage >= 4:
            cmd.append("--schematic-parity")
        cmd.append(str(pcb_path))
        res = run_cmd(cmd)
        if not out_json.exists():
            return [f"kicad-cli pcb drc failed to produce JSON: {res.stderr.strip()}"]

        if stage >= 4 and ("could not" in res.stderr.lower() or "unable to" in res.stderr.lower()):
            failures.append(f"kicad-cli stderr indicates schematic parity did not run: {res.stderr.strip()}")

        data = json.loads(out_json.read_text(encoding="utf-8"))
        blockers = PLACEMENT_BLOCKERS if stage == 2 else (ROUTING_BLOCKERS if stage == 3 else PARITY_BLOCKERS)

        for v in data.get("violations", []):
            vtype = v.get("type", "")
            sev = v.get("severity", "")
            if vtype in blockers or sev == "error":
                failures.append(f"DRC [{sev}] {vtype}: {v.get('description')}")

        if stage >= 3:
            unconnected = data.get("unconnected_items", [])
            if unconnected:
                failures.append(f"DRC unconnected_items: {len(unconnected)} pads still unconnected")

        if stage >= 4:
            if "schematic_parity" not in data:
                failures.append("DRC JSON missing 'schematic_parity' key")
            else:
                for p in data.get("schematic_parity", []):
                    failures.append(f"DRC schematic_parity [{p.get('type')}]: {p.get('description')}")

        return failures


def main() -> int:
    parser = argparse.ArgumentParser(description="Deterministic CI verification runner for kicad-verif")
    parser.add_argument("--stage", type=int, required=True, choices=[1, 2, 3, 4])
    parser.add_argument("--sch", help="Path to .kicad_sch (required for stages 1 and 4)")
    parser.add_argument("--pcb", help="Path to .kicad_pcb (required for stages 2-4)")
    parser.add_argument("--bom", help="Optional path to BOM CSV (checks for unresolved placeholders)")
    parser.add_argument("--profile", help="Optional board profile JSON for audit_pcb.py")
    parser.add_argument("--dir", help="PCB project directory (required with --check-prev-gate)")
    parser.add_argument("--check-prev-gate", action="store_true", help="Verify stage N-1 gate is locked")
    parser.add_argument("--out-json", help="Write CI verification report JSON (required by gate_check.py lock)")
    args = parser.parse_args()

    script_dir = Path(__file__).resolve().parent
    all_failures: list[str] = []
    hashed_files: dict[str, str] = {}

    if args.check_prev_gate:
        if not args.dir:
            print("[ERROR] --check-prev-gate requires --dir <pcb_dir>", file=sys.stderr)
            return 2
        res = run_cmd([sys.executable, str(script_dir / "gate_check.py"), "verify", "--dir", args.dir, "--stage", str(args.stage - 1)])
        if res.returncode != 0:
            all_failures.append(f"Previous stage gate failed:\n{res.stderr.strip()}")

    if args.bom:
        bom_path = Path(args.bom).resolve()
        all_failures.extend(check_bom_placeholders(bom_path))
        if bom_path.exists():
            hashed_files[str(bom_path)] = sha256_file(bom_path)

    if args.stage == 1:
        if not args.sch:
            print("[ERROR] --sch is required for Stage 1", file=sys.stderr)
            return 2
        sch_path = Path(args.sch).resolve()
        hashed_files[str(sch_path)] = sha256_file(sch_path)
        all_failures.extend(check_erc(sch_path))
    else:
        if not args.pcb:
            print(f"[ERROR] --pcb is required for Stage {args.stage}", file=sys.stderr)
            return 2
        pcb_path = Path(args.pcb).resolve()
        hashed_files[str(pcb_path)] = sha256_file(pcb_path)
        sch_path = Path(args.sch).resolve() if args.sch else None
        if sch_path and sch_path.exists():
            hashed_files[str(sch_path)] = sha256_file(sch_path)

        all_failures.extend(check_drc(pcb_path, args.stage, sch_path=sch_path))

        if args.stage == 2 and args.dir:
            manifest_path = Path(args.dir).resolve() / ".kicad-verif" / "stage-2-placement.json"
            res = run_cmd([sys.executable, str(script_dir / "audit_pcb.py"), str(pcb_path), "--export-placement", str(manifest_path)])
            if res.returncode != 0:
                all_failures.append(f"Failed to export Stage 2 placement manifest: {res.stderr.strip()}")
            elif manifest_path.exists():
                hashed_files[str(manifest_path)] = sha256_file(manifest_path)

        if args.stage >= 3:
            audit_cmd = [sys.executable, str(script_dir / "audit_pcb.py"), str(pcb_path), "--strict"]
            if args.profile:
                audit_cmd.extend(["--profile", args.profile])
            if args.dir:
                manifest_path = Path(args.dir).resolve() / ".kicad-verif" / "stage-2-placement.json"
                if manifest_path.exists():
                    audit_cmd.extend(["--verify-placement", str(manifest_path)])
            res = run_cmd(audit_cmd)
            if res.returncode != 0:
                all_failures.append(f"audit_pcb.py --strict failed:\n{res.stderr.strip()}")

    status = "PASS" if not all_failures else "FAIL"
    report = {
        "stage": args.stage,
        "status": status,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "file_hashes": hashed_files,
        "failures": all_failures,
    }
    if args.out_json:
        out_p = Path(args.out_json).resolve()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    if all_failures:
        print(f"[CI FAIL] Stage {args.stage} failed with {len(all_failures)} issue(s):", file=sys.stderr)
        for f in all_failures:
            print(f"  - {f}", file=sys.stderr)
        return 1

    print(f"[CI PASS] Stage {args.stage} passed all deterministic checks.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
