# Stage 0 Playbook: Requirements & Mechanical/Safety Envelope

## Objective
Lock all non-negotiable mechanical, electrical, thermal, safety, and manufacturing constraints before drawing a single schematic wire.

## Required Principles
- `principles/datasheet-ground-truth.md`
- `principles/thermal-and-emi-first.md`

## Mandatory Steps

1. **Mechanical & Fixed Geometry Audit**
   - Extract exact coordinates (to 0.001 mm) of any inherited or enclosure-constrained features (board outline, mounting holes, screw head keepout Ø, connector positions, optical/camera apertures, LED rings).
   - Record which parts are **immutable** vs. **movable**.
   - Specify hand-soldered vs. PCBA-assembled parts (e.g., single-sided Top Economic PCBA).

2. **Power, Safety & Fault-Mode Analysis**
   - Define input voltage range, max current, and power source limits (e.g., PoE HAT current limit).
   - **Reverse-polarity & Common-Ground Check**: Explicitly check whether power ground (`PGND` / `12V-`) can share a return path with host logic `GND` (e.g., Raspberry Pi / PoE HAT). Verify reverse-insertion protection works *even when grounds are shared*, and verify any fuse/PTC trip current is strictly below the supply's current limit.
   - Define boot-time / default-state behavior (pull-downs/pull-ups so outputs do NOT turn on unintentionally before MCU/host boots).

3. **Thermal, Optical & EMI Targets**
   - Define ambient temperature target (e.g., 60 °C inside enclosure) for component derating.
   - Define layer stackup (e.g., JLCPCB 4-layer `JLC04161H-7628`) and plane assignments early.
   - Define switching/strobe response requirements and noise-sensitive nets (e.g., CSI camera, analog `VREF`/`FB`).

## Exit Gate (Stage 0)
- `requirements.md` written and reviewed by an independent peer agent.
- Lock Stage 0 with `gate_check.py lock --stage 0 --files requirements.md`.
