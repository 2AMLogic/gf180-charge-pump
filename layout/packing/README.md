# Fixed-orientation MaxRects search

The routed MaxRects variant has **7.35% open area** inside the rectangle bounding all 564 native devices. The original routed layout measures **17.68%**. Both use functional geometry alone. Every device retains its original master geometry, dimensions, world orientation and schematic owner. The compact stream passes the pinned project DRC, whole-block LVS, all 66 subcircuit LVS comparisons, supply ERC and MOS guard-ring and tap-distance checks. [Routed GDS](routed/charge_pump.gds) · [Verification record](routed/record.json)

![Original and routed MaxRects floorplans at the same physical scale](routed/comparison.png)

| Routed layout | Device rectangle | Open area | Open fraction | Conducting-layer open fraction |
| --- | ---: | ---: | ---: | ---: |
| Original | 848.50 × 673.63 µm | 101,042 µm² | 17.68% | 18.08% |
| MaxRects | 978.12 × 531.40 µm | 38,181 µm² | **7.35%** | **8.06%** |

The five interface pads sit outside the device rectangle. Measuring the full stream boundary gives 11.00% open on the compact variant. The under-3% trial below leaves thousands of design-rule violations and fails LVS. The routed search establishes a measured result for its search budget. A 3% routed solution remains open.

> The routed variant is replayed from the current source stream `4dfbb2dd…`,
> which has the [minimum SAB area fix](../README.md#minimum-salicide-block-area-384).
> Its placement and detailed routes were searched on the earlier stream
> `abae326f…` and were not searched or routed again.
> [`replay-binding.json`](replay-binding.json) names both streams. The placement
> trials under `results/` remain records of `abae326f…`; replay those from
> commit `b595fa7`. The routed GDS also passes [a DRC run with `sab.area.1`](routed/drc-sab.json)
> (klt 0.10.10, deck `sha256:7c0dac60…`), which the pinned deck does not check.

## Routed search and replay

The randomized search varies bin dimensions, insertion order and placement heuristic while preserving each native device orientation. It keeps the guarded MOS arrays, matched pairs and bipolar centroid intact. Same-bank capacitors share electrodes in packets of at most six. For route-aware selection it assigns identical packets to sites near their drivers and ranks candidates by enclosure area and weighted net lengths. The search tried six configurations at 192 seeds × 512 trials apiece, or 589,824 placement attempts. We detailed-routed the candidate with the best combined score from each configuration. The selected floorplan came from seed 41, trial 74. [Search](route_search.py) · [Placement witness](routed/route-plan.json)

| Capacitor packet columns | Additional groups kept together | Seed | Routed open fraction | Project DRC violations |
| ---: | --- | ---: | ---: | ---: |
| 1 | Switches and clock drivers | 73 | 7.60% | 2 |
| 2 | Switches and clock drivers | 41 | **7.35%** | **0** |
| 3 | Switches and clock drivers | 84 | 7.98% | 1 |
| 6 | Switches and clock drivers | 102 | 11.71% | 2 |
| 2 | Clock drivers | 71 | 7.84% | 2 |
| 2 | None beyond analog matching groups | 144 | 7.66% | 0 |

OpenROAD detailed-routed 119 fixed macros on Metal1 through Metal3. The selected DEF contains 31,104 µm of interconnect and 393 routed vias according to OpenROAD. The GDS import retains the original native pin and ring geometry, uses redundant pad and capacitor contacts, and widens available stretches of the pump and supply nets to 4 µm on Metal2 and Metal3. Each subcircuit owns the metal it needs to pass standalone LVS. Extracted regulation, ripple and electromigration have yet to be evaluated for these routes. The original routed layout remains the project signoff reference. [Detailed DEF](routed/routed.def) · [Upstream route-import issue](https://github.com/2AMLogic/klayout-tools/issues/8892)

To regenerate the compact stream and rerun geometry checks, both DRC checks, whole-block and isolated LVS, ring/tap checks and supply ERC with a physical VDD-open control, run the command below from the repository root. Set `PDK_ROOT` to the installed pinned PDK root. The native `klayout` binary must be on PATH or supplied via `KLAYOUT_BIN`. The replay uses the saved DEF. After a source-stream change it refuses to run until `replay-binding.json` names the new stream. The DRC report with `sab.area.1` is regenerated separately:

```sh
uvx --from klayout-tools==0.10.10 klt drc layout/packing/routed/charge_pump.gds --deck gf180mcu \
  --expect-deck-hash sha256:7c0dac6079468624089ff27ed55de0b45b9718653d7798c26fff1833df1f848c \
  --negative-control layout/reports/negative_control.gds \
  --negative-control-categories comp.width.1,metal1.width.1 \
  --format json -o layout/packing/routed/drc-sab.json
```

```sh
uv run --no-project --python 3.12 --with klayout==0.30.14 --with klayout-tools==0.9.2 \
  python layout/packing/routed_layout.py --check
```

To repeat the randomized search and detailed route, run these commands from the repository root. The search requires a C++17 compiler.

```sh
work=$(mktemp -d)
uv run --no-project --python 3.12 --with klayout==0.30.14 --with klayout-tools==0.9.2 --with numpy==2.5.5 --with scipy==1.18.1 \
  python layout/packing/route_search.py "$work" compact --columns 2
uv run --no-project --python 3.12 --with klayout==0.30.14 --with klayout-tools==0.9.2 \
  python layout/packing/route_placement.py "$work"
cp layout/packing/route.tcl "$work"
docker run --rm --platform linux/amd64 -e PDK_ROOT=/pdk -v "$PDK_ROOT:/pdk:ro" -v "$work:/work" -w /work \
  openroad/orfs@sha256:80baaa1948a240f8d394f03d80ff1762e86dd3810205dac2b9ce41896df94774 \
  /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -no_init -exit route.tcl
uv run --no-project --python 3.12 --with klayout==0.30.14 --with klayout-tools==0.9.2 \
  python layout/packing/attach_routes.py "$work" "$work/routed.def" "$work/charge_pump.gds"
```

## Placement-only trials

The closest project-DRC-clean placement before inter-block routing has **4.93% open area**. Allowing device boxes to touch reaches **1.37%**, with 7,885 project DRC violations.

![Device geometry in the routed source and three fixed-orientation placement trials, shown at the same scale](results/comparison.png)

| Placement | Open inside device rectangle | Project DRC markers | Native MIM and top-metal markers | Whole-circuit LVS |
| --- | ---: | ---: | ---: | --- |
| Routed source | 17.68% | 0 | 0 | Match, 564 devices, 39 nets, 5 pins |
| Individual device boxes may touch | 1.37% | 7,885 | 5,168 | Mismatch |
| Individual devices, 1.20 µm between separate capacitor footprints | 6.40% | 358 | 0 | Mismatch |
| Shared capacitor electrodes, core boxes may touch | 3.69% | 465 | 0 | Mismatch |
| Shared electrodes, 0.60 µm between core boxes | **4.93%** | 0 | 0 | Mismatch |
| Shared electrodes, routed MOS arrays and matched pairs kept together | **8.00%** | 0 | 0 | Mismatch |
| Entire amplifier blocks and original local routing kept together | 11.60% | 0 | 0 | Mismatch |

The placement-only streams have local device geometry and the connections described below. The table records these trials before adding interface pads and inter-block routes. The 8.00% candidate provides the most compact checked starting point here that retains the existing MOS guard rings and the reference centroid.

## Measurement and search

The source GDS supplies each native PCell, its full world transform and the dimensions of its transformed box. Every trial uses integer translations on the 5 nm manufacturing grid. The search samples bin widths, heights, insertion orders and four MaxRects placement heuristics. Each selected floorplan is streamed out and independently read back. The verifier compares all 564 cell identities, orientations, sizes and expected coordinates, and checks disjoint clearance rectangles.

The denominator is the tightest axis-aligned rectangle around the 564 placed native device boxes. The numerator is the area of that rectangle with no GDS polygon on any layer. The JSON also reports the gap between native boxes and a separate mask projection using only Nwell, diffusion, poly, contacts, vias and metal. For the 1.37% candidate those two measurements are **0.42%** and **2.22%**, respectively. For the 4.93% candidate the conductor-based measurement is **5.76%**.

The external capacitor packets join up to six existing 40 × 40 µm plates from the same electrical bank on one bottom electrode. Each shared electrode thus carries at most 9,600 µm² of active capacitor. Its top-plate connections use the original pickup openings. Distinct packets reserve 0.60 µm at each edge. The matched case retains the relative placements in the reference bipolar centroid, mirrors and differential pairs, and retains the metal and well contacts within each MOS array. It frees the wrapper access paths for rerouting.

The five placement modes with standard search budgets use 12 seeds × 1,024 trials per selected configuration. The 3.69% shared-electrode trial uses 12 × 8,192 and searches widths up to 4,500 µm. Additional runs compared packet aspect ratios and spacing. For the 4.93% configuration, the disjoint reserved rectangles imply a **3.79% lower bound on placement-only polygon open area at any aspect ratio**. The calculation accounts for clearance extending outside the device rectangle. Adding real interconnect changes the polygon area and requires a fresh measurement. [Search and bound calculation](search.py)

## Replay

The comparison inputs, GDS hashes, seeds, exact metrics and verification summaries are in [measurements.json](results/measurements.json). The [matched placement](results/matched-placement.gds) can be opened directly in KLayout. Each witness stores the per-piece translations in nanometres, including the source hierarchy path or the packet identity. Replaying a witness requires the corresponding source GDS and its layout record; for these records, check out commit `b595fa7` before running the command below.

```sh
uv run --no-project --with klayout==0.30.14 python layout/packing/search.py \
  --mode matched --columns 2 --core-halo-nm 300 \
  --replay layout/packing/results/matched.json --output /tmp/pump-matched
```

Omit `--replay` to run the search with a C++17 compiler. Each run writes the trial GDS, measurements and translations under the requested output directory. The GDS hashes in the measurement record refer to geometry trials. The original signoff reports refer to the routed source. The compact routed variant has separate verification evidence above.

The upstream benchmark and analog floorplanning issues already cover fixed-orientation search, route-aware scoring and replay. [klayout-tools benchmark #8889](https://github.com/2AMLogic/klayout-tools/issues/8889) · [Hierarchical floorplanner #8890](https://github.com/2AMLogic/klayout-tools/issues/8890)
