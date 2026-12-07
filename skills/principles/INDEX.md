# Engineering Principles Index

Load only the principles relevant to the active stage or decision. Each principle encodes real hardware failure modes discovered during AI-assisted PCB design.

| Principle | File | When to Apply |
| :--- | :--- | :--- |
| **Datasheet Ground Truth** | `datasheet-ground-truth.md` | Part selection, schematic pinout, footprint polarity/chamfer, thermal derating |
| **Edge, Not Center** | `edge-not-center.md` | Pad clearances, solder-mask dam, Buck loop distance, screw keepouts |
| **Thermal & EMI First** | `thermal-and-emi-first.md` | Stackup, 45° placement/routing, F.Cu pours, filleting, stitching vias |
| **Tool-Fit Routing** | `tool-fit-routing.md` | Choosing routing tools for fine-pitch ICs and multi-layer boards |
| **No Unverified Progression** | `no-unverified-progression.md` | Anytime an upstream file is edited or an audit returns findings |
