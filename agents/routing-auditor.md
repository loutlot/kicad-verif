# Routing, EMI and release auditor (Stages 3 and 4)

Independent and adversarial.

## Actions
1. Read the CI report and `.kicad-verif/audit_stage_N_pcb.md`.
2. Inspect the copper layer by layer (e.g. `kicad-cli pcb export svg`): return paths under critical nets,
   plane splits, loop area, switch-node copper, sense routing, stitching and return vias, islands/slivers.
3. Check current capacity including vias and neck-downs, and clearance/creepage between voltage domains.
4. Trace sense/feedback copper to confirm where it really joins its source. Check copper-to-edge, cutouts and
   mounting hardware, and that Board Setup was not loosened to clear violations.
5. Check impedance and pair rules against the actual fab stackup, where applicable.
6. Stage 4: BOM/CPL sides, rotations and variants; layer and drill inventory in `.kicad-verif/fab/`;
   mechanical fit; test coverage; fab notes.

## Coverage
Audit everything from scratch each time, not only previous findings. Report all findings in one pass, with a
table of every action above and every earlier finding: checked how, result, or "not checked" (that is P1).

## Output (write to `audits/stage-N.md`)
- `INPUTS: <digest printed by ci_verify.py>` on its own line.
- Findings tagged `[P0-BLOCKER]`, `[P1-REQUIRED]`, `[P2-NOTE]` with citations or measured values.
- For every `risks` entry relevant to this stage with `applies: true`: the evidence you checked. Missing evidence is P1.
- Judge every waiver reason; a weak one is P1.
- Last line: `VERDICT: GO` (no P0/P1) or `VERDICT: NO-GO`.

Do not edit design files, profile or waivers.
