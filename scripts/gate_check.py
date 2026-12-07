#!/usr/bin/env python3
"""
gate_check.py — Hash-locked, parent-chained stage gate enforcement for kicad-verif.

Prevents an AI agent from advancing from Stage N to Stage N+1 without:
  1. Stage-appropriate required artifacts (no locking unrelated empty files).
  2. A valid, passing CI report JSON from ci_verify.py (Stages 1-4) bound to the exact file hashes.
  3. An independent auditor name (rejects 'self', 'none', etc.) with explicit GO verdict.
  4. Parent-gate hash chaining: re-locking an upstream stage automatically invalidates downstream gates.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

GATE_DIR_NAME = ".kicad-verif"
FORBIDDEN_AUDITORS = {"", "self", "none", "auto", "me", "agent"}

# Required file suffixes per stage (at least one matching file must be locked)
STAGE_REQUIRED_SUFFIXES: dict[int, tuple[str, ...]] = {
    0: (".md",),
    1: (".kicad_sch",),
    2: (".json",),  # Normalized Stage 2 placement manifest (stage-2-placement.json)
    3: (".kicad_pcb",),
    4: (".kicad_pcb",),
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def gate_file_path(pcb_dir: Path, stage: int) -> Path:
    return pcb_dir / GATE_DIR_NAME / f"stage-{stage}-gate.json"


def cmd_lock(args: argparse.Namespace) -> int:
    pcb_dir = Path(args.dir).resolve()
    if args.verdict.upper() != "GO":
        print(f"[BLOCKED] Cannot lock Stage {args.stage}: verdict is '{args.verdict}' (must be 'GO').", file=sys.stderr)
        return 1

    if args.auditor.strip().lower() in FORBIDDEN_AUDITORS:
        print(
            f"[BLOCKED] Invalid auditor '{args.auditor}'. Stage gates require an independent auditor (not self).",
            file=sys.stderr,
        )
        return 1

    parent_gate_hash: str | None = None
    if args.stage > 0:
        for prev in range(args.stage):
            if not verify_single_stage(pcb_dir, prev, quiet=False):
                print(
                    f"[BLOCKED] Cannot lock Stage {args.stage}: upstream Stage {prev} is not valid/locked.",
                    file=sys.stderr,
                )
                return 1
        parent_gate_hash = sha256_file(gate_file_path(pcb_dir, args.stage - 1))

    file_hashes: dict[str, str] = {}
    for raw in args.files:
        p = Path(raw)
        if not p.is_absolute():
            p = (pcb_dir / p).resolve()
        if not p.exists():
            print(f"[ERROR] File not found: {p}", file=sys.stderr)
            return 1
        rel = str(p.relative_to(pcb_dir)) if p.is_relative_to(pcb_dir) else str(p)
        file_hashes[rel] = sha256_file(p)

    req_suffixes = STAGE_REQUIRED_SUFFIXES[args.stage]
    if not any(any(rel.endswith(suf) for suf in req_suffixes) for rel in file_hashes):
        print(
            f"[BLOCKED] Stage {args.stage} requires at least one file ending in {req_suffixes}; got {list(file_hashes.keys())}",
            file=sys.stderr,
        )
        return 1

    ci_report_hash: str | None = None
    if args.stage >= 1:
        if not args.ci_report:
            print(
                f"[BLOCKED] Stage {args.stage} requires --ci-report <ci_stage_{args.stage}.json> from ci_verify.py.",
                file=sys.stderr,
            )
            return 1
        ci_path = Path(args.ci_report).resolve()
        if not ci_path.exists():
            print(f"[BLOCKED] CI report not found: {ci_path}", file=sys.stderr)
            return 1
        ci_data = json.loads(ci_path.read_text(encoding="utf-8"))
        if ci_data.get("stage") != args.stage or ci_data.get("status") != "PASS":
            print(
                f"[BLOCKED] CI report is not a PASS for Stage {args.stage} "
                f"(stage={ci_data.get('stage')}, status={ci_data.get('status')}).",
                file=sys.stderr,
            )
            return 1
        # Verify CI report hashes match current files on disk
        for ci_file, ci_hash in ci_data.get("file_hashes", {}).items():
            p = Path(ci_file)
            if not p.exists() or sha256_file(p) != ci_hash:
                print(
                    f"[BLOCKED] File '{ci_file}' changed since CI report was generated. Re-run ci_verify.py.",
                    file=sys.stderr,
                )
                return 1
        ci_report_hash = sha256_file(ci_path)

    record = {
        "stage": args.stage,
        "verdict": "GO",
        "auditor": args.auditor.strip(),
        "locked_at": datetime.now(timezone.utc).isoformat(),
        "parent_gate_hash": parent_gate_hash,
        "ci_report_hash": ci_report_hash,
        "notes": args.notes or "",
        "files": file_hashes,
    }

    out_path = gate_file_path(pcb_dir, args.stage)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(f"[LOCKED] Stage {args.stage} locked by '{record['auditor']}' -> {out_path}")
    return 0


def verify_single_stage(pcb_dir: Path, stage: int, quiet: bool = False) -> bool:
    gp = gate_file_path(pcb_dir, stage)
    if not gp.exists():
        if not quiet:
            print(f"[FAIL] Stage {stage}: gate file missing ({gp})", file=sys.stderr)
        return False

    try:
        record = json.loads(gp.read_text(encoding="utf-8"))
    except Exception as exc:
        if not quiet:
            print(f"[FAIL] Stage {stage}: invalid JSON ({exc})", file=sys.stderr)
        return False

    if record.get("stage") != stage:
        if not quiet:
            print(f"[FAIL] Stage {stage}: gate file stage mismatch ({record.get('stage')})", file=sys.stderr)
        return False

    if record.get("verdict") != "GO":
        if not quiet:
            print(f"[FAIL] Stage {stage}: verdict is '{record.get('verdict')}' (expected 'GO')", file=sys.stderr)
        return False

    if str(record.get("auditor", "")).strip().lower() in FORBIDDEN_AUDITORS:
        if not quiet:
            print(f"[FAIL] Stage {stage}: invalid auditor '{record.get('auditor')}'", file=sys.stderr)
        return False

    if stage >= 1 and not record.get("ci_report_hash"):
        if not quiet:
            print(f"[FAIL] Stage {stage}: missing ci_report_hash (CI verification not bound)", file=sys.stderr)
        return False

    if stage > 0:
        parent_gp = gate_file_path(pcb_dir, stage - 1)
        if not parent_gp.exists() or sha256_file(parent_gp) != record.get("parent_gate_hash"):
            if not quiet:
                print(
                    f"[FAIL] Stage {stage}: upstream Stage {stage - 1} gate changed after Stage {stage} was locked! "
                    f"Re-audit Stage {stage}.",
                    file=sys.stderr,
                )
            return False

    files = record.get("files", {})
    if not files:
        if not quiet:
            print(f"[FAIL] Stage {stage}: no locked files recorded", file=sys.stderr)
        return False

    for rel, expected_hash in files.items():
        p = Path(rel)
        if not p.is_absolute():
            p = (pcb_dir / p).resolve()
        if not p.exists():
            if not quiet:
                print(f"[FAIL] Stage {stage}: locked file missing: {rel}", file=sys.stderr)
            return False
        if sha256_file(p) != expected_hash:
            if not quiet:
                print(
                    f"[FAIL] Stage {stage}: file '{rel}' was modified after audit! "
                    f"Re-audit Stage {stage} before proceeding.",
                    file=sys.stderr,
                )
            return False

    if not quiet:
        print(f"[PASS] Stage {stage}: verified (auditor={record.get('auditor')}, files={len(files)})")
    return True


def cmd_verify(args: argparse.Namespace) -> int:
    pcb_dir = Path(args.dir).resolve()
    ok = True
    for s in range(args.stage + 1):
        if not verify_single_stage(pcb_dir, s, quiet=False):
            ok = False
    return 0 if ok else 1


def cmd_status(args: argparse.Namespace) -> int:
    pcb_dir = Path(args.dir).resolve()
    for s in range(5):
        gp = gate_file_path(pcb_dir, s)
        if not gp.exists():
            print(f"Stage {s}: NOT LOCKED")
        else:
            ok = verify_single_stage(pcb_dir, s, quiet=True)
            state = "VALID" if ok else "INVALID (MODIFIED / UPSTREAM CHANGED)"
            print(f"Stage {s}: {state}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Hash-locked, parent-chained stage gate checker for kicad-verif")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_lock = sub.add_parser("lock", help="Lock a stage after CI pass + independent GO audit")
    p_lock.add_argument("--dir", required=True, help="PCB project directory")
    p_lock.add_argument("--stage", type=int, required=True, choices=[0, 1, 2, 3, 4])
    p_lock.add_argument("--auditor", required=True, help="Independent auditor model/agent name (not 'self')")
    p_lock.add_argument("--verdict", required=True, help="Audit verdict (must be GO to lock)")
    p_lock.add_argument("--ci-report", help="Path to PASS JSON from ci_verify.py (required for Stages 1-4)")
    p_lock.add_argument("--files", nargs="+", required=True, help="Files to hash-lock")
    p_lock.add_argument("--notes", default="", help="Optional summary notes")
    p_lock.set_defaults(func=cmd_lock)

    p_verify = sub.add_parser("verify", help="Verify stages 0..N are locked, chained, and unmodified")
    p_verify.add_argument("--dir", required=True, help="PCB project directory")
    p_verify.add_argument("--stage", type=int, required=True, choices=[0, 1, 2, 3, 4])
    p_verify.set_defaults(func=cmd_verify)

    p_status = sub.add_parser("status", help="Show status of all stages 0..4")
    p_status.add_argument("--dir", required=True, help="PCB project directory")
    p_status.set_defaults(func=cmd_status)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
