# Thermal and EMI first

Layout decides temperature and emissions as much as the schematic does.

- Assign layers and reference conductors from the stackup before placing.
- Ground/reference pour on every copper layer by default; exceptions are recorded with a reason. Copper
  that is floating, unstitched or under an antenna can hurt, so pour is a means, not the goal.
- Continuous return paths matter more than pour coverage; do not route critical signals across splits.
- Size copper for current, voltage drop and temperature rise (IPC-2152), including vias and neck-downs.
- Keep high di/dt loops and high dv/dt copper small; keep heat away from drift- or life-sensitive parts.

45-degree routing, filleted zone corners and regular stitching grids are good habits, not pass criteria.
