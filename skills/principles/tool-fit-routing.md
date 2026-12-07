# Principle: Tool-Fit Routing

Never force a naive custom grid router onto fine-pitch ICs or dense multi-layer boards.

## Failure Pattern Prevented
A custom 0.25 mm grid A\* router cannot cleanly fan out 0.65 mm pitch packages (e.g., TSSOP-14) and produces shorts (`shorting_items`) across adjacent pins.

## Rule
- Export Specctra `.dsn` with explicit current-scaled net classes and route with **Freerouting** (or KiCad's native push-and-shove router), then import `.ses`.
- Always pre-route and lock critical switching loops (`BUCK_SW` on `F.Cu`, 0 vias) before invoking auto-routing.
- If auto-routing leaves unconnected pads, increase optimization passes or adjust placement fanout margin rather than shipping with `unconnected_items > 0`.
