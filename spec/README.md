# spec

Ratified specification and decision records. Empty until issue #1 closes.

| Record | Status | Scope |
|---|---|---|
| [0001 — Target specification](https://github.com/2AMLogic/gf180-charge-pump/issues/1) (PR #6, not on `main`) | proposed; S7 number withdrawn pending the variant below | S1–S11 for the 10 mA target |
| [run3-demo-variant.md](run3-demo-variant.md) | proposed | minimum demo-size shuttle variant (#86): shuttle floor, on-die vs. off-die capacitors, proposed S7 restatement |
| [0002 — EN-low standby current](0002-en-low-standby.md) | proposed | amends 0001 row S11: a gated EN-low standby bound for the bias-cut candidate (#144), with its VOUT, S4, S8 and area evidence |
| [0003 — PGOOD for the OTP program supply](0003-pgood.md) | proposed | amends 0001 §6 with worst-case trip ranges, host timing and waveform checks for the 10 mA program pulse (#215) |
