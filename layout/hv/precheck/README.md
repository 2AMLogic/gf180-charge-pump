# High-voltage pump quarter-slot wafer.space precheck

**Density-clean and four-pin connected on the published deck; 6 gating PFET DRC markers remain (#210).** Running the published wafer.space precheck 1.8.2 (`gf180mcuD`, open_pdks `90e033b`) on the filled, four-pin-connected `CHARGE_PUMP_HV` die inside the standalone `slot_0p5x0p5` frame reports **0 KLayout density markers** (vs **62** on the unfilled frame-only control), **0 zero-area polygon markers**, **0 antenna markers**, **6 KLayout DRC markers** (`3 × DF.13_MV` and `3 × MDN.17`, all inside `PFET_10V0_ASYM_PAIR_W40_L0P6`, identical to the block-level run), and **1,008 non-gating Magic DRC warnings** (`0` on the frame-only control, none added by the fill or the routing). The macro carries the stage-1 shunt repair of issue #271 (549 devices). The die of the macro before it failed on the same six markers ([its receipts](../probes/former-macro/precheck/results.json)). The die passes `KLayout.CheckTopLevel`, `KLayout.CheckSize` (`0p5x0p5`, 5LM stack, `GUARD_RING_MK`, `0.001 µm` DBU), and `KLayout.CheckPadMask` (CoB, all 56 pad openings).

Full-die foundry LVS (`gf180mcu.lvs`, `run_mode=deep`) matches all **549 devices**, **57 nets**, and **5 pins** of `CHARGE_PUMP_HV` against [the archived eight-unit foundry reference](../probes/bypass8-west-vout/foundry-reference.spice) through the four routed bond pads (`VDD`, `VSS`, `EN`, `PGOOD`), with `VOUT` deliberately unrouted and isolated. Only an official pass establishes precheck success; the `VOUT` HV pad path and the December 10 disposition on foundry PR #55 remain open (#210/#147).

> **Which stream.** This precheck ran on `9d74d6ae…`, the `CHARGE_PUMP_HV` stream with all five ports in the north pad row, kept in [`../probes/north-vout`](../probes/north-vout/README.md). Issue #374 has since moved `vout` to the west edge and closed the pad row. The record was not repeated, so "the macro" below is that stream, and the composer still pins that hash. The current 64-unit layout has its own [block checks](../README.md#physical-verification). The archived die shares its foundry schematic with the eight-unit west-port layout.

## Checked inputs and pins

| Input | Revision or SHA-256 |
| --- | --- |
| Routed HV macro (`CHARGE_PUMP_HV`) of 2026-12-23, now at [`../probes/north-vout/charge_pump_hv.gds`](../probes/north-vout/README.md) | `9d74d6aeea82f53370cc8d9a6424ed6f8cedec31234d56c6269a5360c1fbd3ae` |
| [wafer.space template](https://github.com/wafer-space/gf180mcu-project-template/tree/01a69b1d2581e11bb1fa3cdd433ccd70d85929be), 5 V (`gf180mcu_fd_io`), `slot_0p5x0p5` | `01a69b1d2581e11bb1fa3cdd433ccd70d85929be` (CI artifact `15121984120` `0p5x0p5_5v_gds`, `chip_top.gds` `02e8be71bef73b4cd4beb5eeccb375a32bda9332e04c23e1f8fd0fb66c218c4a`) |
| [Composed die](charge_pump_hv_quarter.oas), top `charge_pump_hv_quarter` (filled, 4-pin routed) | `0bd64b648d15318697e094a447844719ce007bd348bf0551adad2996d1e7e576` (177,127 bytes) |
| [Frame-only control](frame_only.oas), top `charge_pump_hv_quarter` | `bc5ffc942b2a49320c36a3e9395181ba86a47da926d11008c1e3eedc28fe0307` (104,629 bytes) |
| [Archived foundry LVS reference](../probes/bypass8-west-vout/foundry-reference.spice) | `1983ef7273f52388afb8c09f6698cf3884a8e6fc89d6f3f88267734636ebc491` (549 devices) |
| Official precheck 1.8.2 container (`wafer-space/gf180mcu-precheck` @ `2b68a0be`) | `ghcr.io/wafer-space/gf180mcu-precheck@sha256:748cb125b06fe82c66c783c51a1ef63cdddde1e0851ded1939b607f2a5266e14` |
| Container `precheck.py` | `ffdc8da31a2ec69eee95d18190a044957d148d7ed217ab553726e0c2825cc4d8` |
| Container PDK (`gf180mcuD`) | `open_pdks 90e033ba34bd5ee3091c8ea0d61c04c5f038fd74` |
| Container rule files (`comp.rb`, `ldnmos.rb`, `gf180mcuD.tech`) | `2f023538...`, `f026a12c...`, `5ef3b58f...` (full digests in [`results.json`](results.json)) |

The [composer](compose_die.py) retains the `0/0` die outline, seal ring, foundry I/O ring (56 pads, fillers, 4 corners), and wafer.space ID and logo instances (430 frame instances total) from the pinned `slot_0p5x0p5` frame and omits the template example core and whole-chip fill so they cannot overlap `CHARGE_PUMP_HV`. The [assembly helper](die_assembly.py) then places `CHARGE_PUMP_HV` unchanged, routes four of its pins to north pads (`PAD_ROUTING`), and generates the whole-chip dummy fill (`COMP_FILL`, `POLY2_FILL`, `METAL1_FILL`, `METAL2_FILL`).

- **Die extent**: `(0.0, 0.0)`–`(1936.0, 2531.0) µm` at `0.001 µm` DBU (`4.900016 mm²`).
- **Template core window**: `(442.0, 442.0)`–`(1494.0, 2089.0) µm` (`1052.0 × 1647.0 µm`).
- **Macro placement**: `CHARGE_PUMP_HV` (`831.31 × 1034.25 µm`, local extent `(-17.6, 0.0)`–`(813.71, 1034.25) µm`) placed at R0, scale 1, translation `(+569.0, +748.0) µm`: centred on the core window, the translation truncated to whole microns.
- **Placed macro extent**: `(551.4, 748.0)`–`(1382.71, 1782.25) µm` — strictly inside the core window with clearances of **109.40 µm** left, **111.29 µm** right, **306.00 µm** bottom, and **306.75 µm** top.
- **Macro pins**: five `20 × 20 µm` M5 pads labelled on `81/10`, flush with the macro's top edge. The composer reads each pin box from the placed cell (the M5 shape under its label) instead of tabulating it: `vdd (569, 1762.25)`–`(589, 1782.25)`, `vss (609, 1762.25)`–`(629, 1782.25)`, `en (649, 1762.25)`–`(669, 1782.25)`, `vout (689, 1762.25)`–`(709, 1782.25)`, `pgood (729, 1762.25)`–`(749, 1782.25) µm`.
- **Geometry integrity**: zero frame polygons (other than the `0/0` die outline) overlap the translated macro extent, and a per-layer polygon XOR between the placed `CHARGE_PUMP_HV` subcell and the standalone [north-port macro](../probes/north-vout/charge_pump_hv.gds) finds **0 differing polygons** across all **29** source layers.

Note that this standalone placement verifies the `slot_0p5x0p5` outline (`1052 × 1647 µm` core). Antifuse integration carries its own area allocation (`0.030 mm²` if the VPP pad is removed) and is tracked separately.

## Pad assignment and 3.3 V domain check

The four pins that operate within the 3.3 V supply domain (`VDD`, `VSS`, `EN`, `PGOOD`) are routed on `M5` north from the placed pin, jog once on `M4` clear of the macro extent (`Via4` at each turn), and run on `M5` to a `Via4`/`M4`/`Via3`/`M3`/`Via2` landing on an `M2` bar that overlaps the inner M2 of four existing `slot_0p5x0p5` north pads (no pad cell is retyped; `CheckPadMask` and `frame_only.oas` remain identical). **`VOUT` is deliberately left unrouted** — no result here implies an output reaches a pad. Machine-readable record: [`pad_assignment.json`](pad_assignment.json); the composer writes the same route geometry into [`charge_pump_hv_quarter.compose.json`](charge_pump_hv_quarter.compose.json) under `pad_routing`.

| Macro pin | Placed pin box (`81/0`, µm) | Top-level bond pad | `slot_0p5x0p5` pad name | Pad cell (`gf180mcu_fd_io`) | Pad opening (`37/0`, µm) | `M4` jog (µm) | Route width (µm) | Domain & rating check |
| --- | --- | --- | --- | --- | --- | --- | ---: | --- |
| `en` | `(649, 1762.25)`–`(669, 1782.25)` | `EN` | `analog[2].pad` (North #1) | `gf180mcu_fd_io__asig_5p0` | `(522, 2443)`–`(582, 2503)` | `(548, 1860.25)`–`(666, 1866.25)` | 6.0 | Stays in `[VSS, VDD]` (`0–3.63 V`); drives only 6 V gates (`MXOSC_XNAND2_XM_0` `nfet_06v0`, `MXOSC_XPAND2_XM_0` `pfet_06v0`); `D2`/`D3` reverse-biased |
| `vss` | `(609, 1762.25)`–`(629, 1782.25)` | `VSS` | `dvss_pads[2].pad` (North #2) | `gf180mcu_fd_io__dvss` | `(626, 2443)`–`(686, 2503)` | `(609, 1800.25)`–`(656, 1820.25)` | 20.0 | 0 V ground; padring ties `dvss_pads[0..2].pad` and `vss_pads[0].pad` |
| `vdd` | `(569, 1762.25)`–`(589, 1782.25)` | `VDD` | `dvdd_pads[2].pad` (North #3) | `gf180mcu_fd_io__dvdd` | `(730, 2443)`–`(790, 2503)` | `(569, 1900.25)`–`(770, 1920.25)` | 20.0 | 3.3 V supply (`2.97–3.63 V`); padring ties `dvdd_pads[0..2].pad` and `vdd_pads[0].pad` (`DVDD = VDD`) |
| `pgood` | `(729, 1762.25)`–`(749, 1782.25)` | `PGOOD` | `analog[1].pad` (North #4) | `gf180mcu_fd_io__asig_5p0` | `(834, 2443)`–`(894, 2503)` | `(736, 1960.25)`–`(868, 1966.25)` | 6.0 | Stays in `[VSS, VR] ⊆ [VSS, VDD]` (`0–~2.9 V`); driven by 3.3 V inverter (`MXPG_XINV_XN_0` `nfet_03v3`, `MXPG_XINV_XP_0` `pfet_03v3`) powered by regulated `VR <= VDD`; `D2`/`D3` reverse-biased |
| `vout` | `(689, 1762.25)`–`(709, 1782.25)` | *Unrouted* | *None* | *None* | *None* | *None* | — | **Deliberately unrouted**: `8–9 V` output would forward-bias `D3` (`ASIG5V -> DVDD = 3.3 V`) on `gf180mcu_fd_io__asig_5p0` (`spec/run3-demo-variant.md`); HV pad path stays open under #210/#147 |

Every `M4` jog lies outside the placed macro extent `(551.4, 748.0)`–`(1382.71, 1782.25) µm`: the lowest is the `VSS` jog, **18.0 µm** above the macro's top edge. Inside the extent, only each net's own `M5` trace overlaps its own pin; the composer rejects a route that comes within `2.0 µm` of another net or another pin, and rejects any `M4`, via or `M2` route shape that enters the macro.

Traced directly from [the archived eight-unit foundry reference](../probes/bypass8-west-vout/foundry-reference.spice) (`1983ef72...`, 549 devices):
- **`en`** connects solely to the gates of `MXOSC_XNAND2_XM_0` (`nfet_06v0`, line 101, source/bulk `vss`) and `MXOSC_XPAND2_XM_0` (`pfet_06v0`, line 103, source/bulk `vr`). Driven in `[0, VDD]` (`≤ 3.63 V`), every terminal pair stays well inside the 6.0 V transistor rating and inside the 5 V pad's `[DVSS, DVDD]` ESD diode window.
- **`pgood`** connects solely to the drains of `MXPG_XINV_XN_0` (`nfet_03v3`, line 344, source/bulk `vss`) and `MXPG_XINV_XP_0` (`pfet_03v3`, line 345, source/bulk `vr`). `vr` is regulated strictly downward from `vdd` through 40 `pfet_03v3` pass fingers (`MXDRV_XPASS_XT_0..39`, lines 44–83, `2.4 × Vref ≈ 2.88 V ≤ VDD`) and shares no device with a pumped HV node (`v1`, `v2`, `vout`). Every node on `MXPG_XINV` stays within its 3.63 V rating, `D2`/`D3` on `asig_5p0` stay reverse-biased, and using `asig_5p0` avoids static PMOS crowbar current that a `VDD`-powered digital buffer (`bi_24t`) could draw when `PGOOD = VR < VDD` at high line (`3.63 V`).

## Whole-chip dummy fill

Generated deterministically in [`die_assembly.py`](die_assembly.py) with all coordinates on the `0.005 µm` manufacturing grid:

| Fill cell | Layer | Tile geometry | Placement scope and keepouts | Tile count | Added area (µm²) | Global ratio on the committed die |
| --- | --- | --- | --- | ---: | ---: | --- |
| `COMP_FILL` | `22/4` | `4.0 × 4.0 µm` on `14.0 µm` pitch | Whole die (including under MIM capacitors where `DCF.1a` requires active fill); strictly clear of `COMP` (+4.0 µm), `Poly2` (+2.0 µm), `NWELL`/`LVPWELL`/`DUALGATE` (+1.8 µm), `DNWELL`/`LDMOS` (+4.5 µm), `RES_MK`/`NDMY`/`BJT` (+4.0 µm), `IND_MK` (+3.5 µm), `PAD` (+5.0 µm), `GUARD_RING_MK` (+10.5 µm) | 10,713 | 171,268.0 | `COMP` **31.50%** (spec 25–70%) |
| `POLY2_FILL` | `30/4` | `6.0 × 10.0 µm` on `14.0 µm` pitch (offset `+6.0 µm` X) | Open core strictly outside `CHARGE_PUMP_HV` (+10 µm), frame/ID cells (+10 µm), `COMP_FILL` (+2.0 µm, satisfying `DCF.5` after `ReadLayout` remaps `30/4 -> 30/0`), `PMNDMY`/`PAD`/`GUARD_RING_MK` | 5,538 | 332,280.0 | `Poly2` **17.80%** (spec ≥ 14%) |
| `METAL1_FILL` | `34/4` | `6.0 × 6.0 µm` on `10.0 µm` pitch | Open core strictly outside `CHARGE_PUMP_HV` (+6 µm), frame/ID cells (+6 µm), `PAD_ROUTING` (+6 µm), drawn `M1` (+3 µm), `PMNDMY`/`PAD`/`GUARD_RING_MK` | 10,119 | 364,284.0 | `Metal1` **36.26%** (spec > 30%) |
| `METAL2_FILL` | `36/4` | `6.0 × 6.0 µm` on `10.0 µm` pitch (offset `+2.0, +2.0 µm`) | Same open-core keepout + drawn `M2` (+3 µm) | 10,408 | 374,688.0 | `Metal2` **37.48%** (spec > 30%) |

The ratios are the drawn and dummy shapes of each layer, merged, over the die extent, read from the committed OASIS; the precheck's own density stage reports 0 markers. `Metal3` (44.31%), `Metal4` (49.43%), and `Metal5`/`MetalTop` (50.06%) already exceed 30% without additional fill. Zero fill shapes overlap `CHARGE_PUMP_HV` FEOL devices or any of the 56 pad openings.

## Full-die stage results

Both runs executed offline (`--network=none`) inside the pinned container (Python 3.13.13, KLayout 0.30.13, Magic 8.3.706, LibreLane 3.1.0.dev8) with `--slot 0p5x0p5 --cob --id DEADBEEF` and exited **1** after stage 17 (`KLayout.WriteLayout`) because deferred checker errors allow all 17 stages to complete.

| Public flow stage | Composed die (`charge_pump_hv_quarter.oas`) | Frame-only control (`frame_only.oas`) |
| --- | --- | --- |
| `KLayout.ReadLayout` | Passed, read OASIS and remapped dummy layers (`30/4`, `34/4`, `36/4`, `42/4`, `46/4`, `81/4`) | Same |
| `KLayout.CheckTopLevel` | Passed, single top `charge_pump_hv_quarter` | Same |
| `KLayout.CheckSize` | Passed origin, 0.001 µm DBU, 5LM layers, `GUARD_RING_MK`, `0p5x0p5` extent | Passed |
| `KLayout.CheckPadMask` | Passed CoB pad mask (all 56 openings) | Passed |
| `KLayout.GenerateID` | Inserted test ID `DEADBEEF` | Same |
| `KLayout.Render` | Produced full-die render | Produced frame render |
| `KLayout.Density` / `Checker.KLayoutDensity` | **0 markers, passed** | 62 markers (deferred error, unfilled frame) |
| `KLayout.ZeroAreaPolygons` / `Checker.KLayoutZeroAreaPolygons` | **0, passed** | 0, passed |
| `KLayout.Antenna` / `Checker.KLayoutAntenna` | **0, passed** | 0, passed |
| `Magic.DRC` / `Checker.MagicDRC` | 1,008 markers (non-gating warning, `ERROR_ON_MAGIC_DRC=False`, none added by fill or routing) | 0, passed |
| `KLayout.DRC` / `Checker.KLayoutDRC` | 6 markers (deferred error, `all,-antenna,-density,-cup`, none added by fill or routing) | 0, passed |
| `KLayout.WriteLayout` | Wrote final OASIS | Wrote final OASIS |

Full metrics, rule counts, warnings, and errors are recorded in [`results.json`](results.json); the joined marker-by-marker table across both runs is in [`markers.tsv`](markers.tsv).

## Full-die LVS verification

Running the pinned container's unmodified foundry LVS deck (`gf180mcu.lvs`, `run_mode=deep`, `metal_level=5LM`, `metal_top=11K`, `mim_option=B`, `mim_cap=2`) on `charge_pump_hv_quarter.oas` via [`verify_lvs.py`](verify_lvs.py) ([`lvs_results.json`](lvs_results.json)):

- **`CHARGE_PUMP_HV` circuit match**: **549 / 549 devices**, **57 / 57 nets**, **5 / 5 pins** match [the archived eight-unit foundry reference](../probes/bypass8-west-vout/foundry-reference.spice) (`status: "match"`). The device count equals the element count of the reference subcircuit.
- **Pad-to-macro connectivity**: the top-level instance `X$1 VDD PGOOD EN VSS CHARGE_PUMP_HV` connects the four routed macro pins (`vdd`, `vss`, `en`, `pgood`) directly to the four distinct bond-pad nets (`VDD`, `VSS`, `EN`, `PGOOD`). Each of `EN` and `PGOOD` attaches only to `CHARGE_PUMP_HV` and the four `diode_pd2nw_06v0` ESD diode fingers of its `gf180mcu_fd_io__asig_5p0` pad. `vout` is not promoted to any top-level net.
- **Reproducibility**: the extracted top-level netlist is not byte-reproducible (its first line carries the extraction time and the numbering of parallel devices varies per run), so the record carries no netlist digest; `verify_lvs.py --check` compares the statuses, the pair counts and the pin-to-pad mapping.
- **Scope**: the comparison covers the `CHARGE_PUMP_HV` circuit pair and its pin-to-pad mapping. The top-level circuit does not match (`top_level.status: "nomatch"`; 24,348 device pairs and 4,224 net pairs `Mismatch`), because the reference wraps the macro alone and the frame's pad-ring devices have no schematic counterpart.
- **Negative control**: removing the `EN` M4 horizontal jog in `PAD_ROUTING` disconnects `CHARGE_PUMP_HV.en` from bond pad `EN` (extracted net becomes anonymous `\$I6477`, `pad_connections_match: false`).

## Marker attribution

### KLayout DRC (gating: 6 vs 0)

All six markers appear inside `PFET_10V0_ASYM_PAIR_W40_L0P6` and match the standalone block run (`layout/hv/verification.json`):

- **`DF.13_MV` (3 markers)** and **`MDN.17` (3 markers)** in `PFET_10V0_ASYM_PAIR_W40_L0P6`.
- **0 markers** from any other KLayout DRC rule (`DCF.*`, `DPF.*`, `DM*`, `M*`, `MT.*`, `MSLOT*`, `V*`, `PL.*`, `CO.4`, `GR.*`, seal ring, pad routing, or dummy fill).
- Applying only the two rule-file changes from [foundry PR #55](https://github.com/fossi-foundation/globalfoundries-pdk-libs-gf180mcu_fd_pv/pull/55) (`65f63b4`) cleared all six in the paired block run on this same container image ([`../deck-comparison.json`](../deck-comparison.json)). Disposition of these six markers is tracked on #210.

### KLayout Density (gating: 0 vs 62)

- **0 density markers** on the filled, connected die (`0 × DCF.1a`, `0 × DCF.1b`, `0 × DCF.1d`, `0 × PL.8`, `0 × M1.4`, `0 × M2.4`, `0 × M3.4`, `0 × M4.4`, `0 × M5.4`, `0 × MT.3`).
- All 62 density markers in `markers.tsv` (`59 × DCF.1a`, `1 × M1.4`, `1 × M2.4`, `1 × PL.8`) occur solely on the unfilled `frame_only.oas` control.

### Magic DRC (non-gating warning: 1,008 vs 0)

The public precheck configures `ERROR_ON_MAGIC_DRC=False`, so Magic DRC logs warnings without failing the flow. Every Magic marker overlays `CHARGE_PUMP_HV` (zero on `frame_only.oas`, zero added by pad routing or dummy fill):

- **948 markers under `PL.4` (364), `PL.5a` (296) and `PL.6` (288)**, the same counts as on the former macro, and the rule mix an earlier record traced to the 10 V asymmetric LDMOS subcells, `XP3_XM`–`XP10_XM` (32 `PFET_10V0_ASYM_PAIR_W40_L0P6` pairs) and `XSH2_XCLAMP_HI` / `XSH2_XCLAMP_LO` (4 `NFET_10V0_ASYM_PAIR_W40_L0P6` pairs). Neither the reference bypass nor the stage-1 repair changed those cells; the per-cell attribution was not repeated on this macro. Magic 8.3.706's `gf180mcuD.tech` does not model asymmetric 10 V LDMOS geometry properly (the same tool limitation noted in [`../README.md`](../README.md)). KLayout DRC reports zero `PL.4`, `PL.5a`, or `PL.6` markers on the same die.
- **60 markers under `HRES.7` (58) and `HRES.3` (2)** on high-resistance poly geometry, the same counts as on the former macro. An earlier record traced them to the 27 `ppolyf_u_1k` / `ppolyf_u_1k_6p0` resistor cells and to `XSH1_XERR` and `XSH2_XERR`; that attribution was not repeated either. KLayout DRC reports zero `HRES.3` or `HRES.7` markers on the same die.

## Replay

Recompose `charge_pump_hv_quarter.oas` from the committed `frame_only.oas`, capture the composer's JSON, and verify both are byte-identical to the committed files:

```sh
work=$(mktemp -d)
uv run --no-project --script layout/hv/precheck/compose_die.py \
  layout/hv/precheck/frame_only.oas "$work/charge_pump_hv_quarter.oas" \
  > "$work/charge_pump_hv_quarter.compose.json"
cmp layout/hv/precheck/charge_pump_hv_quarter.oas "$work/charge_pump_hv_quarter.oas"
cmp layout/hv/precheck/charge_pump_hv_quarter.compose.json "$work/charge_pump_hv_quarter.compose.json"
```

The composer reads the archived north-port macro, [`../probes/north-vout/charge_pump_hv.gds`](../probes/north-vout/charge_pump_hv.gds) (`9d74d6ae…`), directly; it does not open the live `layout/hv/charge_pump_hv.gds`, and its hash guard rejects any other revision before a die is written.

The composer's JSON is the record the report runner reads for the `placement` block: it carries the checked placement fields next to the `output_sha256` of the OASIS the composer wrote, plus the `pad_routing` and `dummy_fill` blocks. Keep [`charge_pump_hv_quarter.compose.json`](charge_pump_hv_quarter.compose.json) next to the die whenever the die is recomposed.

Run full-die foundry LVS (including the `EN`-open negative control) and verify against committed `lvs_results.json`:

```sh
uv run --no-project --script layout/hv/precheck/verify_lvs.py --check
```

Run the pinned official precheck 1.8.2 container on both streams and compare against committed `results.json` and `markers.tsv`:

```sh
python3 layout/hv/precheck/run_precheck.py --work "$work/runs" --threads 2 --workers 1 --check
```

Use a fresh work directory for each live run. Under each stream's directory, the runner saves the input snapshot and writes `provenance.json` once Docker exits with 0 or 1 and the final state, logs, and marker reports exist. The record contains the input SHA-256, pinned image, observed exit code, and report hashes. Before building the report, the runner requires the composer record's `output_sha256` to equal the verified die input digest, so a recomposed die paired with a stale record is rejected before `results.json` or `markers.tsv` is written.

Keep both stream directories together when archiving a run. To verify the archived pair, use the same work directory.

```sh
python3 layout/hv/precheck/run_precheck.py --work "$work/runs" --from-runs --check
```

Replay checks each record against the corresponding OASIS in the checkout, the configured image, and the archived reports. Archives created before the runner recorded provenance require a fresh live run.
