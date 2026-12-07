# Edge, not center

Compute clearance and proximity from actual copper, mask and mechanical outlines, using rotated pad
coordinates. Footprint or via centers hide errors.

Mask webs depend on mask openings and via treatment: set them from the fab profile and let DRC check them.
Keepouts must cover the hardware (screw head, washer, standoff, mating connector), not just the drill.

Seen: two parts "close" by center distance whose connecting pads faced away from each other, forcing a long
detour on another layer.
