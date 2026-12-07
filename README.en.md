# kicad-verif

[日本語](README.md) | **English**

**Stage-gated verification harness and hierarchical skills for AI-assisted KiCad PCB & PCBA design** — inspired by Lauren Tan's [`pstack`](https://github.com/cursor/plugins/tree/main/pstack).

AI coding agents can generate KiCad schematics, Python PCB layout scripts, and auto-routed boards in minutes — and silently ship reversed LEDs, over-voltaged `EN` pins, Via-in-Pad solder wicking, 15 mm backside `SW` detours, or unverified fixes. **`kicad-verif`** encodes real-world hardware failure modes into a **hierarchical skill harness with deterministic CI checks and SHA-256 hash-locked stage gates** so an agent cannot advance to the next design phase without mechanical proof and an independent adversarial audit.

---

## Architecture

```text
kicad-verif/
├─ plugin.json                         # Plugin manifest
├─ skills/
│  ├─ kicad-verif/
│  │  ├─ SKILL.md                      # Front-door orchestrator & hard-gate state machine
│  │  └─ playbooks/                    # Stage-by-stage execution playbooks
│  │     ├─ stage-0-requirements.md    # Mechanical keepouts, power/safety envelope, thermal/EMI targets
│  │     ├─ stage-1-schematic.md       # Real LCSC/MPN BOM, 1-to-1 datasheet pinout, ERC = 0
│  │     ├─ stage-2-placement.md       # Unrouted placement lock, Buck ≤2mm proximity, 45° layout, DRC = 0
│  │     ├─ stage-3-routing.md         # Freerouting pipeline, current-scaled widths, all-layer pours, stitching vias
│  │     └─ stage-4-release.md         # --schematic-parity, physical audit report, Gerber/BOM/CPL
│  └─ principles/                      # Invariant engineering principles (dynamically loaded)
│     ├─ INDEX.md
│     ├─ datasheet-ground-truth.md     # No placeholders; 60 °C derating; exact pin/chamfer polarity
│     ├─ edge-not-center.md            # Copper-edge to copper-edge math (never center-to-center)
│     ├─ thermal-and-emi-first.md      # All-layer GND pours (incl. F.Cu), fillets, 45°, no Via-in-Pad
│     ├─ tool-fit-routing.md           # Freerouting required for fine-pitch ICs
│     └─ no-unverified-progression.md  # Upstream edits invalidate downstream gates
├─ agents/                             # Independent adversarial auditor prompts
│  ├─ datasheet-auditor.md             # Stage 1: Datasheet vs. schematic/BOM 1-to-1 audit
│  ├─ placement-auditor.md             # Stage 2: Real pad-coordinate math & orientation audit
│  └─ routing-auditor.md               # Stage 3–4: Physical routing metrics, EMI/DFM & parity audit
├─ scripts/                            # Zero-dependency Python verification & CI tools
│  ├─ ci_verify.py                     # Unified CI runner: kicad-cli ERC/DRC JSON + strict physical audit
│  ├─ gate_check.py                    # SHA-256 hash-locked stage gate lock/verify/status
│  └─ audit_pcb.py                     # Per-net metrics + strict Via-in-Pad, solder-mask dam, zone & 90° bend checks
└─ .github/workflows/
   └─ kicad-verif.yml                  # GitHub Actions CI template (KiCad container + ci_verify.py)
```

---

## Deterministic CI + Hash-Locked Stage Gates

Inspired by `pstack`, `kicad-verif` does **not** rely solely on LLM reviewers. It enforces mechanical checks first, then locks each stage with SHA-256 hashes:

1. **Deterministic CI Gate (`scripts/ci_verify.py`)**:
   - Runs `kicad-cli sch erc` / `kicad-cli pcb drc --format json` (with `--schematic-parity` in Stage 4) and fails on any blocker (`unconnected_items`, `shorting_items`, `tracks_crossing`, `via_dangling`, `courtyards_overlap`, `hole_clearance`, `silk_over_copper`, `net_conflict`).
   - Runs `scripts/audit_pcb.py --strict` to mechanically catch **Via-in-Pad**, **solder-mask dam < 0.30 mm**, missing **`F.Cu` GND pour**, missing zone **fillet smoothing / island removal**, and **non-numeric reference designators**.
2. **Independent Adversarial Audit**: A fresh subagent (`agents/*.md`, ideally on a different model/provider) executes mandatory verification actions (real pad coordinate math, datasheet cross-checks) and issues `VERDICT: GO` or `VERDICT: NO-GO`.
3. **SHA-256 Hash Lock (`scripts/gate_check.py`)**:
   ```bash
   python3 scripts/gate_check.py lock \
     --dir path/to/pcb \
     --stage 2 \
     --auditor "GPT-6.2 Sol High" \
     --verdict GO \
     --files MyBoard.kicad_pcb
   ```
   If any locked file is edited by even 1 byte after the audit, `gate_check.py verify` exits non-zero and blocks progression until the stage is re-audited.

---

## Quick Start

```bash
git clone https://github.com/loutlot/kicad-verif.git

# Run deterministic CI verification for Stage 3
python3 scripts/ci_verify.py --stage 3 --pcb /path/to/board.kicad_pcb --dir /path/to/pcb --check-prev-gate

# Generate a physical PCB audit report
python3 scripts/audit_pcb.py /path/to/board.kicad_pcb --out audit_report.md --strict
```

## License

MIT License — see [LICENSE](LICENSE).
