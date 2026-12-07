# Datasheet ground truth

Verify every pin, rating, land pattern and polarity mark against the datasheet of the exact ordered part.
Generic symbols, footprints and memory are not evidence.

Check at worst case: absolute maximum of every pin, derating at operating temperature, forward-voltage and
dropout headroom, effective MLCC capacitance under bias, protection behaviour against the real source.

Seen: multi-die LED with a pin order and polarity mark different from the generic footprint; an enable pin
tied to a rail above its rating; a resettable fuse whose trip current the supply could never deliver.
