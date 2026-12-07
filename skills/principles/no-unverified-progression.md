# No unverified progression

Fixing a finding is not passing an audit.

1. Any change to locked inputs invalidates the gate and all later gates.
2. After fixes, run CI again and a **new** audit.
3. An upstream problem found downstream means going back, not patching around it.
4. Every re-audit covers the **full** checklist, including items that passed before. Delta-only reviews miss
   regressions and keep surfacing "new" findings round after round.
5. Do not offer to proceed past a `NO-GO` because findings look minor. Fix them, or ask the user to approve a
   recorded waiver.
6. Never edit gate files, CI reports or the audit verdict by hand, and never add a waiver just to pass.
