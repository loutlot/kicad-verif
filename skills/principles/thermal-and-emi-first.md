# Principle: Thermal & EMI First

Identical schematics can differ by **>30 °C in temperature and >3× in EMI** purely from layout and copper pour design.

## Non-Negotiable Rules
1. **All-Layer GND/PGND Pours**: Do NOT omit `F.Cu` (top layer) GND/PGND pours. Bond `F.Cu`, `In1.Cu`, and `B.Cu` pours with staggered inter-layer stitching vias (avoiding `L1`/`SW` keepouts and maintaining ≥ 0.9 mm from SMD pads).
2. **No 90° Sharp Corners**: Use **45° routing** and apply zone corner filleting (`smoothing fillet`, e.g., R 1.0 mm) + **`island_removal_mode 0`** (KiCad: `0` = always remove floating copper islands) to eliminate sharp EMI radiators and floating copper islands.
3. **Break Free from 90° Placement**: Use 45° or arbitrary component rotations when it shortens high-current loops or simplifies fanout.
4. **Current-Scaled Trace Widths**: Never route all nets with a single thin default width. Separate `Power_High` (≥ 0.80 mm), `Power_Med` (≥ 0.50 mm), and `Signal` (0.20–0.25 mm).
5. **No Via-in-Pad on Standard 4-Layer PCBs**: Standard 4-layer JLCPCB does not include free VIPPO; vias inside SMD pads wick solder and cause tombstoning/opens.
6. **Thermal Segregation**: Keep electrolytic capacitors, precision voltage references, and op-amps away from buck ICs, inductors, MOSFETs, and high-power LEDs.
