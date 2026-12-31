# spec

Specification and decision records. Issue #1, which
was to ratify the 5 V target spec, closed on 2026-12-07 without a ratified
record, and its PR #6 was not merged, so record `0001` is not on `main`.

| Record | Status | Scope |
|---|---|---|
| [0001 — Target specification](https://github.com/2AMLogic/gf180-charge-pump/pull/6) (PR #6, closed unmerged, not on `main`) | proposed; its ratification issue #1 [closed on 2026-12-07](https://github.com/2AMLogic/gf180-charge-pump/issues/1#issuecomment-7477089315) without a ratified 5 V record; S7 number withdrawn pending the variant below | S1–S11 for the 10 mA target |
| [run3-demo-variant.md](run3-demo-variant.md) | proposed | minimum demo-size shuttle variant (#86): shuttle floor, on-die vs. off-die capacitors, proposed S7 restatement |
| [0002 — EN-low standby current](0002-en-low-standby.md) | proposed | amends 0001 row S11: a gated EN-low standby bound for the bias-cut candidate (#144), with its VOUT, S4, S8 and area evidence |
| [hv-variant.md](hv-variant.md) | RATIFIED | Run 3 standalone HV1–HV9 (#147). The 0.25 mA loaded hold misses HV2 at low line and fast hot in the 24 µs runs of the macro before the stage-1 repair (#271). The forward-junction HV6 FAIL persists. The nominal EN-low cold start from an unpowered circuit misses HV8 on the December 16 pump. The eight-unit bypass clears the former five-sentinel reverse FAIL (#260) with ideal conductors. Physical wire resistance remains open. Antifuse C1 is a later-run target. |
| [0003 — PGOOD for the OTP program supply](0003-pgood.md) | proposed | amends 0001 §6 with worst-case trip ranges, host timing and waveform checks for the 10 mA program pulse (#215) |
| [0004 — HV stress-screen and output-row corner set](0004-hv-stress-screen-corners.md) | RATIFIED | Four 3.63 V corners join the stress screen (D1) and output rows HV2, HV3, HV5 and HV7 (D3), nine in all. HV4 and HV8 keep their five sentinels. D2 requires at least 100 mV of plate headroom at every corner. The 64-unit target gave 104.0 mV at `fs`, −40 °C on the earlier routing. West-port startup probes give 113.2 mV minimum with 32 units and 117.8 mV with 64. The installed eight remain a disclosed D2 FAIL. §8 records the north-port repair's HV2 pass at 250 µA over nine corners with ideal conductors beside the two full-window HV2 failures of the macro before it. |
| [0005 — HV EN-low standby current](0005-hv-standby.md) | proposed | amends HV8 of hv-variant.md (#144): a gated EN-low standby bound for the high-voltage pump with the EN-low bias cut, with its standby, recovery, charged-output disable (at the committed step and at half of it), stress and area evidence at the five sentinels; the cut is a generator patch beside its netlist, not landed, and `0002` stays proposed for the 5 V design |
| [0006 — HV output divider](0006-hv-output-divider.md) | proposed | changes HV3's condition cell in hv-variant.md and no bound (#271): the output divider moves from 60:10 to 62:10 and the nominal clamp target from 8.5 V to 8.7 V with the `diode` stage-1 repair the operator chose on 2026-12-22; the circuit landed on 2026-12-23 and the record waits on the EE and market reviews |
