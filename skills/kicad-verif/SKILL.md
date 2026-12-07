---
name: kicad-verif
description: Stage-gated verification harness for any KiCad PCB/PCBA design. Use when designing, modifying, reviewing or releasing a KiCad board. Deterministic CI, independent audits and hash-locked stage gates block progression until each stage is proven.
---

# kicad-verif

## Rules
1. **Evidence, not claims.** Back every statement with tool output, calculation or a datasheet citation.
2. **No stage without the previous gate.** `gate_check.py verify` must pass before you start editing.
3. **No self-approval.** A fresh, independent auditor (preferably a different model) issues the verdict.
4. **Board-specific numbers live in `kicad-verif.json`**, derived from this board's requirements, parts and fab.
   Never copy limits from another project.
5. **Exceptions are recorded, never silent.** WARN findings are fixed or waived with a reason. FAIL findings
   cannot be waived: fix the design, or change the declared limit through a Stage 0 re-audit.

## Setup (once per project)
Copy `examples/kicad-verif.json` into the KiCad project directory and fill it in. Commit it together with
`waivers/`, the audit reports and `.kicad-verif/`.

## Stages (load only the active playbook)

| Stage | Playbook | Locks | Auditor |
| :-- | :-- | :-- | :-- |
| 0 | `playbooks/stage-0-requirements.md` | requirements, profile | independent design review |
| 1 | `playbooks/stage-1-schematic.md` | all sheets, ERC settings, BOM | `agents/datasheet-auditor.md` |
| 2 | `playbooks/stage-2-placement.md` | placement manifest (outline, keepouts, footprints) | `agents/placement-auditor.md` |
| 3 | `playbooks/stage-3-routing.md` | routed PCB, rules | `agents/routing-auditor.md` |
| 4 | `playbooks/stage-4-release.md` | PCB, BOM/CPL, generated Gerber/drill | `agents/routing-auditor.md` |

## Gate protocol (same for every stage N)
```bash
KV=<path to kicad-verif>; DIR=<KiCad project dir>
python3 $KV/scripts/gate_check.py verify --dir $DIR --stage <N-1>   # before editing (N >= 1)
# ... do the stage's work ...
python3 $KV/scripts/ci_verify.py --dir $DIR --stage N               # must end [CI PASS] ... INPUTS: <digest>
# ... dispatch the auditor; it writes $DIR/audits/stage-N.md ...
python3 $KV/scripts/gate_check.py lock --dir $DIR --stage N --auditor "<model>" --audit audits/stage-N.md
```
The audit report must contain the line `INPUTS: <digest>` of the audited CI run and end with `VERDICT: GO`.
On `NO-GO`: fix, re-run CI, and run a **new** audit. If an upstream artifact must change, go back to that
stage and re-lock it and every stage after it.

## Reviewing an existing board
`ci_verify.py --dir $DIR --stage N --review` runs a stage without earlier gates and writes
`review_stage_N.json`. It cannot lock anything and says nothing about placement drift. Work on a copy.

## Waivers
`waivers/stage-N.json` (see `examples/`): `id` (finding id, `*` wildcards allowed), `reason`, `approved_by`.
Add a waiver in the stage where the finding first appears. The auditor must judge each reason; ask the
user before waiving anything that affects safety, cost or fabrication.
