# Principle: No Unverified Progression

Fixing a finding does NOT equal passing an audit.

## Failure Pattern Prevented
An agent receives 4 audit findings, fixes them, sees DRC = 0, and immediately advances to the next stage without re-running the auditor — leaving subtle geometry or datasheet regressions (like `F.Fab` chamfer direction or Buck pad distance) uncaught.

## Rule
1. **Hash-Locked Gates**: Every stage gate (`stage-N-gate.json`) stores the SHA-256 hash of the audited files. Any edit invalidates the gate.
2. **Fresh Re-Audit After Fixes**: After fixing `NO-GO` findings, dispatch a fresh audit on the modified files and obtain an explicit `VERDICT: GO` before locking the stage.
3. **Upstream Rollback**: If a Stage 3 issue requires a Stage 1 schematic change (e.g., pinout/polarity), halt Stage 3, return to Stage 1, re-lock Stage 1, re-lock Stage 2, and only then resume Stage 3.
