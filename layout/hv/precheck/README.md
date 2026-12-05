# High-voltage pump quarter-slot wafer.space precheck

**Density-clean and four-pin connected on the published deck; 6 gating PFET DRC markers remain (#210).** Running the published wafer.space precheck 1.8.2 (`gf180mcuD`, open_pdks `90e033b`) on the filled, four-pin-connected `CHARGE_PUMP_HV` die inside the standalone `slot_0p5x0p5` frame reports **0 KLayout density markers** (down from 125 unfilled, vs **62** on the unfilled frame-only control), **0 zero-area polygon markers**, **0 antenna markers**, **6 KLayout DRC markers** (`3 × DF.13_MV` and `3 × MDN.17`, all inside `PFET_10V0_ASYM_PAIR_W40_L0P6` — identical to the block-level run), and **1,004 non-gating Magic DRC warnings** (`0` on the frame-only control). The die passes `KLayout.CheckTopLevel`, `KLayout.CheckSize` (`0p5x0p5`, 5LM stack, `GUARD_RING_MK`, `0.001 µm` DBU), and `KLayout.CheckPadMask` (CoB, all 56 pad openings).

Full-die foundry LVS (`gf180mcu.lvs`, `run_mode=deep`) matches all **448 devices**, **56 nets**, and **5 pins** of `CHARGE_PUMP_HV` against [`../foundry-reference.spice`](../foundry-reference.spice) through the four routed bond pads (`VDD`, `VSS`, `EN`, `PGOOD`), with `VOUT` deliberately unrouted and isolated. Only an official pass establishes precheck success; the `VOUT` HV pad path and the December 10 disposition on foundry PR #55 remain open (#210/#147).

## Checked inputs and pins

| Input | Revision or SHA-256 |
| --- | --- |
| Routed HV macro (`CHARGE_PUMP_HV`), `layout/hv/charge_pump_hv.gds` | `b5079f7fb4b04bfe64cb4ffe0c42ceaefce45fc6139ec9c49104eea8f0191525` |
| [wafer.space template](https://github.com/wafer-space/gf180mcu-project-template/tree/01a69b1d2581e11bb1fa3cdd433ccd70d85929be), 5 V (`gf180mcu_fd_io`), `slot_0p5x0p5` | `01a69b1d2581e11bb1fa3cdd433ccd70d85929be` (CI artifact `15121984120` `0p5x0p5_5v_gds`, `chip_top.gds` `02e8be71bef73b4cd4beb5eeccb375a32bda9332e04c23e1f8fd0fb66c218c4a`) |
| [Composed die](charge_pump_hv_quarter.oas), top `charge_pump_hv_quarter` (filled + 4-pin routed) | `9a656baac36011fddd937feba19a733fdbf0b489172e112dcc75c9f06aeab924` (175,748 bytes) |
| [Frame-only control](frame_only.oas), top `charge_pump_hv_quarter` | `bc5ffc942b2a49320c36a3e9395181ba86a47da926d11008c1e3eedc28fe0307` (104,629 bytes) |
| Official precheck 1.8.2 container (`wafer-space/gf180mcu-precheck` @ `2b68a0be`) | `ghcr.io/wafer-space/gf180mcu-precheck@sha256:748cb125b06fe82c66c783c51a1ef63cdddde1e0851ded1939b607f2a5266e14` |
| Container `precheck.py` | `ffdc8da31a2ec69eee95d18190a044957d148d7ed217ab553726e0c2825cc4d8` |
| Container PDK (`gf180mcuD`) | `open_pdks 90e033ba34bd5ee3091c8ea0d61c04c5f038fd74` |
| Container rule files (`comp.rb`, `ldnmos.rb`, `gf180mcuD.tech`) | `2f023538...`, `f026a12c...`, `5ef3b58f...` (full digests in [`results.json`](results.json)) |

The [composer](compose_die.py) and [assembly helper](die_assembly.py) retain the `0/0` die outline, seal ring, foundry I/O ring (56 pads, fillers, 4 corners), and wafer.space ID and logo instances (430 frame instances total) from the pinned `slot_0p5x0p5` frame, place `CHARGE_PUMP_HV` unchanged, add the four-pin north pad hookup (`PAD_ROUTING`), and generate deterministic whole-chip dummy fill (`COMP_FILL`, `POLY2_FILL`, `METAL1_FILL`, `METAL2_FILL`).

- **Die extent**: `(0.0, 0.0)`–`(1936.0, 2531.0) µm` at `0.001 µm` DBU (`4.900016 mm²`).
- **Template core window**: `(442.0, 442.0)`–`(1494.0, 2089.0) µm` (`1052.0 × 1647.0 µm`).
- **Macro placement**: `CHARGE_PUMP_HV` (`966.29 × 882.73 µm`, local extent `(-17.6, 0.0)`–`(948.69, 882.73) µm`) placed at R0, scale 1, translation `(+502.0, +824.0) µm`.
- **Placed macro extent**: `(484.4, 824.0)`–`(1450.69, 1706.73) µm` — strictly inside the core window with clearances of **42.40 µm** left, **43.31 µm** right, **382.00 µm** bottom, and **382.27 µm** top.
- **Geometry integrity**: zero frame polygons (other than the `0/0` die outline) overlap the translated macro extent, and a per-layer polygon XOR between the placed `CHARGE_PUMP_HV` subcell and standalone `layout/hv/charge_pump_hv.gds` finds **0 differing polygons** across all **29** source layers.

Note that this standalone placement verifies the `slot_0p5x0p5` outline (`1052 × 1647 µm` core). Antifuse integration carries its own area allocation (`0.030 mm²` if the VPP pad is removed) and is tracked separately.

## Pad assignment and 3.3 V domain check

The four pins that operate within the 3.3 V supply domain (`VDD`, `VSS`, `EN`, `PGOOD`) are routed on `M5`/`Via4`/`M4` through the north channel and dropped via `Via4`/`M4`/`Via3`/`M3`/`Via2` onto the `M2` inner pin bars of four existing `slot_0p5x0p5` north pads (no pad cell is retyped; `CheckPadMask` and `frame_only.oas` remain identical). **`VOUT` is deliberately left unrouted** — no result here implies an output reaches a pad. Machine-readable record: [`pad_assignment.json`](pad_assignment.json).

| Macro pin | Top-level bond pad | `slot_0p5x0p5` pad name | Pad cell (`gf180mcu_fd_io`) | Pad opening (`37/0`, µm) | Route width (µm) | Domain & rating check |
| --- | --- | --- | --- | --- | ---: | --- |
| `en` | `EN` | `analog[2].pad` (North #1) | `gf180mcu_fd_io__asig_5p0` | `(522, 2443)`–`(582, 2503)` | 6.0 | Stays in `[VSS, VDD]` (`0–3.63 V`); drives only 6 V gates (`MXOSC_XNAND2_XM_0` `nfet_06v0`, `MXOSC_XPAND2_XM_0` `pfet_06v0`); `D2`/`D3` reverse-biased |
| `vss` | `VSS` | `dvss_pads[2].pad` (North #2) | `gf180mcu_fd_io__dvss` | `(626, 2443)`–`(686, 2503)` | 20.0 | 0 V ground; padring ties `dvss_pads[0..2].pad` and `vss_pads[0].pad` |
| `vdd` | `VDD` | `dvdd_pads[2].pad` (North #3) | `gf180mcu_fd_io__dvdd` | `(730, 2443)`–`(790, 2503)` | 20.0 | 3.3 V supply (`2.97–3.63 V`); padring ties `dvdd_pads[0..2].pad` and `vdd_pads[0].pad` (`DVDD = VDD`) |
| `pgood` | `PGOOD` | `analog[1].pad` (North #4) | `gf180mcu_fd_io__asig_5p0` | `(834, 2443)`–`(894, 2503)` | 6.0 | Stays in `[VSS, VR] ⊆ [VSS, VDD]` (`0–~2.9 V`); driven by 3.3 V inverter (`MXPG_XINV_XN_0` `nfet_03v3`, `MXPG_XINV_XP_0` `pfet_03v3`) powered by regulated `VR <= VDD`; `D2`/`D3` reverse-biased |
| `vout` | *Unrouted* | *None* | *None* | *None* | — | **Deliberately unrouted**: `8–9 V` output would forward-bias `D3` (`ASIG5V -> DVDD = 3.3 V`) on `gf180mcu_fd_io__asig_5p0` (`spec/run3-demo-variant.md`); HV pad path stays open under #210/#147 |

Traced directly from [`../foundry-reference.spice`](../foundry-reference.spice) (`02ac2a1d...`):
- **`en`** connects solely to the gates of `MXOSC_XNAND2_XM_0` (`nfet_06v0`, line 94, source/bulk `vss`) and `MXOSC_XPAND2_XM_0` (`pfet_06v0`, line 96, source/bulk `vr`). Driven in `[0, VDD]` (`≤ 3.63 V`), every terminal pair stays well inside the 6.0 V transistor rating and inside the 5 V pad's `[DVSS, DVDD]` ESD diode window.
- **`pgood`** connects solely to the drains of `MXPG_XINV_XN_0` (`nfet_03v3`, line 251, source/bulk `vss`) and `MXPG_XINV_XP_0` (`pfet_03v3`, line 252, source/bulk `vr`). `vr` is regulated strictly downward from `vdd` through 40 `pfet_03v3` pass fingers (`MXDRV_XPASS_XT_0..39`, lines 37–76, `2.4 × Vref ≈ 2.88 V ≤ VDD`) with no DC path to any pumped HV node (`v1`, `v2`, `vout`). Every node on `MXPG_XINV` stays within its 3.63 V rating, `D2`/`D3` on `asig_5p0` stay reverse-biased, and using `asig_5p0` avoids static PMOS crowbar current that a `VDD`-powered digital buffer (`bi_24t`) could draw when `PGOOD = VR < VDD` at high line (`3.63 V`).

## Whole-chip dummy fill

Generated deterministically in [`die_assembly.py`](die_assembly.py) with all coordinates on the `0.005 µm` manufacturing grid:

| Fill cell | Layer | Tile geometry | Placement scope and keepouts | Tile count | Added area (µm²) | Precheck global ratio |
| --- | --- | --- | --- | ---: | ---: | ---: |
| `COMP_FILL` | `22/4` | `4.0 × 4.0 µm` on `14.0 µm` pitch | Whole die (including under MIM capacitors where `DCF.1a` requires active fill); strictly clear of `COMP` (+4.0 µm), `Poly2` (+2.0 µm), `NWELL`/`LVPWELL`/`DUALGATE` (+1.8 µm), `DNWELL`/`LDMOS` (+4.5 µm), `RES_MK`/`NDMY`/`BJT` (+4.0 µm), `IND_MK` (+3.5 µm), `PAD` (+5.0 µm), `GUARD_RING_MK` (+10.5 µm) | 10,813 | 173,008.0 | `COMP` **31.43%** (spec 25–70%) |
| `POLY2_FILL` | `30/4` | `6.0 × 10.0 µm` on `14.0 µm` pitch (offset `+6.0 µm` X) | Open core strictly outside `CHARGE_PUMP_HV` (+10 µm), frame/ID cells (+10 µm), `COMP_FILL` (+2.0 µm, satisfying `DCF.5` after `ReadLayout` remaps `30/4 -> 30/0`), `PMNDMY`/`PAD`/`GUARD_RING_MK` | 5,700 | 342,000.0 | `Poly2` **17.97%** (spec ≥ 14%) |
| `METAL1_FILL` | `34/4` | `6.0 × 6.0 µm` on `10.0 µm` pitch | Open core strictly outside `CHARGE_PUMP_HV` (+6 µm), frame/ID cells (+6 µm), `PAD_ROUTING` (+6 µm), drawn `M1` (+3 µm), `PMNDMY`/`PAD`/`GUARD_RING_MK` | 9,876 | 355,536.0 | `Metal1` **35.99%** (spec > 30%) |
| `METAL2_FILL` | `36/4` | `6.0 × 6.0 µm` on `10.0 µm` pitch (offset `+2.0, +2.0 µm`) | Same open-core keepout + drawn `M2` (+3 µm) | 10,124 | 364,464.0 | `Metal2` **37.23%** (spec > 30%) |

`Metal3` (44.29%), `Metal4` (49.27%), and `Metal5`/`MetalTop` (49.93%) already exceed 30% without additional fill. Zero fill shapes overlap `CHARGE_PUMP_HV` FEOL devices or any of the 56 pad openings.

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
| `Magic.DRC` / `Checker.MagicDRC` | 1,004 markers (non-gating warning, `ERROR_ON_MAGIC_DRC=False`, 0 new from fill/routing) | 0, passed |
| `KLayout.DRC` / `Checker.KLayoutDRC` | 6 markers (deferred error, `all,-antenna,-density,-cup`, 0 new from fill/routing) | 0, passed |
| `KLayout.WriteLayout` | Wrote final OASIS | Wrote final OASIS |

Full metrics, rule counts, warnings, and errors are recorded in [`results.json`](results.json); the joined marker-by-marker table across both runs is in [`markers.tsv`](markers.tsv).

## Full-die LVS verification

Running the pinned container's unmodified foundry LVS deck (`gf180mcu.lvs`, `run_mode=deep`, `metal_level=5LM`, `metal_top=11K`, `mim_option=B`, `mim_cap=2`) on `charge_pump_hv_quarter.oas` via [`verify_lvs.py`](verify_lvs.py) ([`lvs_results.json`](lvs_results.json)):

- **`CHARGE_PUMP_HV` circuit match**: **448 / 448 devices**, **56 / 56 nets**, **5 / 5 pins** match [`../foundry-reference.spice`](../foundry-reference.spice) (`status: "match"`).
- **Pad-to-macro connectivity**: the top-level instance `X$2 VDD PGOOD EN VSS CHARGE_PUMP_HV` connects the four routed macro pins (`vdd`, `vss`, `en`, `pgood`) directly to the four distinct bond-pad nets (`VDD`, `VSS`, `EN`, `PGOOD`). Each of `EN` and `PGOOD` attaches only to `CHARGE_PUMP_HV` and the four `diode_pd2nw_06v0` ESD diode fingers (`A=150p`, `P=106u`) of its `gf180mcu_fd_io__asig_5p0` pad. `vout` is not promoted to any top-level net.
- **Negative control**: removing the `EN` M4 horizontal jog in `PAD_ROUTING` disconnects `CHARGE_PUMP_HV.en` from bond pad `EN` (extracted net becomes anonymous `\$I6472`, `pad_connections_match: false`).

## Marker attribution

### KLayout DRC (gating: 6 vs 0)

All six markers appear inside `PFET_10V0_ASYM_PAIR_W40_L0P6` and match the standalone block run (`layout/hv/verification.json`):

- **`DF.13_MV` (3 markers)** and **`MDN.17` (3 markers)** in `PFET_10V0_ASYM_PAIR_W40_L0P6`.
- **0 markers** from any other KLayout DRC rule (`DCF.*`, `DPF.*`, `DM*`, `M*`, `MT.*`, `MSLOT*`, `V*`, `PL.*`, `CO.4`, `GR.*`, seal ring, pad routing, or dummy fill).
- Applying only the two rule-file changes from [foundry PR #55](https://github.com/fossi-foundation/globalfoundries-pdk-libs-gf180mcu_fd_pv/pull/55) (`65f63b4`) cleared all six in the paired block run on this same container image ([`../deck-comparison.json`](../deck-comparison.json)). Disposition of these six markers is tracked on #210.

### KLayout Density (gating: 0 vs 62)

- **0 density markers** on the filled, connected die (`0 × DCF.1a`, `0 × DCF.1b`, `0 × DCF.1d`, `0 × PL.8`, `0 × M1.4`, `0 × M2.4`, `0 × M3.4`, `0 × M4.4`, `0 × M5.4`).
- All 62 density markers in `markers.tsv` (`59 × DCF.1a`, `1 × M1.4`, `1 × M2.4`, `1 × PL.8`) occur solely on the unfilled `frame_only.oas` control.

### Magic DRC (non-gating warning: 1,004 vs 0)

The public precheck configures `ERROR_ON_MAGIC_DRC=False`, so Magic DRC logs warnings without failing the flow. Every Magic marker overlays `CHARGE_PUMP_HV` (zero on `frame_only.oas`, zero added by pad routing or dummy fill):

- **948 markers on the 10 V asymmetric LDMOS subcells** (`PL.4`: 364, `PL.5a`: 296, `PL.6`: 288) inside `XP3_XM`–`XP10_XM` (32 `PFET_10V0_ASYM_PAIR_W40_L0P6` pairs) and `XSH2_XCLAMP_HI` / `XSH2_XCLAMP_LO` (4 `NFET_10V0_ASYM_PAIR_W40_L0P6` pairs). KLayout DRC reports zero `PL.4`, `PL.5a`, or `PL.6` markers on the same geometry.
- **56 markers on the poly resistor subcells** (`HRES.7`: 54 across the 27 `ppolyf_u_1k` / `ppolyf_u_1k_6p0` resistor cells; `HRES.3`: 2 on `XSH1_XERR` and `XSH2_XERR`). KLayout DRC reports zero `HRES.3` or `HRES.7` markers on the same geometry.

## Replay

Recompose `charge_pump_hv_quarter.oas` from the committed `frame_only.oas` and verify byte-for-byte identity:

```sh
work=$(mktemp -d)
uv run --no-project --script layout/hv/precheck/compose_die.py \
  layout/hv/precheck/frame_only.oas "$work/charge_pump_hv_quarter.oas"
cmp layout/hv/precheck/charge_pump_hv_quarter.oas "$work/charge_pump_hv_quarter.oas"
```

Run full-die foundry LVS (including the `EN`-open negative control) and verify against committed `lvs_results.json`:

```sh
uv run --no-project --script layout/hv/precheck/verify_lvs.py --check
```

Run the pinned official precheck 1.8.2 container on both streams and compare against committed `results.json` and `markers.tsv`:

```sh
python3 layout/hv/precheck/run_precheck.py --work "$work/runs" --threads 2 --workers 1 --check
```

Use a fresh work directory for each live run. Under each stream's directory, the runner saves the input snapshot and writes `provenance.json` once Docker exits with 0 or 1 and the final state, logs, and marker reports exist. The record contains the input SHA-256, pinned image, observed exit code, and report hashes.

Keep both stream directories together when archiving a run. To verify the archived pair, use the same work directory.

```sh
python3 layout/hv/precheck/run_precheck.py --work "$work/runs" --from-runs --check
```

Replay checks each record against the corresponding OASIS in the checkout, the configured image, and the archived reports. Archives created before the runner recorded provenance require a fresh live run.
