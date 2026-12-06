# spec

Ratified specification and decision records. Empty until issue #1 closes.

| Record | Status | Scope |
|---|---|---|
| [0001 — Target specification](https://github.com/2AMLogic/gf180-charge-pump/issues/1) (PR #6, not on `main`) | proposed; S7 number withdrawn pending the variant below | S1–S11 for the 10 mA target |
| [run3-demo-variant.md](run3-demo-variant.md) | proposed | minimum demo-size shuttle variant (#86): shuttle floor, on-die vs. off-die capacitors, proposed S7 restatement |
| [0002 — EN-low standby current](0002-en-low-standby.md) | proposed | amends 0001 row S11: a gated EN-low standby bound for the bias-cut candidate (#144), with its VOUT, S4, S8 and area evidence |
| [hv-variant.md](hv-variant.md) | proposed | Run 3 standalone HV1–HV9 (#147). The 0.25 mA loaded hold misses HV2 at low line and in the fast-hot study (#271). The forward-junction HV6 FAIL persists. The eight-unit bypass clears the former five-sentinel reverse FAIL (#260). Antifuse C1 is a later-run target. |
| [0003 — PGOOD for the OTP program supply](0003-pgood.md) | proposed | amends 0001 §6 with worst-case trip ranges, host timing and waveform checks for the 10 mA program pulse (#215) |
| [0004 — HV6 stress-screen corner set](0004-hv-stress-screen-corners.md) | proposed | Four added 3.63 V corners for HV6 (D1, #266) and the output rows (D3, #271). D2 proposes 64 bypass units based on the nine-corner study. |
