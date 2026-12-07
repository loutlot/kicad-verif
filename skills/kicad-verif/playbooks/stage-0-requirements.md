# Stage 0: Requirements and design envelope

Write the requirements document and fill `kicad-verif.json` before drawing the schematic.

## Requirements document
- Function, interfaces and connectors; what is fixed (outline, holes, connector positions) vs. movable,
  with tolerances.
- Operating envelope: input voltage and transients, current limits of each source, ambient range, enclosure.
- Safety: voltage domains, insulation needs, fault cases (reverse/mis-insertion, shorts, backfeed).
- Default state during power-up, reset and unprogrammed MCU.
- Fab and assembly process: stackup, copper weight, minimum width/space/drill, via treatment, assembly sides.
  Enter the fab limits into KiCad Board Setup / `.kicad_dru` so DRC enforces them.
  Declare them in `fab_minimums` too: a setting left at 0 makes DRC report "clean" on copper that touches a
  cutout. CI fails if Board Setup is looser. Never loosen a rule to make a violation disappear.

## Profile
- `fab_process`: the ordered process (layers, copper weight, finish, via treatment) and the capability URL the
  `fab_minimums` come from. CI only checks that it is written; the auditor checks that the numbers match it,
  including coupled limits (drill with via diameter, copper weight with width/space, mask web).
- `risks`: decide **every** entry: `applies` true/false, and a note with the limit or why it does not apply.
- `ground_nets`; `required_pours` (layer + net that must exist).
- `net_rules`: `min_width_mm`, `layers`, `max_vias`, `max_length_mm`, derived from current, drop,
  temperature rise (IPC-2152), signal needs and part app notes. Where pad pitch forces a narrow pin escape,
  or a low-current sense branch shares a power net, declare
  `narrow_exceptions: [{"min_width_mm", "max_total_length_mm", "layers", "reason"}]` instead of lowering the
  net's width. CI checks the bounds; the auditor confirms the narrow copper carries what the reason says.
- `min_trace_angle_deg` (optional house style, e.g. 95): flags sharp bends and branches.
- `pad_distance_rules`: `{"from": "U1.3", "to": "C3.1", "max_mm": ...}` from the part's layout guidance.
- `via_in_pad`: `forbid`, or `allow_filled_capped` only if that process is actually ordered.

`net_rules` and `pad_distance_rules` name nets and pads that may not exist yet. Adding them after Stage 1
means re-locking Stage 0 and 1; that is intentional, since limits change what "pass" means.

## Audit
An independent reviewer checks the limits, the "does not apply" reasons and missing fault cases.
