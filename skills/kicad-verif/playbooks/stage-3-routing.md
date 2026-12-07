# Stage 3 Playbook: Routing, Copper Pours & Stitching Vias

## Objective
Complete 100% trace routing (`unconnected_items = 0`), current-scaled trace widths, EMI-clean all-layer copper pours, and multi-layer GND stitching vias with zero shorts or DFM violations.

## Entry Gate
```bash
python3 <kicad-verif>/scripts/gate_check.py verify --dir <pcb_dir> --stage 2
```

## Required Principles
- `principles/tool-fit-routing.md`
- `principles/edge-not-center.md`
- `principles/thermal-and-emi-first.md`

## Mandatory Steps

1. **Freerouting Pipeline (Required Default)**
   - **Never** use a naive coarse-grid custom A\* router for fine-pitch ICs (≤ 0.8 mm pitch). Always use the **Freerouting** pipeline (`kicad-cli` / `pcbnew` Specctra `.dsn` export → `freerouting` CLI → `.ses` import).
   - Pre-route and lock critical switching nodes (`BUCK_SW`: top layer `F.Cu` only, shortest possible, **0 vias**, wide copper) before invoking Freerouting.
   - If Freerouting stalls with remaining unconnected pads (`unconnected_items > 0`):
     1. **Post-Route Pour Recovery**: Remove/defer `F.Cu` copper pours before Freerouting, route to 0 unconnected, then add and refill `F.Cu` pours + stitching vias afterward (followed by fresh DRC).
     2. Otherwise increase `-mp` (max passes, e.g., 15–20) or widen fanout corridors in Stage 2 (re-locking Stage 2).

2. **Current-Scaled Net Classes & 45° Routing**
   - Define at least 3 trace-width tiers in Specctra/KiCad net classes:
     - `Power_High` (e.g., ≥ 0.80 mm): main input, buck output, `SW`, `PGND`
     - `Power_Med` (e.g., ≥ 0.50 mm): LED strings, sense, secondary rails (`+5V`, `+3V3`, `GND`)
     - `Signal` (e.g., 0.20–0.25 mm): control, Kelvin sense, gate, I2C/SPI
   - Enforce **45° chamfered routing** (no 90° sharp bends).

3. **Vias & Solder-Mask Dam (DFM)**
   - **Via-in-Pad STRICTLY FORBIDDEN** on standard 4-layer PCBs (causes solder wicking during reflow).
   - Enforce solder-mask dam ≥ 0.30–0.50 mm **copper-edge to copper-edge** between MLCC/SMD pads and vias (typically ≥ 0.85 mm via-center to pad-edge).
   - **0** dangling vias (`via_dangling = 0`), **0** hole-to-hole violations.

4. **All-Layer Copper Pours & Stitching Vias**
   - Include `GND`/`PGND` pours on **`F.Cu` (top)** as well as inner/bottom layers (`In1.Cu`, `B.Cu`) for shielding and heat spreading.
   - Apply `smoothing fillet` (e.g., R 1.0 mm) and **`island_removal_mode 0`** (KiCad enum: `0` = always remove floating copper islands; `1` = never remove, which is forbidden).
   - Keep zones clear of mounting screw head diameters (e.g., Ø5.5 mm around M2.5 holes).
   - Place staggered **inter-layer GND/PGND stitching vias** (e.g., 5 mm grid, avoiding `L1`/`SW` keepout and ≥ 0.9 mm from SMD pads) so all GND pours are low-impedance bonded.

## Exit Gate (Stage 3)
1. **Deterministic CI Check (Must Pass Before Subagent Audit)**:
   ```bash
   python3 <kicad-verif>/scripts/ci_verify.py \
     --stage 3 --pcb <board>.kicad_pcb --dir <pcb_dir> --check-prev-gate \
     --out-json <pcb_dir>/.kicad-verif/ci_stage_3.json
   ```
   This mechanically enforces:
   - `unconnected_items = 0`, `shorting_items = 0`, `tracks_crossing = 0`, `via_dangling = 0`, `courtyards_overlap = 0`, `hole_clearance = 0`, `silk_over_copper = 0`
   - Exact placement match against Stage 2's locked `.kicad-verif/stage-2-placement.json`
   - `audit_pcb.py --strict`: 0 Via-in-Pad violations (exact OBB geometry), solder-mask dam ≥ 0.30 mm, filled `F.Cu` GND pour present, fillet smoothing & `island_removal_mode 0` on all zones.
2. Generate `audit_report.md` (`python3 <kicad-verif>/scripts/audit_pcb.py <board>.kicad_pcb --out audit_report.md`).
3. Dispatch `agents/routing-auditor.md` with `audit_report.md` and DRC JSON.
4. On `VERDICT: GO`, lock Stage 3:
   ```bash
   python3 <kicad-verif>/scripts/gate_check.py lock \
     --dir <pcb_dir> --stage 3 --auditor "<model/agent>" --verdict GO \
     --ci-report <pcb_dir>/.kicad-verif/ci_stage_3.json \
     --files <board>.kicad_pcb
   ```
