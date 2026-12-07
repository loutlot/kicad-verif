# kicad-verif

[日本語](README.md) | **English**

A stage-gated verification harness (skills) for designing KiCad PCB / PCBA with AI agents, structured after [`pstack`](https://github.com/cursor/plugins/tree/main/pstack).

Each stage needs a **passing mechanical check** and an **independent audit verdict**. Changing a locked input invalidates the gate.

## Ideas

- **No board-specific numbers in the skills.** Widths, distances and via counts go into each project's `kicad-verif.json`, derived from its requirements, parts and fab.
- **FAIL cannot be waived:** violations of limits the board declared, and KiCad errors.
- **WARN is fixed or waived with a recorded reason:** general best practice. Example: unused area on every copper layer gets a ground pour, unless antenna, capacitive sensing, isolation, impedance control or a dedicated power plane says otherwise (record it in `waivers/`).
- **Fail closed:** tool errors, unexpected reports and missing files never count as a pass.

## Stages

| # | Scope | Mechanical checks |
|---|---|---|
| 0 | Requirements | profile filled; `fab_minimums` declared; all 15 risk items decided |
| 1 | Schematic and BOM | ERC, BOM coverage and placeholders |
| 2 | Placement | Board Setup not looser than the fab, netlist vs. board, DRC, critical pad distances |
| 3 | Routing and copper | DRC with refill, zero unconnected, placement unchanged, ground pours, net rules, via-in-pad |
| 4 | Release | all of stage 3, schematic parity, BOM, every CPL row vs. board, fab notes, Gerber/drill generated and locked |

Disabled and excluded KiCad checks are reported as WARN.

## Usage

```bash
git clone https://github.com/loutlot/kicad-verif.git
cp kicad-verif/examples/kicad-verif.json <kicad project>/   # fill it in

python3 kicad-verif/scripts/ci_verify.py  --dir <project> --stage 0
# an independent auditor writes audits/stage-0.md (INPUTS: <digest>, VERDICT: GO)
python3 kicad-verif/scripts/gate_check.py lock   --dir <project> --stage 0 --auditor "<model>" --audit audits/stage-0.md
python3 kicad-verif/scripts/gate_check.py status --dir <project>
```

Point your agent at `skills/kicad-verif/SKILL.md`. Requires Python 3.9+ and `kicad-cli` (override with `KICAD_CLI`).

To review an existing board, run `ci_verify.py ... --review` on a copy (it cannot lock gates).

## Limits

- Gates prevent skipped steps and mistakes; they are not tamper-proof (nothing is signed). To enforce, re-run `ci_verify.py` in CI you control.
- Return paths, loop area, thermal and insulation adequacy need auditor review.
- Pad geometry covers rect, roundrect, circle and oval (custom pads are treated as rect); rely on KiCad DRC and the fab for soldermask.
- Tested with KiCad 10.0.4. KiCad 9 is untested.

## License

MIT License — [LICENSE](LICENSE)
