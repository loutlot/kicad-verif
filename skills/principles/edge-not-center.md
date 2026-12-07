# Principle: Edge, Not Center

All physical clearance and proximity checks MUST be computed from **actual copper/pad edges and real pad coordinates**, never from footprint centers or via centers.

## Failure Patterns Prevented
1. **False Solder-Mask Dam**: Checking `via_center - pad_edge >= 0.50 mm` leaves only `0.20 mm` of copper-to-copper gap when using a 0.60 mm via pad. Require **≥ 0.30–0.50 mm copper-edge to copper-edge** (typically ≥ 0.85 mm center-to-edge).
2. **Inverted IC / Inductor Orientation**: Two footprints whose centers are close can still have their `SW` pads pointing away from each other, forcing a 15 mm backside detour. Always compute pad-to-pad vector distance on the actual rotated pad coordinates.
3. **Unrotated Pads**: When generating footprints programmatically, rotating the footprint without rotating pad geometry leaves pads misaligned.
4. **Screw Head Overlap**: A 2.7 mm drill hole for an M2.5 screw requires a **Ø5.0–5.5 mm** keepout for the metal screw head, not just the drill diameter.
