# Low-line hold of the landed pump: routing or bypass?

> **Which macro.** “Landed”, “committed” and “this macro” on this page mean the macro before the stage-1 repair (GDS `38102cdc…`), now frozen in [`../former-macro`](../former-macro/README.md). The macro in `layout/hv/` since 2026-12-23 is the `repair` circuit (GDS `9d74d6ae…`).

**The routing.** The landed pump reads 7.96753 V at `hold_min` at `low_line`, 30.6 mV below the 7.99816 V of the macro before the reference bypass. Simulating the landed circuit once more with the eight bypass units replaced by the single 26 × 26 µm unit they superseded, and nothing else, reads **7.96757 V**: the bypass moves `hold_min` by 0.04 mV, and the drop comes with the regenerated, re-extracted macro. The reference node’s operating point is the same 1.23387 V in both runs, so the regulation level did not move.

| Circuit, `low_line` at 250 µA | Hold, 10–20 µs (V) | Settled, 18–20 µs (V) |
| --- | ---: | ---: |
| Earlier routing, no bypass ([as-routed record](../reference-decap/as-routed/measurements.json)) | 7.99816–8.39687 | 7.99816–8.14287 |
| Earlier routing, eight-unit bypass ([study](../reference-decap/results/measurements.json)) | 7.99810–8.39302 | 7.99815–8.14285 |
| Landed routing, bypass reverted (this probe) | 7.96757–8.39477 | 7.96757–8.11430 |
| Landed routing, eight-unit bypass ([routed record](../routed-corners/results/measurements.json)) | 7.96753–8.40744 | 7.96757–8.11429 |

The probe is one fleet unit with the routed bench's own `load-low_line` deck on ngspice 47: ideal conductors, nominal wire capacitance, the six terminal pairs of every MOSFET and every plate, well and junction screened over the whole transient (104 forward and 0 reverse exceedances). The 8.0–9.0 V row at 0.25 mA is judged on the whole hold; this probe changes none of the records and addresses none of the misses. [Measurements](measurements.json) · [Circuit](reverted.capacitance.spice.gz) · [Log](load-low_line.log.gz)

Replay the archived log against the landed circuit and the deck:

```sh
python3 layout/hv/probes/low-line-attribution/bench.py check
```
