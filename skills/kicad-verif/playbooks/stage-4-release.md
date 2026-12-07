# Stage 4 Playbook: Final Parity, 3D Check & Manufacturing Release

## Objective
Mechanically prove 100% schematic-to-PCB parity, verify 3D models and assembly files, and generate production-ready Gerber / Drill / BOM / CPL packages.

## Entry Gate
```bash
python3 <kicad-verif>/scripts/gate_check.py verify --dir <pcb_dir> --stage 3
```

## Mandatory Steps

1. **Schematic-to-PCB Parity Proof**
   - Run DRC with `--schematic-parity` to prove every single pin matches the locked Stage 1 schematic:
     ```bash
     kicad-cli pcb drc --schematic-parity --format json --output drc_parity.json <board>.kicad_pcb
     ```
   - Confirm 0 net conflicts, 0 missing footprints, 0 unconnected items.

2. **3D Model & Mechanical Sanity**
   - Verify tall/critical components (inductors, electrolytic caps, connectors) have valid `.step`/`.wrl` 3D models attached for visual interference inspection.

3. **Manufacturing Outputs (JLCPCB / PCBA)**
   - Generate Gerbers (`F.Cu`, `In1.Cu`, `In2.Cu`, `B.Cu`, masks, pastes, silks, `Edge.Cuts`) + Excellon drill files.
   - Generate `bom.csv` (with verified LCSC Part #) and `cpl.csv` (with verified rotation offsets for JLCPCB PCBA).
   - Confirm hand-soldered parts are excluded from PCBA CPL if using single-sided Economic PCBA.

## Exit Gate (Stage 4)
1. Dispatch `agents/routing-auditor.md` for final release sign-off on `drc_parity.json`, `audit_report.md`, `bom.csv`, and `cpl.csv`.
2. On `VERDICT: GO`, lock Stage 4 with `gate_check.py lock --stage 4 --files <board>.kicad_pcb bom.csv cpl.csv`.
