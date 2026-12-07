#!/usr/bin/env python3
"""
ci_verify.py — Deterministic CI verification runner for kicad-verif.

Enforces pstack-style mechanical verification (never rely solely on LLM review):
  - Stage 1: kicad-cli sch erc (0 errors, 0 warnings)
  - Stage 2: kicad-cli pcb drc (unrouted: 0 placement/courtyard/clearance/hole/silk violations)
  - Stage 3: kicad-cli pcb drc (routed: 0 unconnected, 0 shorts, 0 dangling vias) + audit_pcb.py --strict
  - Stage 4: kicad-cli pcb drc --schematic-parity + audit_pcb.py --strict + gate_check.py verify
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# DRC violation types that are ALWAYS hard-blockers in Stage 2+
PLACEMENT_BLOCKERS = {
    "courtyards_overlap",
    "clearance",
    "hole_clearance",
    "hole_to_hole",
    "silk_over_copper",
    "silk_overlap",
    "shorting_items",
    "tracks_crossing",
    "footprint_type_mismatch",
}

# Additional DRC violation types that are hard-blockers in Stage 3+
ROUTING_BLOCKERS = PLACEMENT_BLOCKERS | {
    "via_dangling",
    "track_dangling",
    "solder_mask_bridge",
    "copper_edge_clearance",
}

# Additional parity blockers in Stage 4
PARITY_BLOCKERS = ROUTING_BLOCKERS | {
    "net_conflict",
    "missing_footprint",
    "extra_footprint",
    "duplicate_footprint",
}


def run_cmd(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True)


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


def check_drc(pcb_path: Path, stage: int) -> list[str]:
    if not shutil.which("kicad-cli"):
        return ["kicad-cli not found in PATH"]
    with tempfile.TemporaryDirectory() as td:
        out_json = Path(td) / "drc.json"
        cmd = ["kicad-cli", "pcb", "drc", "--format", "json", "--output", str(out_json)]
        if stage >= 4:
            cmd.append("--schematic-parity")
        cmd.append(str(pcb_path))
        res = run_cmd(cmd)
        if not out_json.exists():
            return [f"kicad-cli pcb drc failed to produce JSON: {res.stderr.strip()}"]
        data = json.loads(out_json.read_text(encoding="utf-8"))

        blockers = PLACEMENT_BLOCKERS if stage == 2 else (ROUTING_BLOCKERS if stage == 3 else PARITY_BLOCKERS)
        failures = []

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
            parity = data.get("schematic_parity", [])
            for p in parity:
                failures.append(f"DRC schematic_parity [{p.get('type')}]: {p.get('description')}")

        return failures


def main() -> int:
    parser = argparse.ArgumentParser(description="Deterministic CI verification runner for kicad-verif")
    parser.add_argument("--stage", type=int, required=True, choices=[1, 2, 3, 4])
    parser.add_argument("--sch", help="Path to .kicad_sch (required for stage 1)")
    parser.add_argument("--pcb", help="Path to .kicad_pcb (required for stages 2-4)")
    parser.add_argument("--dir", help="PCB project directory (for gate verification)")
    parser.add_argument("--check-prev-gate", action="store_true", help="Verify stage N-1 gate is locked")
    args = parser.parse_args()

    script_dir = Path(__file__).resolve().parent
    all_failures: list[str] = []

    if args.check_prev_gate and args.dir and args.stage > 0:
        res = run_cmd([sys.executable, str(script_dir / "gate_check.py"), "verify", "--dir", args.dir, "--stage", str(args.stage - 1)])
        if res.returncode != 0:
            all_failures.append(f"Previous stage gate failed:\n{res.stderr.strip()}")

    if args.stage == 1:
        if not args.sch:
            print("[ERROR] --sch is required for Stage 1", file=sys.stderr)
            return 2
        all_failures.extend(check_erc(Path(args.sch).resolve()))
    else:
        if not args.pcb:
            print(f"[ERROR] --pcb is required for Stage {args.stage}", file=sys.stderr)
            return 2
        pcb_path = Path(args.pcb).resolve()
        all_failures.extend(check_drc(pcb_path, args.stage))

        if args.stage >= 3:
            res = run_cmd([sys.executable, str(script_dir / "audit_pcb.py"), str(pcb_path), "--strict"])
            if res.returncode != 0:
                all_failures.append(f"audit_pcb.py --strict failed:\n{res.stderr.strip()}")

    if all_failures:
        print(f"[CI FAIL] Stage {args.stage} failed with {len(all_failures)} issue(s):", file=sys.stderr)
        for f in all_failures:
            print(f"  - {f}", file=sys.stderr)
        return 1

    print(f"[CI PASS] Stage {args.stage} passed all deterministic checks.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
