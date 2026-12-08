# Stage 1: Schematic and BOM

Principles: `datasheet-ground-truth`, `no-unverified-progression`.

## Work
- Choose orderable parts (exact MPN, and distributor number if the assembler needs one). No placeholders.
- For PCBA: prefer the assembler's standard/basic library, consolidate equivalent parts to one MPN to avoid
  extra feeder fees, and verify stock covers the planned batch plus repeat builds.
- Check each part against its datasheet at worst-case conditions: absolute maximums on **every** pin,
  derating at operating temperature, effective capacitance under DC bias, inductor saturation and RMS.
- For each applicable risk, record the calculation or evidence: protection actually clears or limits the
  fault with this source; power sequencing, reset and brownout; decoupling and inrush; loop stability;
  ESD at exposed ports; oscillator load and gain margin.
- Provide test access for rails and programming/debug.
- ERC with zero findings, or recorded waivers.

## CI checks
ERC (including disabled and excluded checks), netlist export, BOM covers every component exactly,
required BOM columns filled, no placeholders. List each reference in the BOM (comma-separated, no ranges);
mark non-BOM parts "exclude from BOM" in the symbol.

## Audit
`agents/datasheet-auditor.md`.
