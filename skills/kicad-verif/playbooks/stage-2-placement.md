# Stage 2: Placement

Principles: `edge-not-center`, `datasheet-ground-truth`, `thermal-and-emi-first`.

## Work
- Place fixed geometry first (outline, holes, connectors); draw keepouts (screw heads, antenna, isolation,
  enclosure) as KiCad rule areas so DRC enforces them. Size them per layer (a screw head needs more room
  on outer layers than the hole needs on inner ones).
- Verify land pattern, pin 1 / polarity mark and orientation against the manufacturer drawing.
- Place by function: minimise high di/dt loop area and switch-node copper, keep decoupling at its pins,
  protection at the connector it protects, sense/feedback away from noise, heat away from sensitive parts.
- Any rotation that shortens critical paths is fine; 0/90 degrees is not a requirement.
- Leave fanout room, assembly/rework access and test probe access.

## CI checks
Schematic netlist vs. board pads, DRC (unconnected allowed here), `pad_distance_rules`.
Exports the placement manifest that Stage 3 and 4 are compared against.

## Audit
`agents/placement-auditor.md`.
