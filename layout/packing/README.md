# Fixed-orientation MaxRects search

Randomized MaxRects packed the 564 devices from the routed charge pump at `6948bce`. The closest project-DRC-clean placement has **4.93% open area**. Allowing device boxes to touch reaches **1.37%**, with 7,885 project DRC violations. Preserving the original MOS guard rings, array geometry and matched pairs gives **8.00%** before inter-block routing. The verified charge pump measures **17.68%** with the same device boundary. All percentages count GDS polygons, with zero density fill.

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

The saved placements have local device geometry and the connections described below. The five interface pads and the inter-block signal and supply routes belong to the routed source. Every candidate still requires that routing. The 8.00% candidate provides the most compact checked starting point here that retains the existing MOS guard rings and the reference centroid.

## Measurement and search

The source GDS supplies each native PCell, its full world transform and the dimensions of its transformed box. Every trial uses integer translations on the 5 nm manufacturing grid. The search samples bin widths, heights, insertion orders and four MaxRects placement heuristics. Each selected floorplan is streamed out and independently read back. The verifier compares all 564 cell identities, orientations, sizes and expected coordinates, and checks disjoint clearance rectangles.

The denominator is the tightest axis-aligned rectangle around the 564 placed native device boxes. The numerator is the area of that rectangle with no GDS polygon on any layer. The JSON also reports the gap between native boxes and a separate mask projection using only Nwell, diffusion, poly, contacts, vias and metal. For the 1.37% candidate those two measurements are **0.42%** and **2.22%**, respectively. For the 4.93% candidate the conductor-based measurement is **5.76%**.

The external capacitor packets join up to six existing 40 × 40 µm plates from the same electrical bank on one bottom electrode. Each shared electrode thus carries at most 9,600 µm² of active capacitor. Its top-plate connections use the original pickup openings. Distinct packets reserve 0.60 µm at each edge. The matched case retains the relative placements in the reference bipolar centroid, mirrors and differential pairs, and retains the metal and well contacts within each MOS array. It frees the wrapper access paths for rerouting.

The five placement modes with standard search budgets use 12 seeds × 1,024 trials per selected configuration. The 3.69% shared-electrode trial uses 12 × 8,192 and searches widths up to 4,500 µm. Additional runs compared packet aspect ratios and spacing. For the 4.93% configuration, the disjoint reserved rectangles imply a **3.79% lower bound on placement-only polygon open area at any aspect ratio**. The calculation accounts for clearance extending outside the device rectangle. Adding real interconnect changes the polygon area and requires a fresh measurement. [Search and bound calculation](search.py)

## Replay

The comparison inputs, GDS hashes, seeds, exact metrics and verification summaries are in [measurements.json](results/measurements.json). The [matched placement](results/matched-placement.gds) can be opened directly in KLayout. Each witness stores the per-piece translations in nanometres, including the source hierarchy path or the packet identity. Replaying a witness requires the corresponding source GDS and its layout record on this branch.

```sh
uv run --no-project --with klayout==0.30.14 python layout/packing/search.py \
  --mode matched --columns 2 --core-halo-nm 300 \
  --replay layout/packing/results/matched.json --output /tmp/pump-matched
```

Omit `--replay` to run the search with a C++17 compiler. Each run writes the trial GDS, measurements and translations under the requested output directory. The GDS hashes in the measurement record refer to geometry trials. The original signoff reports refer to the routed source.

The upstream benchmark and analog floorplanning issues already cover fixed-orientation search, route-aware scoring and replay. [klayout-tools benchmark #8889](https://github.com/2AMLogic/klayout-tools/issues/8889) · [Hierarchical floorplanner #8890](https://github.com/2AMLogic/klayout-tools/issues/8890)
