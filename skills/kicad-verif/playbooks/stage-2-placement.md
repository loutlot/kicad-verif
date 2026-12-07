# Stage 2 Playbook: Unrouted PCB Placement & Mechanical Lock

## Objective
Lock all component positions, rotations, footprints, and mechanical clearances in an **unrouted** PCB (`*.kicad_pcb`) before any trace routing begins.

## Entry Gate
```bash
python3 <kicad-verif>/scripts/gate_check.py verify --dir <pcb_dir> --stage 1
```

## Required Principles
- `principles/edge-not-center.md`
- `principles/thermal-and-emi-first.md`
- `principles/datasheet-ground-truth.md`

## Mandatory Steps

1. **Fixed Geometry Verification (0.000 mm Tolerance)**
   - Verify board outline, mounting holes, screw-head keepouts (e.g., M2.5 = Ø5.5 mm), fixed connectors, and optical apertures match Stage 0 with **0.000 mm** drift.

2. **Footprint & Pad-Level Ground Truth**
   - Verify pad rotation follows footprint rotation (no unrotated pads left at 0°).
   - Verify pad numbering, `pinfunction`, and `F.Fab` polarity chamfer/dot match the exact real datasheet (e.g., opposite-pair RGB LEDs `1-4 / 2-5 / 3-6`, cathode chamfer on exact cathode pad).

3. **Electrical & Thermal Placement Optimization**
   - **Do NOT restrict to 90°**: Use 45° or arbitrary angles where it shortens high-current loops or untangles fanout.
   - **Buck Converter Proximity**: Place `C_IN` (high-freq), `L1`, `C_BOOT`, and `R_FB1/2` within **≤ 2.0 mm** (real pad-to-pad distance) of the corresponding `U1` pins, with matching pin orientation so `SW` never crosses layers or loops back.
   - **Thermal Isolation**: Separate heat sources (buck IC, inductor, MOSFETs, power LEDs) from heat-sensitive parts (electrolytic caps, precision `VREF`, op-amps).
   - **Fine-Pitch Fanout Margin**: Leave clear fanout corridors on both sides of fine-pitch ICs (e.g., TSSOP-14 0.65 mm pitch).
   - **SMD Edge Clearance**: Maintain ≥ 0.5 mm pad-edge-to-pad-edge clearance between distinct SMD components.

4. **Unrouted Placement DRC**
   - Run `kicad-cli pcb drc` and confirm **0** courtyard overlaps, **0** clearance/hole/silkscreen violations (only `unconnected_items` expected).

## Exit Gate (Stage 2)
1. **Deterministic CI Check & Placement Manifest Export**:
   ```bash
   python3 <kicad-verif>/scripts/ci_verify.py \
     --stage 2 --pcb <board>.kicad_pcb --dir <pcb_dir> --check-prev-gate \
     --out-json <pcb_dir>/.kicad-verif/ci_stage_2.json
   ```
   This verifies 0 placement/courtyard/clearance/hole/silkscreen violations and exports the normalized placement manifest (`.kicad-verif/stage-2-placement.json`) so Stage 3 routing does not invalidate Stage 2's hash.
2. Dispatch `agents/placement-auditor.md` (which MUST run coordinate math on actual pad positions, not just footprint centers).
3. On `VERDICT: GO`, lock Stage 2 against the normalized placement manifest:
   ```bash
   python3 <kicad-verif>/scripts/gate_check.py lock \
     --dir <pcb_dir> --stage 2 --auditor "<model/agent>" --verdict GO \
     --ci-report <pcb_dir>/.kicad-verif/ci_stage_2.json \
     --files .kicad-verif/stage-2-placement.json
   ```
