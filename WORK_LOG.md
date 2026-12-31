# Work Log

Chronological record of merged PRs and closed issues, maintained by the Guide role.

## Archives

_None yet._

## Entries

### 2026-12-31

- **PR #432**: Characterize EN-low clock gating on the 64-unit HV pump (#422)
- **PR #431**: HV: install the 64-unit reference bypass and re-verify the macro (D2)
- **PR #430**: Document the remaining HV5 load points under ratified D3
- **PR #427**: Verify the 250 µA west-port HV2 hold at low line
- **PR #262**: docs(spec): record Run 3 HV demonstrator rows and disclosed FAILs
- **PR #421**: Remove the unused _box_dbu helper from HV die assembly
- **Issue #422** (closed): HV8: hold VOUT at or below 0.1 V on cold start with EN low
- **Issue #425** (closed): D2: install the 64-unit reference bypass (8 units leave 50.4 mV at fs, -40 C)
- **Issue #364** (closed): docs(hv): remove stale D3 ratification gate from HV5 load guidance
- **Issue #423** (closed): HV2: verify the 250 µA low_line hold on the west-port macro
- **Issue #147** (closed): Add a high-voltage variant that supplies the gf180-antifuse program voltage
- **Issue #419** (closed): Remove the unused _box_dbu helper from HV die assembly

### 2026-12-30

- **PR #418**: Require staged replay for every shared HV archive write
- **Issue #410** (closed): Require staged replay for every shared HV archive write
- **PR #417**: refactor(sim): remove the helpers left uncalled by the run CLI removal
- **Issue #397** (closed): Simplify sim harness: remove the helpers left uncalled after the run CLI removal

### 2026-12-29

- **Issue #152** (closed): Fold the EN-low bias cut into design/generate_netlist.py and regenerate the layout

### 2026-12-28

- **PR #415**: study(367): record the nine-corner light load at 10 µA and no external load
- **Issue #366** (closed): OTP load case for gf180-tiny10-mcu: hold the output at 10 µA and below for seconds to hours, within device limits
- **Issue #367** (closed): HV pump light load: nine corners at 10 µA and zero load, and a long-hold statement

### 2026-12-27

- **PR #413**: study(369): nine-corner fleet screen for the 9.5 V set point — verdict: no
- **Issue #369** (closed): Study: can the HV pump hold 9.5 V at 10 µA and below within device limits, and at what area?

### 2026-12-26

- **PR #411**: refactor(hv): flatten the HV schematic once per capacitance deck
- **PR #407**: refactor(hv): verify the staged record in three HV collectors
- **PR #406**: fix(hv): compose the quarter-slot precheck die from the archived macro
- **PR #403**: sim(active-regulation): record the EN-low cut's sentinel entry and hold on the fleet (Part of #152)
- **PR #402**: refactor(hv): share the shunt benches' local ngspice runner
- **PR #399**: Measure where the EN-low cut's start-up delay goes (Part of #152)
- **PR #400**: feat(hv): measure forward junction charge at the last four 10 µA corners (18 of 18 cases)
- **PR #398**: feat(hv): measure forward junction charge at 10 µA in the release corner
- **PR #396**: fix(hv): screen the metered circuit's own pairs in the shunt sweep and record the sweep (Part of #367)
- **Issue #409** (closed): Flatten the HV schematic once per capacitance deck
- **Issue #405** (closed): Use staged measurements for shunt-repair, junction-charge, and output-diode replay
- **Issue #404** (closed): Use the archived macro directly for quarter-slot precheck replay
- **Issue #401** (closed): Share the local ngspice runner for the shunt drive and repair probes
- **Issue #368** (closed): HV pump forward body junction: measure the current and the charge injected over a programming session

### 2026-12-25

- **PR #395**: sim(hv): junction-current record covers low_line at 10 µA (13 of 18 cases)
- **PR #394**: sim(hv): junction-current record covers all nine corners at 250 µA (12 of 18 cases)
- **PR #393**: docs(hv): record the bay the repaired HV macro needs on the next die
- **PR #329**: feat(design): port the EN-low bias cut into the netlist generator (Part of #152)
- **PR #390**: Remove the unused sim run CLI and Markdown record writer
- **PR #391**: feat(hv): record junction charge at 250 µA and fs −40 °C
- **Issue #371** (closed): Simplify sim harness: remove the unused run CLI and Markdown record writer
- **PR #389**: fix(layout): replay routed MaxRects variant from the current source stream (#386)
- **Issue #386** (closed): Routed MaxRects pump variant still has the 1.56 um² SAB shape and no longer replays against the current source stream
- **PR #387**: fix(layout): widen short-resistor SAB to the 2 um² minimum
- **Issue #384** (closed): 5 V pump layout has a 1.56 um² SAB shape below the 2 um² minimum that the pinned deck does not check

### 2026-12-24

- **PR #383**: feat(hv): add a 10 uA case to the junction-charge record and let collect extend it (part of #368)
- **PR #382**: feat(hv): measure the forward body-junction current and charge (part of #368)
- **PR #381**: feat(hv): add the light-load, shunt-sweep and long-hold sets to the shunt-repair bench
- **PR #380**: docs(hv): record four full-deck 9.5 V probes and the second fleet refusal (issue #369)
- **PR #378**: feat(sim): add the 9.5 V set-point study bench, area and probes
- **PR #376**: feat(hv): move the vout port alone to the west edge of the macro
- **Issue #374** (closed): charge_pump_hv_macro: put vout on an edge of its own, away from the 3.3 V pins
- **PR #373**: docs(hv): record the placement floor of the 549-device macro
- **Issue #370** (closed): HV pump area floor: re-run the placement search on the current 549-device macro

### 2026-12-23

- **PR #362**: feat(hv): add the HV5 added-corner load set to the shunt-repair bench
- **PR #361**: docs(design): correct the driver-copy and switch-width comments
- **Issue #360** (closed): generate_netlist.py: the clock-driver comment still says 12 copies above driver_copies = 24
- **PR #359**: feat(hv): land the repaired stage-1 shunt in the netlist, macro and records
- **PR #358**: feat: qualify the operator's diode repair macro at nine corners

### 2026-12-22

- **PR #355**: refactor: share one batch-report filter across HV fleet collectors
- **Issue #354** (closed): Centralize batch report filtering in HV fleet collectors

### 2026-12-21

- **PR #352**: refactor: pass terminal pairs explicitly to HV routed deck screens
- **Issue #350** (closed): Pass validated terminal pairs directly to HV variant screens
- **PR #349**: fix(hv): validate wire-model metadata during routed archive replay
- **PR #346**: fix: prefer the pinned PDK install in the search-root fallback
- **PR #345**: fix(hv): verify staged shunt-knee records before publishing
- **PR #348**: docs: record the unratified 5 V target spec in README and spec index
- **PR #342**: feat(hv): record landed 24 µs baselines at the four added corners
- **PR #343**: fix(hv): verify shunt-repair fleet records from their staged files
- **PR #336**: docs: write the roadmap
- **PR #337**: docs(design): record the open knee-vs-diode EE call for the stage-1 shunt repair
- **Issue #347** (closed): Validate wire-model metadata during routed-corner archive replay
- **Issue #339** (closed): Resolve the pinned PDK install when a host holds more than one
- **Issue #344** (closed): Replay staged measurements before publishing the shunt-knee archives
- **Issue #340** (closed): State the closure of issue #1 in the README and the spec index
- **Issue #338** (closed): Use the staged measurements file for shunt-repair fleet replay

### 2026-12-17
- **PR #334**: Bump Repo Skills 0.27.8 -> 0.29.20

### 2026-12-08

- **PR #330**: refactor(hv): share the shunt benches' local probe renderer and log verifier
- **PR #326**: feat(hv): record the HV pump's charged-output disable and re-enable at the five sentinels with the bias cut
- **PR #325**: feat(hv): gate the HV pump's EN-low bias as a generator patch and measure standby at the sentinels
- **PR #322**: fix(sim): state the MIM capacitor voltages separately in the cap-model producer
- **PR #324**: feat(hv): stage the stage-1 shunt repair macro, generated, verified and extracted
- **Issue #327** (closed): Share the shunt benches’ local probe renderer and log verifier
- **Issue #144** (closed): Implement an EN-low off state and gate standby current before the Run 3 GDS
- **Issue #62** (closed): Correct the MIM voltage comparison in the capacitor-model producer

### 2026-12-07

- **PR #323**: feat(hv): export pad-free HV and 5V LibreLane macro bundles
- **PR #321**: feat(hv): derive quarter-slot pad routing from the placed macro and land whole-chip fill
- **PR #320**: feat(hv): record the stage-1 shunt repair with both margins on the 24 µs deck
- **PR #319**: refactor(hv): define the merged PDK model-hash map once as ALL_MODEL_SHA
- **PR #317**: feat(hv): record the start-up probes of the shunt repairs and the added clock drive
- **Issue #258** (closed): Run 3 HV die: add whole-chip fill and pad hookup to the quarter-slot die
- **Issue #315** (closed): Define the merged PDK model-hash map once instead of rebuilding it at 13 sites
- **PR #316**: refactor(hv): share the wafer.space pin between both HV runners
- **PR #305**: feat(hv): stage the knee shunt repair as a verified macro candidate and measure its stress
- **PR #313**: fix(sim): run the device-stress negative controls on one ngspice thread
- **PR #311**: refactor(precheck): take the quarter-slot placement from the composer record
- **PR #309**: refactor(hv): publish shunt-knee probes via the shared staged writer
- **Issue #314** (closed): Share the published wafer.space pin across the HV verification runners
- **Issue #312** (closed): CI flake: two StressNegativeControl runs time out in ngspice after 300 seconds
- **Issue #1** (closed): Ratify the target spec
- **Issue #310** (closed): Reuse the composer’s verified placement in the quarter-slot precheck report
- **Issue #308** (closed): Reuse the routed collector's staged writer for the shunt-knee probe archive and drop its _publish copy
- **Issue #300** (closed): Replay the staged measurements file before publishing the HV corner screen and bypass sweep
- **Issue #293** (closed): Check a dw2ps diode on PUMP_OUT does not affect the 10 V pump (before 12-16)

### 2026-12-06

- **PR #303**: feat(hv): trace the fast-hot hold miss to the stage-1 shunt and screen two repair circuits
- **PR #299**: feat(hv): verdict and record for a dw2ps diode on the pump output pad
- **PR #301**: fix(hv): verify staged HV screen and sweep records before publishing
- **PR #298**: refactor(signoff): run the LVS freshness check once per signoff
- **PR #296**: refactor: share klt ERC execution and provenance checks
- **PR #295**: refactor: share fleet unit verification between HV corner collectors
- **PR #291**: refactor: share start-up probe scoring across local and fleet runs
- **Issue #297** (closed): Run the whole-stream LVS freshness check once per signoff
- **Issue #294** (closed): Share the klt erc runner and provenance check between the core and HV ERC scripts
- **Issue #292** (closed): Share fleet result validation between the two HV corner collectors
- **Issue #290** (closed): Share start-up probe scoring between the local bypass bench and the fleet sweep

### 2026-12-05

- **PR #288**: feat(hv): add supply and well-tie ERC evidence for the routed HV macro
- **Issue #286** (closed): Run klt erc supply and well-tie checks on the routed CHARGE_PUMP_HV macro and commit the report
- **PR #285**: refactor(hv): share the extraction cross-check across two HV writers
- **PR #284**: refactor(tests): share script loader and sha256 helpers in sim/tests
- **PR #281**: refactor(hv): share terminal check across HV capacitance writers
- **PR #279**: refactor(hv): share read_caps across three HV capacitance writers
- **PR #277**: fix(hv): bind screen-corners to the frozen as-routed pump circuit
- **Issue #283** (closed): Share the extraction cross-check across the two HV capacitance-circuit writers
- **Issue #282** (closed): Consolidate duplicated module-loader and sha256 helpers in sim/tests
- **Issue #280** (closed): Share one verify_terminals across the three HV capacitance-circuit writers
- **Issue #278** (closed): Share one read_caps across the three HV capacitance-circuit writers
- **Issue #276** (closed): CI red on main: test_hv_screen_corners fails after PR #273 changed routed inventory and froze reference-decap as-routed netlist
- **PR #273**: feat(hv): land the eight-unit reference bypass and rerun the records that bind it
- **PR #272**: feat(hv): screen four 3.63 V corners and propose the HV6 corner set
- **PR #270**: refactor(sim): share per-unit helpers between compare drivers
- **PR #268**: fix(sim): keep fleet requests under one shared 3600 s job ceiling
- **PR #267**: refactor(sim): fold hv-variant stress() into harness score_stress
- **PR #263**: feat(hv): bench a reference bypass for the stage-1 reverse peak
- **PR #261**: fix: write the well-bias fleet request once with its batch settings
- **PR #246**: refactor(layout): reuse stripped padframe for overlap checks
- **PR #257**: fix(hv): publish the compact HV archive only after its replay passes
- **PR #242**: fix: write the routed fleet request once with its batch settings
- **Issue #260** (closed): HV pump: bring the 6 V input NFET reverse peak (6.12 V) back under 6.0 V before the Run 3 GDS
- **Issue #266** (closed): HV stress screen: four unscreened 3.63 V corners peak above the sentinels, and sf/-40 C exceeds the 6.0 V class on two nodes
- **Issue #269** (closed): Share the per-unit record, probe-run and max-metric helpers between the two compare drivers
- **Issue #265** (closed): Two fleet benches still render job_timeout_s above the fleet's 3600 s whole-job ceiling
- **Issue #264** (closed): Fold hv-variant/compare.py stress() into harness score_stress
- **Issue #259** (closed): Pass the well-bias fleet settings directly to the shared request writer
- **Issue #245** (closed): Reuse the stripped padframe for the quarter-slot overlap check
- **Issue #256** (closed): Reuse the routed collector’s staged write for compact HV results
- **Issue #239** (closed): Write the routed HV fleet request once with its final batch settings

### 2026-12-04

- **PR #255**: fix(sim): refuse bare @requires_* gates that never run the test body
- **PR #253**: refactor: hash the validated deck bytes when archiving compact HV runs
- **Issue #252** (closed): Bare @requires_pdk reports OK without running the test body
- **Issue #251** (closed): Hash the validated deck bytes when archiving compact HV runs
- **PR #250**: State when the compact low-line minimum occurs
- **PR #248**: Record the compact 10 V pump's five-corner load, stress and shutdown results
- **Issue #244** (closed): Read validated foundry device cards directly in the compact HV replay
- **PR #247**: refactor(hv): read validated foundry device cards in both HV deck writers
- **PR #249**: Point the well-bias link at the records now on main
- **PR #243**: Record the rejected well-bias pump experiment and its routed five-corner results
- **PR #241**: Record the compact 0.702 mm² routing of the 10 V-device pump as an experiment
- **PR #238**: Install Repo Skills v0.27.8
- **PR #234**: docs(hv): tabulate current 42-case stress and control bounds
- **Issue #236** (closed): Derive HV precheck marker summaries and TSV from one die/frame join
- **PR #237**: refactor(precheck): derive marker summaries and TSV from one join
- **PR #235**: feat(layout): verify HV pump quarter-slot die on precheck 1.8.2
- **PR #221**: feat(layout): route the 10 V charge pump and verify extracted devices
- **Issue #231** (closed): Simplify the HV figures formatter by skipping dictionary values
- **PR #232**: fix: skip dictionary values in HV figures
- **PR #173**: feat(design): add the high-voltage charge-pump variant with its sentinel screen and proposed spec rows
- **Issue #229** (closed): Collect the edge-inclusive HV2 and charged-disable HV8 fleet measurements for PR #173
- **PR #230**: Publish the five-corner routed HV output and updated shuttle results
- **PR #227**: Report measured HV output across corners and routed capacitance
- **PR #226**: Show the redistributed 10 V layout and its device-extracted output
- **Issue #223** (closed): Collect the five-corner HV fleet evidence for the 22-unit reservoir on PR #173
- **PR #224**: docs: correct the extracted voltage and refresh the HV layout render
- **PR #222**: docs: show the two routed pumps and their measured voltages
- **Issue #212** (closed): Collect the 60:10 HV shunt matrix for PR #173 on a batch submit worker
- **PR #220**: feat(layout): compact the charge pump and verify 7.35% open area
- **Issue #215** (closed): Choose the host PGOOD trip ranges and behavior during a program pulse
- **PR #218**: docs(spec): define PGOOD trips and program pulse timing
- **Issue #211** (closed): Decide whether selected-pump qualification must precede target-spec release

### 2026-12-03

- **Issue #214** (closed): Run the existing strict simulation check from GitHub Actions
- **PR #216**: refactor(ci): run the sim-tests job through npm run check:ci
- **Issue #203** (closed): Consolidate duplicated screen-script loading and stand-in ngspice helpers across sim/tests/
- **PR #206**: refactor: share one isolated script loader across screen tests
- **Issue #61** (closed): Check supply continuity and all well ties on the delivered pump geometry
- **PR #200**: feat(layout): verify routed supply islands and well ties for signoff
- **Issue #56** (closed): Compare the extracted pump connectivity against its design netlist
- **Issue #202** (closed): Make the DRC runner test pass with TMPDIR inside the checkout
- **PR #204**: test(drc): record fixture paths via run_drc.rel for any TMPDIR
- **Issue #113** (closed): Route the charge-pump placement so the stream carries the design's connectivity
- **Issue #115** (closed): Draw well taps, guard rings and supply rails in the charge-pump layout generator
- **PR #205**: feat(layout): connect MOS guard rings to their routed body rails
- **Issue #197** (closed): Split sim/tests/test_layout.py (1,138 lines) into sibling layout, toolchain-pin, and DRC test modules and unify fake_klt
- **PR #199**: test(layout): split toolchain and DRC suites and share the klt stand-in
- **Issue #122** (closed): Revalidate the LVS negative controls before a clean verdict rests on them
- **PR #195**: fix(lvs): detect renamed pins and lost anchors on clean cells
- **Issue #188** (closed): Remove frozen pre-migration parser copies from sim/tests/test_ngspice_screen.py (~190 LOC)
- **PR #201**: test(sim): replace frozen ngspice parser copies with direct edge cases
- **PR #196**: feat(layout): route top-cell tiles and Metal5 pads for LVS match
- **Issue #117** (closed): Route inter-tile nets and interface pads; reach LVS match on the charge-pump stream
- **Issue #182** (closed): README: show the layout, regenerated as it changes (commit and DRC state stated)
- **PR #193**: ci: render the layout preview without text labels

### 2026-12-02

- **PR #192**: feat: publish a rolling charge pump layout preview
- **Issue #163** (closed): Simplify markdown table lint: drop unused GFM container modelling (~400 LOC)
- **PR #189**: refactor(sim): drop GFM container modelling from the markdown table lint
- **Issue #187** (closed): Consolidate duplicated terminal-stress scoring into harness/terminal_stress and drop standby.py cross-experiment import
- **PR #191**: refactor(sim): share one terminal-stress scorer across screens
- **PR #184**: sim(standby): measure gated-rail excursions; record a clamp attempt that leaves S6 failed
- **PR #186**: refactor(lvs): consolidate report verification and error plumbing in run_lvs.py
- **Issue #155** (closed): Contain ring/undershoot on the gated rail of the EN-low bias cut (S6 exceedances)
- **Issue #185** (closed): Consolidate duplicated report-verification and CLI error plumbing in layout/lvs/run_lvs.py
- **PR #180**: refactor(sim): move the toolchain skip/fail test gates into harness/simgate
- **Issue #179** (closed): Consolidate duplicated toolchain skip/fail test gates into sim/harness/simgate.py

### 2026-12-01

- **PR #177**: refactor(lvs): render the LVS references from generate_layout.flatten instead of a private walker
- **Issue #176** (closed): Consolidate duplicated netlist flattener in layout/lvs/run_lvs.py onto generate_layout.flatten
- **PR #172**: fix(layout): hash the pin gate's harness modules in record inputs
- **Issue #171** (closed): layout/record.json inputs do not hash sim/harness/toolchain.py, which now gates the layout lane
- **PR #170**: refactor(toolchain): import the pin-file skeleton in layout/toolchain_pin from harness.toolchain
- **Issue #168** (closed): Consolidate the generic pin-check skeleton re-derived in layout/toolchain_pin.py into harness/toolchain
- **PR #169**: refactor(sim): move Point, MODEL_SHA, corner header and deck-list provenance into harness/ngspice_screen
- **Issue #164** (closed): Consolidate duplicated 6-axis Point, deck header, MODEL_SHA, and batch unit-provenance helpers into harness/ngspice_screen
- **PR #167**: test(sim): pin §7's xn1/xn2 union, cut-device and convergence figures from the standby record
- **Issue #166** (closed): test_standby: pin §7's remaining eight unpinned prose figures (xn1/xn2 counts, cut-device pair, convergence bounds)
- **PR #165**: test(sim): pin §7's 0001-side 3.64875 V and 131 mV delta from records
- **Issue #161** (closed): test_standby: pin §7's 0001-side 3.64875 V figure and the 131 mV delta
- **PR #160**: docs(spec): frame the 131 mV delta as class-max and pin §7 counts
- **PR #159**: fix: model GFM lazy continuation in the markdown table lint
- **PR #154**: fix: lint markdown tables nested inside list items
- **PR #153**: sim(standby): measure EN-low standby and recovery of the bias-cut candidate and propose a gated S11 standby row
- **Issue #158** (closed): Markdown table lint false-positives on GFM lazy continuation (block quotes, 1-3 space lazy headers)
- **Issue #157** (closed): Spec 0002 §7: correct the 0001 attribution of the 3.64875 V figure, and close the one vacuous S6 prose assertion
- **Issue #149** (closed): Markdown table lint skips tables indented inside list items (false negative)
- **Issue #72** (closed): Resync installed Loom scripts: config-resolver argv bug breaks create-pr.sh

### 2026-11-30

- **Issue #146** (closed): Lint markdown tables for unescaped pipes (bounds silently dropped at render)
- **PR #148**: test(sim): lint markdown tables for rows GitHub truncates or pads
- **Issue #55** (closed): Run the GF180 DRC deck on the pump stream and record rule coverage
- **PR #124**: feat(layout): add pinned-deck DRC evidence for T1 item 3 and fix the packer's um/dbu gaps and off-grid origins
- **PR #141**: refactor(sim): share the klt sim deck-list plumbing between batch.py and compare.py
- **Issue #139** (closed): Consolidate duplicated klt sim batch deck-list plumbing across active-regulation and topology-compare
- **Issue #116** (closed): Route intra-cell signal nets in the charge-pump layout generator
- **PR #140**: feat(layout): route every subcircuit cell's nets between its children's pins and verify each cell with LVS
- **Issue #142** (closed): Layout outline is far above the proposed S7 core-area figure; no floorplan/packing pass exists
- **PR #136**: fix(layout): draw the poly resistors with r_length along the current path
- **PR #134**: fix(signoff): item 2 inventory says LVS has run and reports mismatch
- **Issue #133** (closed): signoff/item2.json description says LVS has not run on the stream; it has since #118
- **Issue #130** (closed): Poly resistors are drawn with length and width transposed, so all 13 extract as L=1 um, W=<design length>
- **PR #132**: fix(layout): draw the ppolyf_u_1k resistors with the high-Rs PCell
- **PR #127**: fix: make check:ci fail on skipped tests like the CI workflow
- **Issue #131** (closed): Guide docs PR receipt: WORK_PLAN render-hash does not match the spliced plan-body region
- **Issue #121** (closed): check:ci omits CI's skip-gating (REQUIRE_SIM=1 + fail-on-skip), so a box without ngspice/PDK can report success
- **Issue #114** (closed): Layout generator draws the 1 kΩ/□ poly resistors with the plain ppolyf_u PCell, so they extract as 350 Ω/□ devices
- **PR #128**: docs(lvs): disclose that the LVS reference shares the layout generator's netlist parser
- **PR #126**: refactor(sim): read the demo-variant coupon bbox through klayout.db
- **PR #119**: chore: wire package.json test/check scripts to the real commands
- **PR #118**: feat(layout): add a reproducible LVS of the charge-pump stream against its design netlist and bind it to T1 item 4
- **Issue #125** (closed): Circular loom:blocked between #56 and #113 freezes the whole layout/LVS lane
- **Issue #123** (closed): Disclose that the LVS reference shares the layout generator's netlist parser
- **Issue #110** (closed): Wire placeholder package.json scripts (always exit 1) to the repo's real test commands
- **Issue #103** (closed): Remove hand-rolled GDS bbox reader in demo_variant.py; use klayout.db
- **PR #112**: refactor(sim): derive the clock-cap terminal inventory from the shared harness walker
- **Issue #107** (closed): Consolidate clock-cap-screen's terminal inventory into harness/terminal_stress
- **PR #109**: feat(sim): screen the reverse PNP emitter-base polarity in active-regulation
- **Issue #105** (closed): Screen the reverse PNP emitter-base polarity in active-regulation with superseding records
- **PR #108**: feat(layout): generate the selected charge-pump placement as a pinned, reproducible GDS bound in T1 item 2
- **PR #106**: refactor(sim): consolidate the terminal-stress inventory into the harness
- **PR #104**: refactor(sim): route topology-compare through the shared ngspice helpers
- **PR #102**: fix(sim): box non-Manhattan GDS paths like KLayout in demo_variant
- **PR #100**: fix(sim): round PATH half-widths to whole dbu like KLayout in the demo_variant GDS reader
- **Issue #101** (closed): Consolidate topology-compare's ngspice measurement parser and hash helpers into harness/ngspice_screen
- **Issue #99** (closed): Consolidate duplicated terminal-stress inventory between active-regulation and topology-compare
- **Issue #98** (closed): demo_variant GDS reader under-estimates an odd-width PATH bbox by half a dbu per perpendicular side
- **Issue #96** (closed): demo_variant GDS path reader disagrees with KLayout on non-Manhattan PATH segments
- **Issue #90** (closed): Replay both screens' records with the shared harness helpers on ngspice 46
- **Issue #54** (closed): Generate and publish the selected charge-pump block layout

### 2026-11-29

- **PR #97**: fix(sim): honour PATHTYPE in the demo_variant GDS path reader
- **PR #95**: test(sim): consolidate the duplicated ngspice_screen helper tests
- **PR #92**: feat(design): select the cross-coupled doubler with a Dickson comparison, generated netlist and T1 item 1 attestation
- **PR #91**: refactor: consolidate the screens' ngspice helpers into sim/harness
- **PR #89**: feat: pin the sim toolchain and test the drift guard
- **PR #88**: feat: size the minimum demo pump and compare capacitor placements
- **PR #85**: feat: record the release peak and terminal screen in the 1 ns-edge benches
- **PR #83**: Measure discharged-output enable timing against the proposed S4 target
- **PR #82**: Complete the 135-point transistor pump and MIM corner grid
- **PR #78**: refactor: share ngspice preflight, runner, parser in clock-cap-screen
- **Issue #94** (closed): demo_variant.py GDS reader ignores PATHTYPE, over-estimating a path bbox by half the width at each end
- **Issue #93** (closed): Consolidate duplicated ngspice_screen helper unit tests into sim/tests/test_ngspice_screen.py
- **Issue #87** (closed): Consolidate cross-directory duplicated ngspice preflight, runner and parser between clock-cap-screen and active-regulation
- **Issue #86** (closed): Define the minimum demo-size shuttle variant of the charge pump
- **Issue #84** (closed): Measurement coverage of the 1 ns-edge benches: unrecorded release window and absent six-pair screen
- **Issue #77** (closed): Reproduce the clock-cap-screen records with the shared runners on ngspice 46
- **Issue #75** (closed): Consolidate duplicated ngspice preflight, runner, and measurement parser in sim/clock-cap-screen
- **Issue #53** (closed): Select a pump topology and regenerate its design netlist
- **Issue #41** (closed): Toolchain pin drift guard is inert: no pin file exists, no tests (activate or remove)

### 2026-11-27

- **PR #79**: refactor: share one native GF180D coupon DRC runner between both experiments
- **PR #74**: refactor: unify ngspice measurement parsing and CLI preflight
- **PR #71**: test: assert hashes and point coverage for pvt/controls/isolation
- **Issue #76** (closed): Consolidate duplicated native GF180D coupon DRC runners across clock-cap-screen and active-regulation
- **Issue #73** (closed): Consolidate drifted ngspice measurement parsers and preflight in sim/active-regulation
- **Issue #70** (closed): Assert provenance and point coverage for pvt, controls, and isolation records in test_active_regulation.py

### 2026-11-26

- **PR #68**: fix: align clock-cap-screen MOS stress table with terminal-stress.json
- **PR #66**: Measure the pump with transistor-level shunt and oscillator-rail regulation
- **PR #65**: Measure candidate clock, capacitor stress, and S7 footprint
- **PR #64**: Preserve non-finite pump measurements in strict companion JSON
- **PR #63**: Use the device map for charge-pump load-step stress checks
- **PR #52**: Record the analog T1 baseline and reproduce bench evidence in CI
- **PR #47**: fix: persist the companion JSON record the Markdown record points to
- **Issue #69** (closed): Guard the remaining hand-transcribed clock-cap-screen README tables against their records
- **Issue #67** (closed): Align two non-binding cells in sim/clock-cap-screen/README.md MOS stress table with terminal-stress.json
- **Issue #51** (closed): Bootstrap the analog T1 manifest and verify shipped testbenches and repo hygiene
- **Issue #49** (closed): Remove hardcoded vds_peak_pmos_during_step_v and unused CORNERS from sim/benches/generate.py
- **Issue #48** (closed): Companion JSON record: render before creating the file, and non-finite measurements serialize as bare Infinity
- **Issue #46** (closed): pump_evidence.render_lines points readers to 'scope.output_lines in the JSON record', but write_record never writes a JSON file

### 2026-11-25

- **PR #42**: docs: index sim/records/ in sim/README.md
- **Issue #39** (closed): sim/README.md does not index the new sim/records/ evidence directory
- **PR #35**: fix: always emit the Scope rule heading in rendered records
- **Issue #28** (closed): render_lines can no longer return an empty list, leaving a dead guard and an unconditional Scope-rule heading
- **PR #37**: docs: record ngspice 45.2 vs 47 sim-tests outcome comparison
- **Issue #33** (closed): sim gate runs ngspice-45.2 while recorded evidence is ngspice-47: sensitivity unmeasured
- **PR #38**: fix: use PvtPoint.as_dict() for Vout scope lines so mimcap tag is recorded
- **Issue #31** (closed): pump_evidence.evaluate drops mimcap, leaving output_lines' mimcap branch dead on the report path
- **PR #34**: fix: expect NO_STRESS_LINE for empty scope in render_lines summary test
- **Issue #32** (closed): sim-tests fails deterministically on main: test_single_point_and_empty asserts [] while render_lines emits NO_STRESS_LINE
- **Issue #27** (closed): sim-tests CI pins the PDK revision but floats ngspice and ciel versions
- **PR #30**: ci: pin ciel and document floating ngspice in sim-tests
- **Issue #17** (closed): Scope-rule record section is silent on device stress for a bench with no stress_* measurements
- **PR #23**: feat: state absence of device-stress measurements in scope section
- **PR #26**: ci: run sim/tests in CI and fail instead of skip when the simulator is missing
- **Issue #21** (closed): No CI workflow runs the sim test suite — 'CI green' in this repo means CodeQL only
- **PR #25**: test: cover render_markdown MIM-corner UNVERIFIED tag
- **Issue #22** (closed): render_markdown's 'MIM-corner coverage UNVERIFIED' line has no test coverage
- **PR #24**: feat: summarize Vout scope bullets per measurement in Markdown record
- **Issue #18** (closed): Scope-rule section enumerates 405 Vout bullets per record on the default 135-point grid
- **PR #19**: feat: add mimcap axis to sensitivity checks and tag unverified MIM coverage
- **Issue #15** (closed): The mimcap corner axis is inert for every current bench: no bench instantiates a MIM cap device
- **PR #16**: feat: apply Vout-load and device-stress scope rule in the report path
- **Issue #12** (closed): pump_evidence.output_lines/stress_margins are never called outside tests: wire into report or drop
- **Issue #7** (closed): Flying-cap value is held at typical: the PVT grid does not sweep the PDK's MIM capacitor corners
- **PR #13**: feat: add mimcap corner family and 135-point PVT grid with report tagging
- **Issue #11** (closed): Report two Loom work-docs observations upstream (WORK_LOG seed template; archive footer handling)
- **Issue #9** (closed): WORK_LOG.md: dated entries land nested under '## Archives'
- **PR #10**: docs: add Entries heading to WORK_LOG.md above dated blocks
- **PR #5**: feat: add charge-pump stress, load, load-step and startup benches
- **Issue #2** (closed): Harness bootstrap: pump testbenches, device-stress and load benches

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->
