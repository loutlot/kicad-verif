# Stage 3: Routing and copper

Principles: `tool-fit-routing`, `thermal-and-emi-first`, `edge-not-center`.

## Work
- Set net classes from the profile limits. Hand-route and lock critical nets first (switching loops,
  differential pairs, clocks, sensitive analog).
- Default for the rest: Freerouting (`.dsn` export, route, `.ses` import). KiCad's interactive router or
  manual routing is equally acceptable; the gate judges the result, not the tool.
- If autorouting stalls, add pours after routing and refill, increase passes, or improve fanout in Stage 2
  (then re-lock Stage 2).
- Ground/reference pour on unused area of **every copper layer**, unless there is a reason not to (antenna or
  capacitive-sensing keepout, isolation/creepage, controlled impedance, dedicated power plane). Record the
  reason as a waiver and use rule areas for local keepouts.
- Keep an unbroken return path under critical signals; add a return via where a signal changes reference.
  Stitch same-net pours with spacing derived from the signal edge rate or thermal need.
- Refill zones and save before running CI.

## CI checks
Netlist vs. board, DRC with refill (disabled and excluded checks reported), zero unconnected, placement
manifest unchanged, ground pour per layer, filled zones, `net_rules`, via-in-pad policy.

## Not machine-checked (auditor must cover)
Return-path continuity, plane splits, loop area, stitching adequacy, island/sliver risk, creepage that
`.kicad_dru` does not express, thermal adequacy.

## Audit
`agents/routing-auditor.md`.
