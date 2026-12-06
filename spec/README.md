# spec

Ratified specification and decision records. Empty until issue #1 closes.

| Record | Status | Scope |
|---|---|---|
| [0001 — Target specification](https://github.com/2AMLogic/gf180-charge-pump/issues/1) (PR #6, not on `main`) | proposed; S7 number withdrawn pending the variant below | S1–S11 for the 10 mA target |
| [run3-demo-variant.md](run3-demo-variant.md) | proposed | minimum demo-size shuttle variant (#86): shuttle floor, on-die vs. off-die capacitors, proposed S7 restatement |
| [0002 — EN-low standby current](0002-en-low-standby.md) | proposed | amends 0001 row S11: a gated EN-low standby bound for the bias-cut candidate (#144), with its VOUT, S4, S8 and area evidence |
| [hv-variant.md](hv-variant.md) | proposed | Run 3 standalone demonstrator rows HV1–HV9 (#147): 8.0–9.0 V at 0.25 mA on `pfet_10v0_asym`, unrelaxed HV6 0.30 V forward-junction and 6.0 V reverse limits with disclosed FAILs (#260), antifuse C1 recorded as a later-run integration target; no 5 V row changes |
| [0003 — PGOOD for the OTP program supply](0003-pgood.md) | proposed | amends 0001 §6 with worst-case trip ranges, host timing and waveform checks for the 10 mA program pulse (#215) |
| [0004 — HV6 stress-screen corner set](0004-hv-stress-screen-corners.md) | proposed | changes the corner column of HV6 in hv-variant.md and no bound (#266): four 3.63 V corners join the stress screen, nine in all, and the reference bypass is sized on the nine corners (64 units, thinnest margin 104.0 mV at `fs`, −40 °C); HV2–HV8 keep their sentinels |
