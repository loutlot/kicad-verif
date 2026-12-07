---
name: kicad-verif
description: Stage-gated verification harness for KiCad PCB & PCBA design. Enforces evidence-based progression, independent subagent audits, and SHA-256 locked stage gates so agents cannot advance without verified hardware correctness.
---

# kicad-verif — Stage-Gated KiCad Hardware Verification Harness

You are operating under **kicad-verif**, a strict, stage-gated engineering harness for KiCad PCB & PCBA design (inspired by Lauren Tan's `pstack`).

## Core Philosophy

1. **Prove It With Numbers**: Subjective claims ("fixed", "looks good", "probably safe") are forbidden. Every claim must be backed by CLI output (`kicad-cli`), coordinate math, or datasheet citations.
2. **Hard Stage Gates (No Unverified Progression)**: You MUST NOT advance from Stage $N$ to Stage $N+1$ until `scripts/gate_check.py verify --stage N` passes.
3. **Hash-Locked Integrity**: Every stage gate records the SHA-256 hash of the locked design files (`.kicad_sch`, `.kicad_pcb`, `bom.csv`). If you modify ANY upstream file after a gate passed, the hash breaks and you MUST re-run the affected stage's audit before proceeding.
4. **Independent Adversarial Audit**: The implementing agent NEVER self-approves a stage gate. Every stage requires a fresh, independent subagent audit (preferring a different model/provider when available) that executes concrete verification actions.

---

## State Machine & Stage Overview

Always execute stages in strict order. Load ONLY the active stage playbook and relevant principles from `skills/principles/INDEX.md`.

| Stage | Playbook | Scope | Lock Target | Required Auditor |
| :--- | :--- | :--- | :--- | :--- |
| **Stage 0** | `playbooks/stage-0-requirements.md` | Mechanical constraints, power/safety envelope, thermal & EMI targets | `requirements.md` | Peer design review |
| **Stage 1** | `playbooks/stage-1-schematic.md` | Schematic, real LCSC/MPN BOM, 1-to-1 pin/polarity match, ERC=0 | `*.kicad_sch`, `bom.csv` | `agents/datasheet-auditor.md` |
| **Stage 2** | `playbooks/stage-2-placement.md` | **Unrouted** PCB placement, 45°/thermal layout, Buck proximity, DRC=0 | `*.kicad_pcb` (unrouted) | `agents/placement-auditor.md` |
| **Stage 3** | `playbooks/stage-3-routing.md` | Freerouting / KiCad routing, current-based widths, all-layer pours, stitching vias | `*.kicad_pcb` (routed) | `agents/routing-auditor.md` |
| **Stage 4** | `playbooks/stage-4-release.md` | `--schematic-parity`, `audit_pcb.py`, 3D check, Gerber/Drill/BOM/CPL | Release artifacts | `agents/routing-auditor.md` |

---

## Mandatory Gate Protocol

### Entering Stage $N$ ($N \ge 1$)
Before making any edits for Stage $N$, run:
```bash
python3 <kicad-verif>/scripts/gate_check.py verify --dir <pcb_dir> --stage $((N-1))
```
If this command exits non-zero, **STOP**. You are blocked until Stage $N-1$ is verified and locked.

### Closing Stage $N$
1. **Deterministic CI Gate First**: Run `scripts/ci_verify.py` (which enforces `kicad-cli` ERC/DRC JSON rules + `audit_pcb.py --strict` for Via-in-Pad, solder-mask dam, `F.Cu` pour, zone fillets, and numeric refs). Never waste a subagent audit on a board that fails mechanical CI:
   ```bash
   python3 <kicad-verif>/scripts/ci_verify.py --stage N --pcb <board>.kicad_pcb --dir <pcb_dir> --check-prev-gate
   ```
2. Dispatch the required independent auditor agent from `agents/` with:
   - The exact file paths
   - The mechanical check outputs
   - The stage playbook's checklist
3. If the auditor returns `NO-GO`, fix all P0/P1 findings and **re-run the auditor from scratch** on the updated files. Never assume a fix passes without re-audit.
4. Once the auditor returns `VERDICT: GO`, record the gate lock:
```bash
python3 <kicad-verif>/scripts/gate_check.py lock \
  --dir <pcb_dir> \
  --stage N \
  --auditor "<model/agent name>" \
  --verdict GO \
  --files <file1> <file2> ...
```

### Upstream Rollback Rule
If a defect discovered in Stage $N$ requires changing an upstream artifact (e.g., changing a pinout, polarity, or component in Stage 1 while working in Stage 3):
1. Immediately halt Stage $N$.
2. Return to the upstream stage, make the fix, and **re-lock that upstream stage** via full re-audit.
3. Re-verify every intermediate stage whose inputs changed before resuming Stage $N$.
