# kicad-verif

**Stage-gated verification harness and hierarchical skills for AI-assisted KiCad PCB & PCBA design** — inspired by Lauren Tan's [`pstack`](https://github.com/cursor/plugins/tree/main/pstack).

AI coding agents can generate KiCad schematics, Python PCB layout scripts, and auto-routed boards in minutes — and silently ship reversed LEDs, over-voltaged `EN` pins, Via-in-Pad solder wicking, 15 mm backside `SW` detours, or unverified fixes. **`kicad-verif`** encodes real-world hardware failure modes into a **hierarchical skill harness with SHA-256 hash-locked stage gates** so an agent cannot advance to the next design phase without mechanical proof and an independent adversarial audit.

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
│  │     ├─ stage-3-routing.md         # Freerouting, current-scaled widths, all-layer pours, stitching vias
│  │     └─ stage-4-release.md         # --schematic-parity, physical audit report, Gerber/BOM/CPL
│  └─ principles/                      # Invariant engineering principles (dynamically loaded)
│     ├─ INDEX.md
│     ├─ datasheet-ground-truth.md     # No placeholders; 60 °C derating; exact pin/chamfer polarity
│     ├─ edge-not-center.md            # Copper-edge to copper-edge math (never center-to-center)
│     ├─ thermal-and-emi-first.md      # All-layer GND pours (incl. F.Cu), fillets, 45°, no Via-in-Pad
│     ├─ tool-fit-routing.md           # Use Freerouting/KiCad router for fine-pitch ICs
│     └─ no-unverified-progression.md  # Upstream edits invalidate downstream gates
├─ agents/                             # Independent adversarial auditor prompts
│  ├─ datasheet-auditor.md             # Stage 1: Datasheet vs. schematic/BOM 1-to-1 audit
│  ├─ placement-auditor.md             # Stage 2: Real pad-coordinate math & orientation audit
│  └─ routing-auditor.md               # Stage 3–4: Physical routing metrics, EMI/DFM & parity audit
└─ scripts/                            # Zero-dependency Python verification tools
   ├─ gate_check.py                    # SHA-256 hash-locked stage gate lock/verify/status
   └─ audit_pcb.py                     # Automated per-net trace length/width/via & zone audit report
```

---

## How Hash-Locked Stage Gates Work

A common AI failure mode is fixing audit findings and immediately advancing to the next stage without re-running the audit (*"fixing it ≠ passing the audit"*). `kicad-verif` prevents this structurally:

1. **Mechanical Proof**: The agent runs `kicad-cli` (ERC/DRC/`--schematic-parity`) and `scripts/audit_pcb.py`.
2. **Independent Audit**: A fresh subagent (using `agents/*.md`, ideally on a different model/provider) executes mandatory verification actions (real pad coordinate math, datasheet cross-checks) and issues `VERDICT: GO` or `VERDICT: NO-GO`.
3. **Hash Lock**: On `GO`, the stage is locked with the SHA-256 hashes of all audited files:
   ```bash
   python3 scripts/gate_check.py lock \
     --dir path/to/pcb \
     --stage 2 \
     --auditor "GPT-6.2 Sol High" \
     --verdict GO \
     --files MyBoard.kicad_pcb
   ```
4. **Hard Gate Verification**: Before entering Stage $N+1$, the agent must pass:
   ```bash
   python3 scripts/gate_check.py verify --dir path/to/pcb --stage 2
   ```
   If any locked file was modified by even 1 byte after the audit, `gate_check.py` exits non-zero and blocks progression until the stage is re-audited.

---

## Quick Start

### 1. Clone the repository
```bash
git clone https://github.com/loutlot/kicad-verif.git
```

### 2. Use with your AI coding agent (Claude Code / Cursor / Codex / Antigravity)
Point your agent to `skills/kicad-verif/SKILL.md` (or symlink `skills/kicad-verif` into your agent's skills directory) and start from Stage 0.

### 3. Run the verification scripts directly
```bash
# Check current stage gate status
python3 scripts/gate_check.py status --dir /path/to/your/kicad_project

# Generate a physical PCB audit report (no external dependencies)
python3 scripts/audit_pcb.py /path/to/your/board.kicad_pcb --out audit_report.md
```

---

## License

MIT License — see [LICENSE](LICENSE).
