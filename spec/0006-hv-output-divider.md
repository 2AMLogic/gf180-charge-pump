# 0006 — Output divider of the high-voltage pump: 62:10, 8.7 V nominal clamp target

Status: proposed

Issue: #271. Classification: changes the condition cell of a spec row (HV3 of
[`hv-variant.md`](hv-variant.md) names the divider its ceiling is read at) and **no bound**, so both the EE
review and the market review apply (CLAUDE.md, Ratification). It follows the operator ruling of 2026-12-22
(@rjwalters, attended `/fleet:decide` round `20261222-r47`, question `r47-n06`;
[comment](https://github.com/2AMLogic/gf180-charge-pump/issues/271#issuecomment-7983358050)): "option `diode`.
Take the diode repair: it passes the 6.0 V tap class, moves the clamp target to 8.7 V, and must still show the
fast-hot corner on its own extraction." The ruling chooses the circuit. It does not ratify this record.

## 1. The change

| Where `hv-variant.md` names it | Before issue #271 | Proposed |
| --- | --- | --- |
| Design evidence, output divider | 60:10 squares | 62:10 squares |
| §2, `HV['target_v']`, the nominal clamp target | 8.5 V | 8.7 V |
| HV3, load and corner cell | 60:10 divider, ideal balance at 7 × `ref` | 62:10 divider, ideal balance at 7.2 × `ref` |

Every bound stays: HV2's 8.0–9.0 V at 0.25 mA, HV3's 9.5 V ceiling, HV6's reverse terminal bounds and HV8's
0.1 V. The intermediate shunt keeps its 35:10 divider. The three cells changed with the circuit,
in the PR that landed it on 2026-12-23 (netlist `9673ae94b829…`, from `b1df6722412c…`), because the committed
design and the record that describes it have to agree. Landing them ratified nothing. The Run 3 record of #147
ratifies `hv-variant.md`'s rows on the macro before the repair and HV3's cell there gives 60:10 as the divider its figures were read at and 62:10 as
proposed here. This record stays proposed, and the change still needs the EE review, the market review and the operator.

## 2. Why the divider moves

The chosen circuit repairs the fast-hot hold with series diodes under the stage-1 clamp, more clock drive and
wider stage-1 PMOS switches, and without the stage-1 amplifier's compensation capacitor. With the 60:10 divider
that circuit misses the floor at another corner. All rows below are 24 µs runs at 250 µA over the whole
10–20 µs hold, load edges included, on the nominal routed capacitance of the macro before the repair with ideal
conductors.

| Corner | 60:10 (V) | 62:10 (V) | Maximum anywhere, 62:10 (V) |
| --- | ---: | ---: | ---: |
| `ff`, 125 °C, 3.63 V | 8.11845–8.34088 | 8.14209–8.40386 | 8.56119 |
| `low_line` | 8.07907–8.52317 | 8.08213–8.52439 | 8.52668 |
| `high_cold` | **7.99807**–8.20673 | 8.21277–8.40328 | 8.68483 |
| `fs`, −40 °C, 3.63 V | 8.08271–8.30979 | 8.29790–8.50959 | 8.69525 |

[60:10 measurements](../layout/hv/probes/shunt-repair/results-candidate/measurements.json) ·
[62:10 measurements](../layout/hv/probes/shunt-repair/results/measurements.json)

At `high_cold` the output shunt regulates, and its one-stage amplifier holds the output 0.3 V under its nominal
level. The 60:10 circuit is 1.93 mV under the floor there. The two added squares raise that minimum by 214.7 mV.
At `low_line` the pump, not the shunt, sets the output, and the divider moves the minimum by 3 mV.

## 3. What it costs

- **HV2, upper edge.** The hold moves up with the divider. Its highest maximum over the nine corners is
  **8.80451 V at `release`**, in a 4 µs probe at 250 µA that reads the hold over 2–4 µs
  ([measurements](../layout/hv/probes/shunt-repair/probes/measurements.json)), 195 mV under 9.0 V. On the macro's own
  extraction and the 24 µs deck, `release` holds 8.49209–8.75048 V and the highest maximum
  over the nine corners is 8.75048 V.
- **HV3.** The largest output in the nine-corner probes is 9.0486 V, at `sf`, −40 °C during unloaded start-up
  ([probe record](../layout/hv/probes/shunt-repair/README.md)), 451 mV under the ceiling. On the macro's own
  extraction it is 9.05304 V, at the same corner.
- **The 10 V class.** The output devices see that same output. Their 10.0 V drain bound is a name-plate, still
  unconfirmed (`hv-variant.md` §3).

## 4. What must be shown before it is ratified

1. HV2 at `ff`, 125 °C and 3.63 V on the repaired macro's own extraction, the condition the ruling sets.
   **Shown:** 8.14748–8.40656 V at 250 µA over the whole 10–20 µs hold
   ([record](../layout/hv/experiments/shunt-repair/fast-hot/measurements.json)).
2. The nine-corner output and stress screen and the charged-shutdown cases on that extraction.
   **Shown:** 8.09258–8.75048 V at 250 µA over the nine corners, 9.05304 V at most anywhere, 0 reverse
   exceedances, and under 0.1 V within 30.38 µs of disable at the five sentinels
   ([record](../layout/hv/experiments/shunt-repair/corners/measurements.json)).
3. The 42-case schematic sweep of the repaired netlist, all units returned.
   **Shown:** 42 of 42 returned; 8.18389–8.78572 V at 250 µA over the five sentinels, 8.91487 V at most
   anywhere, a 6 V MOS peak of 5.84188 V against 6.00 V, and 0 reverse exceedances
   ([record](../sim/hv-variant/records/hv-variant.json)).

What is left is the review: an EE review, a market review and the operator's ratification.
