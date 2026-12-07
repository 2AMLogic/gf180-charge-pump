# High-voltage pump quarter-slot wafer.space precheck

**Rejected on the published deck (unfilled frame).** Running the published wafer.space precheck 1.8.2 (`gf180mcuD`, open_pdks `90e033b`) on `CHARGE_PUMP_HV` placed inside the standalone `slot_0p5x0p5` frame reports **6 KLayout DRC markers** (`3 × DF.13_MV` and `3 × MDN.17`, all inside `PFET_10V0_ASYM_PAIR_W40_L0P6`), **122 KLayout density markers** on the unfilled die (vs **62** on the unfilled frame-only control), **0 zero-area polygon markers**, **0 antenna markers**, and **1,008 non-gating Magic DRC warnings** (`0` on the frame-only control). The macro is the one with the eight-unit reference bypass of issue #260; the record before that change is in the git history (`b5079f7f…`). The die passes `KLayout.CheckTopLevel`, `KLayout.CheckSize` (`0p5x0p5`, 5LM stack, `GUARD_RING_MK`, `0.001 µm` DBU), and `KLayout.CheckPadMask` (CoB, all 56 pad openings).

The 6 gating KLayout DRC markers match the block-level verification (`layout/hv/verification.json`) one-to-one with zero macro-to-frame interaction findings. Only an official pass establishes precheck success; whole-chip fill, host pad hookup, and the December 10 disposition on foundry PR #55 remain open.

## Checked inputs and pins

| Input | Revision or SHA-256 |
| --- | --- |
| Routed HV macro (`CHARGE_PUMP_HV`), `layout/hv/charge_pump_hv.gds` | `38102cdc8b93f7c280dedf76eb887b78950e867a8409f180c886b578cfa9eee8` |
| [wafer.space template](https://github.com/wafer-space/gf180mcu-project-template/tree/01a69b1d2581e11bb1fa3cdd433ccd70d85929be), 5 V (`gf180mcu_fd_io`), `slot_0p5x0p5` | `01a69b1d2581e11bb1fa3cdd433ccd70d85929be` (CI artifact `15121984120` `0p5x0p5_5v_gds`, `chip_top.gds` `02e8be71bef73b4cd4beb5eeccb375a32bda9332e04c23e1f8fd0fb66c218c4a`) |
| [Composed die](charge_pump_hv_quarter.oas), top `charge_pump_hv_quarter` | `32dd4d3235560e3c8e7f18c62a0d17b9612b0355815b81038701ef6ad5ba7b3a` (173,500 bytes) |
| [Frame-only control](frame_only.oas), top `charge_pump_hv_quarter` | `bc5ffc942b2a49320c36a3e9395181ba86a47da926d11008c1e3eedc28fe0307` (104,629 bytes) |
| Official precheck 1.8.2 container (`wafer-space/gf180mcu-precheck` @ `2b68a0be`) | `ghcr.io/wafer-space/gf180mcu-precheck@sha256:748cb125b06fe82c66c783c51a1ef63cdddde1e0851ded1939b607f2a5266e14` |
| Container `precheck.py` | `ffdc8da31a2ec69eee95d18190a044957d148d7ed217ab553726e0c2825cc4d8` |
| Container PDK (`gf180mcuD`) | `open_pdks 90e033ba34bd5ee3091c8ea0d61c04c5f038fd74` |
| Container rule files (`comp.rb`, `ldnmos.rb`, `gf180mcuD.tech`) | `2f023538...`, `f026a12c...`, `5ef3b58f...` (full digests in [`results.json`](results.json)) |

The [composer](compose_die.py) retains the `0/0` die outline, seal ring, foundry I/O ring (pads, fillers, corners), and wafer.space ID and logo instances (430 instances total) from the pinned `slot_0p5x0p5` frame and omits the template example core and whole-chip fill so they cannot overlap `CHARGE_PUMP_HV`.

- **Die extent**: `(0.0, 0.0)`–`(1936.0, 2531.0) µm` at `0.001 µm` DBU (`4.900016 mm²`).
- **Template core window**: `(442.0, 442.0)`–`(1494.0, 2089.0) µm` (`1052.0 × 1647.0 µm`).
- **Macro placement**: `CHARGE_PUMP_HV` (`831.31 × 1014.03 µm`, local extent `(-17.6, 0.0)`–`(813.71, 1014.03) µm`) placed at R0, scale 1, translation `(+569.0, +758.0) µm`: centred on the core window, the translation truncated to whole microns.
- **Placed macro extent**: `(551.4, 758.0)`–`(1382.71, 1772.03) µm` — strictly inside the core window with clearances of **109.40 µm** left, **111.29 µm** right, **316.00 µm** bottom, and **316.97 µm** top.
- **Geometry integrity**: zero frame polygons (other than the `0/0` die outline) overlap the translated macro extent, and a per-layer polygon XOR between the placed `CHARGE_PUMP_HV` subcell and standalone `layout/hv/charge_pump_hv.gds` finds **0 differing polygons** across all **29** source layers.

Note that this standalone placement verifies the `slot_0p5x0p5` outline (`1052 × 1647 µm` core). Antifuse integration carries its own area allocation (`0.030 mm²` if the VPP pad is removed) and is tracked separately.

## Full-die stage results

Both runs executed offline (`--network=none`) inside the pinned container (Python 3.13.13, KLayout 0.30.13, Magic 8.3.706, LibreLane 3.1.0.dev8) with `--slot 0p5x0p5 --cob --id DEADBEEF` and exited **1** after stage 17 (`KLayout.WriteLayout`) because deferred checker errors allow all 17 stages to complete.

| Public flow stage | Composed die (`charge_pump_hv_quarter.oas`) | Frame-only control (`frame_only.oas`) |
| --- | --- | --- |
| `KLayout.ReadLayout` | Passed, read OASIS and remapped dummy layers | Same |
| `KLayout.CheckTopLevel` | Passed, single top `charge_pump_hv_quarter` | Same |
| `KLayout.CheckSize` | Passed origin, 0.001 µm DBU, 5LM layers, `GUARD_RING_MK`, `0p5x0p5` extent | Passed |
| `KLayout.CheckPadMask` | Passed CoB pad mask (all 56 openings) | Passed |
| `KLayout.GenerateID` | Inserted test ID `DEADBEEF` | Same |
| `KLayout.Render` | Produced full-die render | Produced frame render |
| `KLayout.Density` / `Checker.KLayoutDensity` | 122 markers (deferred error, unfilled die) | 62 markers (deferred error, unfilled frame) |
| `KLayout.ZeroAreaPolygons` / `Checker.KLayoutZeroAreaPolygons` | 0, passed | 0, passed |
| `KLayout.Antenna` / `Checker.KLayoutAntenna` | 0, passed | 0, passed |
| `Magic.DRC` / `Checker.MagicDRC` | 1,008 markers (non-gating warning, `ERROR_ON_MAGIC_DRC=False`) | 0, passed |
| `KLayout.DRC` / `Checker.KLayoutDRC` | 6 markers (deferred error, `all,-antenna,-density,-cup`) | 0, passed |
| `KLayout.WriteLayout` | Wrote final OASIS | Wrote final OASIS |

Full metrics, rule counts, warnings, and errors are recorded in [`results.json`](results.json); the joined marker-by-marker table across both runs is in [`markers.tsv`](markers.tsv).

## Marker attribution

### KLayout DRC (gating: 6 vs 0)

All six markers appear inside `PFET_10V0_ASYM_PAIR_W40_L0P6` and match the standalone block run (`layout/hv/verification.json`):

- **`DF.13_MV` (3 markers)** and **`MDN.17` (3 markers)** in `PFET_10V0_ASYM_PAIR_W40_L0P6`.
- **0 markers** from any other KLayout DRC rule (`CO.4`, spacing, enclosure, seal ring, or macro-to-frame interaction).
- Applying only the two rule-file changes from [foundry PR #55](https://github.com/fossi-foundation/globalfoundries-pdk-libs-gf180mcu_fd_pv/pull/55) (`65f63b4`) cleared all six in the paired block run on this same container image ([`../deck-comparison.json`](../deck-comparison.json)). As of 2026-12-04, foundry PR #55 remains open; if it has not merged and been adopted into the published wafer.space precheck by December 10, these full-die counts and pins feed the operator waiver-or-fallback decision (waiver scoped strictly to `DF.13_MV` and `MDN.17`, without fake `MVSD` geometry).

### KLayout Density (gating on unfilled frame: 122 vs 62)

- `M1.4` (1), `M2.4` (1), and `PL.8` (1) occur identically in both the composed die and the empty frame-only control.
- `DCF.1a` has 58 identical active-gap polygons in both streams. Placing `CHARGE_PUMP_HV` replaces the single empty-core gap in `frame_only.oas` with 61 active-gap polygons around and within the unfilled core (`58 + 61 = 119` vs `58 + 1 = 59`).
- Final submission requires whole-chip dummy fill in the integrated die flow.

### Magic DRC (non-gating warning: 1,008 vs 0)

The public precheck configures `ERROR_ON_MAGIC_DRC=False`, so Magic DRC logs warnings without failing the flow. Every Magic marker overlays `CHARGE_PUMP_HV` (zero on `frame_only.oas`):

- **948 markers under `PL.4` (364), `PL.5a` (296) and `PL.6` (288)**, the rule mix the record before the reference bypass traced to the 10 V asymmetric LDMOS subcells, `XP3_XM`–`XP10_XM` (32 `PFET_10V0_ASYM_PAIR_W40_L0P6` pairs) and `XSH2_XCLAMP_HI` / `XSH2_XCLAMP_LO` (4 `NFET_10V0_ASYM_PAIR_W40_L0P6` pairs); the bypass added MIM units to the bandgap and did not touch those cells. Magic 8.3.706's `gf180mcuD.tech` does not model asymmetric 10 V LDMOS geometry properly (the same tool limitation noted in [`../README.md`](../README.md)). KLayout DRC reports zero `PL.4`, `PL.5a`, or `PL.6` markers on the same die.
- **60 markers under `HRES.7` (58) and `HRES.3` (2)** on high-resistance poly geometry, four more `HRES.7` than before the reference bypass moved the cells. The earlier record traced them to the 27 `ppolyf_u_1k` / `ppolyf_u_1k_6p0` resistor cells and to `XSH1_XERR` and `XSH2_XERR`; that per-cell attribution was not repeated on the regenerated macro. KLayout DRC reports zero `HRES.3` or `HRES.7` markers on the same die.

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

The composer's JSON is the record the report runner reads for the `placement` block: it carries the checked placement fields next to the `output_sha256` of the OASIS the composer wrote. Keep [`charge_pump_hv_quarter.compose.json`](charge_pump_hv_quarter.compose.json) next to the die whenever the die is recomposed.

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
