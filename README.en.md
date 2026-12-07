# kicad-verif

[日本語](README.md) | **English**

A stage-gated verification harness and skill set for designing **KiCad PCBs / PCBAs with AI agents**—taking a board from requirements all the way to manufacturing-ready outputs (Gerber, drill, BOM, and CPL). Structured after [`pstack`](https://github.com/cursor/plugins/tree/main/pstack).

| 2D Layout (KiCad) | 3D Preview |
| :---: | :---: |
| ![KiCad 2D PCB layout example](docs/images/example-pcb-2d.png) | ![KiCad 3D PCB render example](docs/images/example-pcb-3d.png) |

*Example board designed and verified with the `kicad-verif` workflow (LED ring HAT)*

## What you can do

When AI agents design PCBs without guardrails, they tend to skip ERC/DRC errors, loosen design rules below fab capabilities, or ship boards with unconnected nets and mismatched BOM/CPL files.

`kicad-verif` breaks PCB design into **5 gated stages (Requirements → Schematic → Placement → Routing → Release)** and enforces both automated checks and independent audits at every boundary:

- **Run end-to-end PCB / PCBA design with AI agents**
  Move through requirements, schematic & BOM, placement, routing & copper pours, and final release files without skipping steps.
- **Automated KiCad verification (zero external dependencies)**
  Uses `kicad-cli` and the Python standard library to check ERC/DRC, unconnected nets, netlist-to-board parity, ground pours, via-in-pad, and BOM/CPL consistency.
- **Automatic invalidation on edits**
  Passing a stage locks the gate against the input file digests. If a schematic or board file changes later, the gate automatically invalidates until re-verified.
- **Review existing KiCad boards**
  Run `ci_verify.py ... --review` against a copy of an existing project to audit it without locking gates.

## Stages

Advancing to the next stage requires both a **passing mechanical check** and a **GO verdict from an independent auditor**.

| Stage | Scope | Mechanical checks |
| :---: | --- | --- |
| **0** | Requirements | Profile filled; `fab_minimums` declared; all 15 risk items decided |
| **1** | Schematic & BOM | ERC, BOM coverage, and placeholder detection |
| **2** | Placement | Board Setup not looser than fab minimums, netlist vs. board parity, DRC, critical pad distances |
| **3** | Routing & copper | DRC with zone refill, zero unconnected nets, placement unchanged from Stage 2, ground pours, net rules, via-in-pad |
| **4** | Release | All of Stage 3, schematic parity, BOM, every CPL row vs. board, fab notes, Gerber/drill generated and locked |

Disabled and excluded KiCad checks are also surfaced as WARN.

## Design principles

- **No board-specific numbers in the skills.** Widths, clearances, and via counts live in each project's `kicad-verif.json`, derived from its requirements, parts, and fab capabilities.
- **FAIL cannot be waived.** Violations of limits declared by the board and KiCad errors always block progress.
- **WARN is fixed or waived with a recorded reason.** General best practices (e.g., ground pours on unused copper areas) can be waived in `waivers/` when justified (antenna keepouts, capacitive sensing, isolation, impedance control, dedicated power planes, etc.).
- **Fail closed.** Tool errors, unexpected reports, and missing files never count as a pass.

## Quick start

### Requirements
- Python 3.9+ (standard library only)
- `kicad-cli` (override path via `KICAD_CLI`; tested with KiCad 10.0.4)

### Setup and usage

```bash
git clone https://github.com/loutlot/kicad-verif.git
cp kicad-verif/examples/kicad-verif.json <kicad-project>/   # fill in your board's specs & fab limits
```

Point your AI agent at `skills/kicad-verif/SKILL.md`. Run verification and lock each stage as you go:

```bash
# 1. Run mechanical checks
python3 kicad-verif/scripts/ci_verify.py --dir <project> --stage 0

# 2. Have an independent auditor write audits/stage-0.md (with INPUTS: <digest> and VERDICT: GO)

# 3. Lock the gate
python3 kicad-verif/scripts/gate_check.py lock \
  --dir <project> --stage 0 --auditor "<model>" --audit audits/stage-0.md

# Check current gate status
python3 kicad-verif/scripts/gate_check.py status --dir <project>
```

To review an existing board without locking gates, run `--review` on a copy:

```bash
python3 kicad-verif/scripts/ci_verify.py --dir <project-copy> --stage 4 --review
```

## Repository layout

```text
skills/kicad-verif/   SKILL.md and stage playbooks
skills/principles/    Design principles and primary references
agents/               Independent auditor instructions
scripts/              ci_verify.py / gate_check.py / audit_pcb.py (stdlib only)
examples/             Templates for kicad-verif.json and waivers
tests/                Regression tests (no KiCad required)
```

## Limits

- Gates prevent skipped steps and mistakes; they are not tamper-proof (nothing is cryptographically signed). To enforce strictly, re-run `ci_verify.py` in CI you control.
- Return paths, loop area, thermal behavior, and insulation adequacy cannot be mechanically verified and require auditor review.
- Pad geometry covers rect, roundrect, circle, and oval (custom pads are approximated as rect); rely on KiCad DRC and your fab for soldermask checks.
- Tested with KiCad 10.0.4. KiCad 9 is untested.

## License

MIT License — [LICENSE](LICENSE)
