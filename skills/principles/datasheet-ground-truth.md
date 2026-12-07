# Principle: Datasheet Ground Truth

Never trust generic symbol/footprint assumptions or memory. Every physical pin, rating, and polarity mark MUST be verified against the exact manufacturer datasheet of the exact ordered MPN/LCSC part.

## Failure Patterns Prevented
1. **Reversed LED / RGB Polarity & Color Order**: Generic 5050-6P or 2835 footprints often differ from the real part (e.g., opposite-pair `1-4 / 2-5 / 3-6` vs. sequential, or `1=Green / 2=Red / 3=Blue`). Always verify pad numbers, `pinfunction`, AND `F.Fab` chamfer/dot location.
2. **25 °C vs. 60 °C Thermal Derating**: Absolute max current at 25 °C (e.g., 100 mA) can derate to ~55 mA at 60 °C ambient. Always check derating curves and worst-case `Vf` headroom.
3. **Pin Absolute Max Exceeded**: E.g., pulling a buck IC `EN` pin (abs max 7 V) up to `VIN` (12 V). Check every pin's abs max table.
4. **MLCC DC Bias Loss**: Small-package MLCCs lose >60% capacitance at working voltage. Upsize package/voltage rating (e.g., 1206 / 25 V+).
5. **Unusable Protection Trip Points**: A PTC fuse with 2.2 A trip current will NEVER trip on a 2.0 A-limited power supply (e.g., PoE HAT). Verify protection against the actual source current limit and shared-ground fault paths.
