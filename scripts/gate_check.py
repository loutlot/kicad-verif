#!/usr/bin/env python3
"""
gate_check.py — Hash-locked, parent-chained stage gates.

A gate can be locked only from:
  1. the PASS report that ci_verify.py wrote for that stage (it decides which files are covered), and
  2. an auditor report containing `INPUTS: <digest of that CI run>` and ending in `VERDICT: GO`.

This is a guard against mistakes and skipped steps, not against a hostile agent: the auditor
name and JSON files are not signed. For enforcement, re-run ci_verify.py in CI you control.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

STATE = ".kicad-verif"
NOT_INDEPENDENT = {"", "self", "none", "auto", "me", "agent"}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def hash_entry(root: Path, key: str) -> str | None:
    """key is a relative path, or `path#a,b` to hash only those top-level JSON keys. None = absent."""
    name, _, subset = key.partition("#")
    path = root / name
    if not path.is_file():
        return None
    if subset:
        data = json.loads(path.read_text(encoding="utf-8"))
        return sha256(json.dumps({k: data.get(k) for k in subset.split(",")}, sort_keys=True).encode())
    return sha256(path.read_bytes())


def digest(files: dict[str, str | None]) -> str:
    return sha256(json.dumps(files, sort_keys=True).encode())


def ci_path(root: Path, stage: int) -> Path:
    return root / STATE / f"ci_stage_{stage}.json"


def gate_path(root: Path, stage: int) -> Path:
    return root / STATE / f"stage-{stage}-gate.json"


def changed(root: Path, files: dict[str, str | None]) -> list[str]:
    return [k for k, h in files.items() if hash_entry(root, k) != h]


def chain_errors(root: Path, stage: int) -> list[str]:
    """Validate gates 0..stage. Used by both `verify` and `status`."""
    for s in range(stage + 1):
        gp = gate_path(root, s)
        if not gp.is_file():
            return [f"stage {s}: not locked"]
        try:
            gate = json.loads(gp.read_text(encoding="utf-8"))
            if gate["stage"] != s or not gate["files"]:
                return [f"stage {s}: malformed gate"]
            if s and hash_entry(root, f"{STATE}/stage-{s - 1}-gate.json") != gate["parent"]:
                return [f"stage {s}: stage {s - 1} was re-locked afterwards; re-audit stage {s}"]
            for key in ("ci_report", "audit_report"):
                if hash_entry(root, gate[key]["path"]) != gate[key]["sha256"]:
                    return [f"stage {s}: {key} changed or missing"]
            modified = changed(root, gate["files"])
            if modified:
                return [f"stage {s}: modified after audit: {', '.join(modified)}"]
        except (ValueError, KeyError, TypeError) as exc:
            return [f"stage {s}: unreadable gate ({exc})"]
    return []


def cmd_lock(args: argparse.Namespace) -> int:
    root = args.dir.resolve()

    def block(msg: str) -> int:
        print(f"[BLOCKED] stage {args.stage}: {msg}", file=sys.stderr)
        return 1

    if args.auditor.strip().lower() in NOT_INDEPENDENT:
        return block(f"'{args.auditor}' is not an independent auditor")
    if args.stage:
        errors = chain_errors(root, args.stage - 1)
        if errors:
            return block(errors[0])
    report_file = ci_path(root, args.stage)
    if not report_file.is_file():
        return block("run ci_verify.py first")
    report = json.loads(report_file.read_text(encoding="utf-8"))
    if report.get("mode") != "gate" or report.get("stage") != args.stage or report.get("status") != "PASS" or not report.get("files"):
        return block("CI report is not a PASS for this stage")
    modified = changed(root, report["files"])
    if modified:
        return block(f"changed since CI ran: {', '.join(modified)}")
    audit = (root / args.audit).resolve()
    if not audit.is_file() or not audit.is_relative_to(root):
        return block("--audit must be a report file inside the project directory")
    lines = [l.strip() for l in audit.read_text(encoding="utf-8").splitlines() if l.strip()]
    if not lines or lines[-1] != "VERDICT: GO":
        return block("audit report does not end with 'VERDICT: GO'")
    if f"INPUTS: {report['inputs_digest']}" not in lines:
        return block(f"audit report is not bound to this CI run (needs 'INPUTS: {report['inputs_digest']}')")

    audit_rel = audit.relative_to(root).as_posix()
    # Snapshot the report so that re-running CI later does not by itself break the gate.
    snapshot = root / STATE / f"gate_ci_stage_{args.stage}.json"
    snapshot.write_bytes(report_file.read_bytes())
    gate = {
        "stage": args.stage,
        "auditor": args.auditor.strip(),
        "locked_at": datetime.now(timezone.utc).isoformat(),
        "parent": hash_entry(root, f"{STATE}/stage-{args.stage - 1}-gate.json") if args.stage else None,
        "ci_report": {"path": f"{STATE}/{snapshot.name}", "sha256": sha256(snapshot.read_bytes())},
        "audit_report": {"path": audit_rel, "sha256": sha256(audit.read_bytes())},
        "files": report["files"],
    }
    gate_path(root, args.stage).write_text(json.dumps(gate, indent=2) + "\n", encoding="utf-8")
    print(f"[LOCKED] stage {args.stage} ({len(gate['files'])} inputs, auditor: {gate['auditor']})")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    errors = chain_errors(args.dir.resolve(), args.stage)
    for e in errors:
        print(f"[FAIL] {e}", file=sys.stderr)
    if not errors:
        print(f"[PASS] stages 0..{args.stage} verified")
    return 1 if errors else 0


def cmd_status(args: argparse.Namespace) -> int:
    root = args.dir.resolve()
    for s in range(5):
        errors = chain_errors(root, s)
        print(f"Stage {s}: {errors[0] if errors else 'VALID'}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="kicad-verif stage gates")
    sub = ap.add_subparsers(required=True)
    for name, fn in (("lock", cmd_lock), ("verify", cmd_verify), ("status", cmd_status)):
        p = sub.add_parser(name)
        p.add_argument("--dir", type=Path, required=True)
        if name != "status":
            p.add_argument("--stage", type=int, required=True, choices=range(5))
        if name == "lock":
            p.add_argument("--auditor", required=True)
            p.add_argument("--audit", required=True, help="auditor report (relative to --dir)")
        p.set_defaults(func=fn)
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
