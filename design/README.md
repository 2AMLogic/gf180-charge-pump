# design

The selected charge-pump design and the record that selected it.

| File | What it is |
|---|---|
| `topology-selection.md` | decision record: Dickson versus cross-coupled comparison, the selected design's changes, interface, open gaps and re-work list |
| `generate_netlist.py` | editable generator of the selected design (device sizes, capacitor units, divider ratios in `DESIGN`) |
| `charge_pump.spice` | the derived SPICE netlist; generated, never edited by hand |
| `topology-selection-hv.md` | decision record of the high-voltage variant (#147): stage-count choice, device classes and their bounds, load line, clamp control, stress table, area |
| `charge_pump_hv.spice` | the derived high-voltage variant netlist (`charge_pump_hv vdd vss en vout pgood`); generated with `--hv`, never edited by hand |

The selected topology is a cross-coupled voltage doubler on `nfet_06v0` /
`pfet_06v0` with an on-chip enabled ring oscillator, tapered clock drivers on
a regulated rail, a GF180D bandgap, a 6 V NMOS output shunt and a PGOOD
comparator. Two top-level subcircuits are emitted: `charge_pump` (pins
`vdd vss en vout pgood`, all MIM capacitors on die) and `charge_pump_core`
(the same circuit with the flying plates exposed as
`cfa cfa_clk cfb cfb_clk`, for an external-capacitor variant).

Regenerate after a design change, then commit both files:

    python3 design/generate_netlist.py
    python3 design/generate_netlist.py --check

The high-voltage variant (issue #147) is the second design the generator
emits, beside and independent of the 5 V one: a three-stage cascade of
cross-coupled doublers (the 5 V core, then two all-PMOS stages on
`pfet_10v0_asym`) with a shunt on the intermediate node and a cascoded,
10 V-class shunt on the output. It shares the 5 V file's device wrappers,
bandgap, driver-rail LDO, error amplifier and oscillator subcircuits; the
generator sizes the output divider from `HV['target_v']`. Regenerate the
netlist and rerun the HV matrix after a target change.

    python3 design/generate_netlist.py --hv
    python3 design/generate_netlist.py --hv --check

`--check` regenerates the netlist in memory and exits non-zero on any byte
drift; `signoff/check.sh` runs it for T1 item 1. The comparison evidence is
in `sim/topology-compare/`. The netlist is the SPICE source for the layout
(#54) and LVS (#56) items; it contains no stimulus and no global ground
node. The `cr0`–`cr2` wiring loads are assumed parasitics, not drawn
devices.
