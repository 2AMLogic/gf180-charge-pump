# The stream before `vout` left the north pad row

**This directory freezes the `CHARGE_PUMP_HV` stream that `layout/hv/` carried from 2026-12-23, when the stage-1 repair of issue #271 landed, until issue #374 moved `vout` to the west edge.** Its netlist is the landed one (`9673ae94…`), its GDS `9d74d6ae…`: the same 549 foundry devices on 57 nets, 831.31 × 1034.25 µm, with all five ports in one row on the north edge at a 40 µm pitch, `vdd`, `vss`, `en`, `vout` and `pgood` from the west. The files are byte copies of `layout/hv/` at `6e46c8c`. [Landed macro](../../README.md) · [Ports and the `vout` spacing](../../README.md#ports-and-the-vout-spacing)

The two streams differ in the metal of the `vout` and `pgood` ports and nothing else: every device, every well and every other wire are the same polygons, and [`test_hv_shunt_repair_macro`](../../../../sim/tests/test_hv_shunt_repair_macro.py) compares them layer by layer. The block checks, the supply ERC and the nominal record were repeated on the landed stream. The records below were measured on this one and were not repeated: they stand as they were measured and stay where they were.

| Record in `layout/hv/` | What was measured on this stream |
| --- | --- |
| [`capacitance.spice.gz`](../../capacitance.spice.gz), [`wires.spef.gz`](../../wires.spef.gz) | the routed-capacitance circuit and its wire extraction |
| [`experiments/shunt-repair/corners`](../../experiments/shunt-repair/corners/measurements.json) | the nine-corner screen and the five charged-shutdown cases |
| [`experiments/shunt-repair/loads`](../../experiments/shunt-repair/loads/measurements.json) | the HV5 load line at the five sentinels |
| [`experiments/shunt-repair/fast-hot`](../../experiments/shunt-repair/fast-hot/measurements.json) | the fast-hot corner of the 2026-12-22 ruling |
| [`precheck/`](../../precheck/results.json) | the quarter-slot die, its pad routing and fill, and the shuttle precheck |
| [`deck-comparison.json`](../../deck-comparison.json) | the paired run of the published and the corrected foundry deck |
| [`packing.json`](../../packing.json) | the placement-floor search, on a device set the port move does not change |

| File | What it is |
| --- | --- |
| [`charge_pump_hv.gds`](charge_pump_hv.gds), [`record.json`](record.json) | the stream and its geometry record |

[`bench.py`](../../experiments/shunt-repair/bench.py) reads the stream and the record from here, so its `check` keeps binding the archived runs to the GDS they were simulated against.
