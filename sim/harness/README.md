# sim-harness-core

The generic ~40% of an analog canary's `sim/` harness — PDK resolution, the
classic five-corner MOS sweep, fragment-based ngspice deck composition, and
spec-check evaluation. Scaffolded by `everyblock/scaffold.sh` into
`sim/harness/` for the `analog` and `mixed-signal` variants (block and chip
kind alike), so a new canary starts from working generic mechanics instead
of re-deriving the split between generic and block-specific by hand-reading
an existing canary's `sim/harness/` package end to end.

**Do not fork or vendor a sibling canary's harness wholesale.** Read one for
reference — `2AMLogic/gf180-sar-adc`'s `sim/harness/` is the implementation
this package was distilled from — but this package *is* the generic core
already extracted from that reading. Extend it in place per block; don't
re-derive it.

This block has removed the core's run CLI and append-only record writer
(#371): each experiment on a pump writes its records with its own code.

## What's here

| Module | Generic core covers |
|---|---|
| `pdk.py` | PDK discovery: env var / `PDK_ROOT` / `sim/pdk.local.json` / `sim/pdk.json` / built-in search-root resolution order. PDK name, variant scheme, and model-file paths come from `sim/pdk.json` (block-authored config, not part of this package) rather than being hardcoded. |
| `corners.py` | The classic five MOS process corners (`tt`/`ff`/`ss`/`fs`/`sf`) as the default corner set, plus the PVT-grid arithmetic (`Corner`, `PvtPoint`, `build_grid`, `supply_points`, `resolve_corners`) and the `sabotage()` negative control. |
| `toolchain.py` | Toolchain pin/drift checking against `sim/toolchain.json` (PDK version, ngspice floor, Python floor). Fully generic already — no block-specific content. |
| `testbench.py` | The `tb.json` manifest schema: netlist-fragment discipline (forbidden directives and reserved PVT parameter names the harness owns), `checks` validation, `netlist_provenance` semantics. Fully generic already. |
| `runner.py` | `compose_deck()` — assembles one complete ngspice deck from a testbench fragment, the resolved PDK's models, and one PVT point's corner sections. `run_point()` / `run_grid()` execute it and parse measurements. |
| `evidence.py` | `BaseExtensions` — an open, unstructured evidence-record extension slot (`extra` dict + `notes`), for fields a block has not yet ratified into its own schema. |
| `report.py` | Grid summaries, per-axis sensitivity, spec-check evaluation, result reconciliation and PVT-matrix conformance (`analyze_results`, `matrix_conformance`). Writes nothing. |
| `strict_json.py` | The `object_pairs_hook` both file loaders (`tb.json`, `toolchain.json`) decode through, refusing an object that declares the same key twice — the stdlib decoder would otherwise silently keep only the last value. Fully generic already — no block-specific content. |

Every module's docstring opens with a `GENERIC CORE` paragraph (what it is
safe to use unmodified) and, where one exists, an `EXTENSION POINT`
paragraph (what a block is expected to add, and how). Read those before
editing — they say which changes belong in *this* package versus which
belong in a block-specific replacement or subclass.

## Extension points — what a block layers on top

This core deliberately does not know:

- **This PDK's device model section names**, beyond the assumption that a
  `tt`/`ff`/`ss`/`fs`/`sf` sweep is the useful default (`corners.py`). Most
  open PDKs' ngspice model libraries use exactly these section names for the
  MOS family; if this PDK's do not, edit the `sections` tuples on
  `corners.CORNERS`' built-in entries — that is the one PDK-specific edit
  most blocks need before their first run.
- **Block-specific corners.** A capacitor-dominated block (e.g. a SAR ADC's
  CDAC) or a resistor/BJT-dominated one (e.g. a bandgap) needs corners this
  core does not define. Call `corners.register_corner()` /
  `register_corner_set()` to add them without editing the built-in set.
- **Block-specific evidence-schema fields.** Once a block has ratified its
  own evidence convention (which fields every record must carry — FFT
  metadata, linearity methodology, Monte Carlo convention, whatever this
  block's spec doc names), replace `evidence.BaseExtensions` with a subclass
  or a fresh dataclass carrying named, *validated* fields instead of routing
  everything through the generic `extra` bag. See
  `2AMLogic/gf180-sar-adc`'s `sim/harness/evidence.py` for a worked example:
  five named extension groups, each with its own required-field and
  allowed-value validation.
- **Block-specific netlist injection ahead of the testbench.** A block
  needing PDK-variant-bound subckt aliases (the SAR-ADC reference's MIM
  capacitor wrapper is the worked example) passes an `extra_subckts`
  callable to `runner.compose_deck()` / `run_point()` / `run_grid()` rather
  than editing `compose_deck()` itself.

## Result reconciliation

`report.analyze_results()` expects a nonempty requested grid and exactly one
result per requested PVT point, matched on actual (process, temperature,
supply) identity rather than rounded artifact names. Missing, duplicate and
unexpected results, or an empty grid, set `reconciliation["complete"]` to
false, with counts and samples. Limit checks skip absent and unsuccessful
points, so a caller must check reconciliation and `n_ok` as well as
`failures` before claiming a pass. Result order does not matter.

## Configuration this core reads (block-authored, not shipped here)

- `sim/pdk.json` — required. `{"name": ..., "default_variant": ...,
  "model_lib": "path/relative/to/variant/dir", "design_include": "...",
  "search_roots": [...]}`. See `pdk.py`'s module docstring for the full
  shape. Discovered install dirs (env var, `PDK_ROOT`, `search_roots`) are
  anchored to an absolute, lexically normalized path (`os.path.abspath`; no
  symlink resolution) against the cwd at discovery time, so a relative root
  such as `PDK_ROOT=../pdks` keeps working when ngspice runs in its own
  workdir. The `.include`/`.lib` lines in the deck are always absolute.
- `sim/pdk.local.json` — optional, git-ignored, same shape, overrides
  `pdk.json` per-machine.
- `sim/toolchain.json` — optional. `{"pdk_version": "...",
  "ngspice_min_major": N, "python_min": "3.11"}`. Absent means "nothing
  pinned" (reported, not a failure), as does a file holding only
  `_`-prefixed commentary keys. Present keys are validated before any drift
  comparison: unknown non-`_` keys, a blank or non-string `pdk_version`, an
  `ngspice_min_major` that is not a positive integer (null, boolean,
  fractional all rejected) and a `python_min` that is not a dotted numeric
  version are a `PinsError` naming the file and field. Mappings passed
  to `toolchain.check()`/`summary()` are validated the same way. A file that
  declares the same key twice — `_` commentary keys included — is likewise
  rejected at parse time, naming the file and the duplicate key
  (see `strict_json.py`). `toolchain.check()` compares a resolved toolchain
  against these pins; since the run CLI was removed, no runner here calls it
  before simulating.
- `sim/<experiment-slug>/testbench/tb.json` — one per experiment. See
  `testbench.py`'s module docstring for the manifest schema.

  Numeric fields are validated when the manifest loads, with errors naming
  the field: `nominal_supply_v` must be a finite number > 0;
  `supply_tolerance` a finite fraction with 0 <= tol < 1; `temperatures_c` a
  non-empty array of finite numbers; every `checks` limit (`min`, `max`,
  `*_spread_pct`, `*_spread_pct_by_axis` values) a finite number. Booleans,
  strings, `NaN` and `Infinity` are rejected. A measurement that parses to a
  nonfinite value (e.g. `1e999`) fails its simulation point; the log is kept.
  A `tb.json` that declares the same key twice — at the top level, in a
  `checks` entry or inside a `*_by_axis` map, even when both values are
  identical — is rejected when the manifest is parsed, naming the file and
  the duplicate key (see `strict_json.py`); the decoder would otherwise
  silently keep only the last value.

  `analyses` (default `["op"]` when omitted) must be a non-empty array and
  `options` (default none) an array, each of non-blank strings; a bare
  string, object, `null`, non-string or blank entry is rejected at load,
  naming the manifest, field and entry index, before any simulator launch.
  Entries are full ngspice command / option text (e.g. `"tran 1n 100n"`);
  there is no command allowlist.

  Top-level keys are a closed set (`testbench.MANIFEST_KEYS`): an unknown
  key (`temperaturs_c`, `chekcs`, `corner`, ...) is rejected at load, naming
  the manifest, the unknown fields and the supported keys, so a typo cannot
  silently fall back to a default. Block-specific data goes in the `evidence`
  block (`evidence.from_manifest`); a block that deliberately reads extra
  top-level keys passes `testbench.load(dir, extra_keys=("my_key",))`.

  The netlist fragment keeps its own `.param` support under a **scope
  rule** (product#287): a *top-level* assignment to one of the three
  harness-owned names (`vdd_val` / `vdd_nom` / `temp_c` — any letter case,
  several assignments per directive, split across `+` continuation lines)
  is rejected when the manifest loads, before anything is frozen,
  reserved or launched — and again at deck composition, so a hand-built
  Testbench cannot bypass it — naming the fragment path and line, because
  it competes with the definition the harness emits ahead of the fragment
  include and would make the recorded PVT tuple ambiguous. Everything else
  stays supported: ordinary custom parameters, expression or comment
  *uses* of the reserved names (`.param ratio='vdd_val/2'` reads the
  harness's value), and subcircuit-local parameters — a `.param` inside a
  `.subckt` ... `.ends` body, or on the `.subckt` line itself. Move an
  intended supply/temperature choice to `nominal_supply_v` /
  `supply_tolerance` / `temperatures_c`, whose manifest `params` collision
  check this extends.

  A corner-matrix manifest must also carry at least one executable limit in
  `checks`; omitted, empty and description-only checks are rejected at load
  time (before any simulator launch or evidence reservation). A
  measurement-only experiment declares `"evidence": {"record_kind":
  "characterization", "data_provenance": "..."}`; its successful report reads
  `CHARACTERIZED` (status `characterized`), never "all spec checks satisfied".

## Running it

The harness is a library with no command line. From `sim/`,
`python3 benches/single_point.py <slug>` runs one point of a bench as a local
debug probe; the full PVT grid is a `klt sim` batch request.

`harness/` needs no third-party dependencies — everything above is Python
standard library, so it runs the same way in a fresh agent container as on a
developer box, once `sim/pdk.json` points it at an installed PDK and
`ngspice` is on `PATH`.

## Why extend in place rather than fork this package per block

The five/eight-corner sweep, the deck-composition mechanics and the
toolchain-drift check are identical work across every open-PDK analog canary
this scaffold produces. A block that forks this package and diverges
immediately loses the ability to pull a future core fix (a corrected
`sabotage()`, a `toolchain.py` bug fix) without a manual merge. Extending
through the documented extension points — subclassing, registration
functions, injected callables — keeps that path open.

## Migration: per-point artifact filenames (product#218)

Per-point deck/log names are `<process>_<temp>c_<supply>v.{spice,log}`. The
supply used to be fixed at two decimals, so 1.801 V and 1.804 V both wrote
`tt_27c_1.80v.*` and overwrote each other. The supply now keeps at least two
decimals and as many more (up to six) as the value needs: `1.80`, `1.62`,
`1.98` are unchanged (the default grid's names and order are identical),
while `1.801` becomes `tt_27c_1.801v.*`. Only grids with sub-0.01 V supply
resolution see new filenames. Consumers that rebuild names by hand should
read `corner_id` (or the result's `deck`/`log` paths) instead. Already
recorded artifacts are not renamed or rewritten. A grid in which two points
still share an id is rejected up front (`run_grid` raises
`corners.DuplicateArtifactError`) before any worker starts.
