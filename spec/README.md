# spec

Ratified specification and decision records. Empty until issue #1 closes.

| Record | Status | Scope |
|---|---|---|
| [0001 — Target specification](https://github.com/2AMLogic/gf180-charge-pump/issues/1) (PR #6, not on `main`) | proposed; S7 number withdrawn pending the variant below | S1–S11 for the 10 mA target |
| [run3-demo-variant.md](run3-demo-variant.md) | proposed | minimum demo-size shuttle variant (#86): shuttle floor, on-die vs. off-die capacitors, proposed S7 restatement |
| [0002 — EN-low standby current](0002-en-low-standby.md) | proposed | amends 0001 row S11: a gated EN-low standby bound for the bias-cut candidate (#144), with its VOUT, S4, S8 and area evidence |
| [hv-variant.md](hv-variant.md) | proposed | the high-voltage variant's own rows HV1–HV9 (#147): 8.0–9.0 V at 0.25 mA on `pfet_10v0_asym`, a parametrised target, stress screen, clamp control, off state and area; no 5 V row changes |
| [0003 — PGOOD for the OTP program supply](0003-pgood.md) | proposed | amends 0001 §6 with worst-case trip ranges, host timing and waveform checks for the 10 mA program pulse (#215) |
| [0004 — HV stress-screen and output-row corner set](0004-hv-stress-screen-corners.md) | proposed | changes corner columns in hv-variant.md and no bound (#266, #271): four 3.63 V corners join the stress screen (D1) and the output rows HV2, HV3, HV5 and HV7 (D3), nine in all; the reference bypass is sized on the nine corners (D2: 64 units, thinnest margin 104.0 mV at `fs`, −40 °C); HV4 and HV8 keep their sentinels; §8 distinguishes the earlier bypass study, the landed 4 µs fast-hot shortfall and the landed 24 µs `low_line` HV2 failure |
| [0005 — HV EN-low standby current](0005-hv-standby.md) | proposed | amends HV8 of hv-variant.md (#144): a gated EN-low standby bound for the high-voltage pump with the EN-low bias cut, with its recovery, stress and area evidence from the cold and fine decks at the five sentinels (the charged-output disable is the next increment's, not in this record); the cut is a generator patch beside its netlist, not landed, and `0002` stays proposed for the 5 V design |
