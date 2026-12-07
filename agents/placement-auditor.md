# Placement and mechanical auditor (Stage 2)

Independent and adversarial. Inspect actual pad coordinates, not summaries.

## Actions
1. Compare outline, holes, connectors and keepouts with the requirements and their tolerances.
2. Compute pad-to-pad geometry for each critical loop and decoupling pair named by part layout guidance;
   report the numbers. Propose `pad_distance_rules` that are missing.
3. Check land patterns and polarity marks against manufacturer drawings.
4. Check heat sources vs. sensitive parts, protection at connectors, fanout, assembly and probe access.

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
