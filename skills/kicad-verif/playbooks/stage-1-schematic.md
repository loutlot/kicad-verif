# Stage 1 Playbook: Schematic, Real BOM & Electrical Verification

## Objective
Produce a complete, ERC-clean KiCad schematic (`*.kicad_sch`) with **zero placeholder parts** and 100% verified datasheet pinouts, polarities, and thermal derating.

## Entry Gate
```bash
python3 <kicad-verif>/scripts/gate_check.py verify --dir <pcb_dir> --stage 0
```

## Required Principles
- `principles/datasheet-ground-truth.md`
- `principles/no-unverified-progression.md`

## Mandatory Steps

1. **Real Part Selection (No Placeholders)**
   - Every BOM line MUST have a real manufacturer part number (MPN) and distributor/LCSC part number with verified stock.
   - Check **60 °C (or target ambient) thermal derating** for LEDs, MOSFETs, inductors (`Isat`, `Irms`), and sense resistors.
   - Check **MLCC DC bias derating** (use 1206/25V+ or higher voltage rating where capacitance matters).
   - Check **pin voltage ratings** (e.g., buck converter `EN` pin abs max vs. `VIN`).

2. **Analog & Switching Stability**
   - Verify op-amp/MOSFET current-sink loops have RC phase compensation and zero-turn-off bias (no dim glow when OFF).
   - Verify buck converter `C_OUT` soft-start charging, feedback divider tolerance (±1%, ≤±200 ppm/°C), and headroom against worst-case `Vf` at operating current.

3. **KiCad Schematic Integrity**
   - All reference designators MUST end with a number (e.g., `Q10`, `D30`, not `Q_REV`, `D_TVS`) to avoid netlist annotation warnings.
   - Run ERC and require **0 errors and 0 warnings**:
     ```bash
     kicad-cli sch erc --exit-code-violations --severity-all <board>.kicad_sch
     ```

## Exit Gate (Stage 1)
1. ERC = 0 errors / 0 warnings.
2. Dispatch `agents/datasheet-auditor.md` to verify every active component, LED, and protection device against its datasheet.
3. On `VERDICT: GO`, lock Stage 1:
   ```bash
   python3 <kicad-verif>/scripts/gate_check.py lock --dir <pcb_dir> --stage 1 --auditor "<name>" --verdict GO --files <board>.kicad_sch bom.csv
   ```
