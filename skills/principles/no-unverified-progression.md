# No unverified progression

Fixing a finding is not passing an audit.

1. Any change to locked inputs invalidates the gate and all later gates.
2. After fixes, run CI again and a **new** audit.
3. An upstream problem found downstream means going back, not patching around it.
4. Never edit gate files, CI reports or the audit verdict by hand, and never add a waiver just to pass.
