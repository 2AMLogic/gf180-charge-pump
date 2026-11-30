"""Run, check and reproduce layout/lvs/report.json: the LVS of the #54 stream against the #53 design (issue #56),
and layout/lvs/cells.json: the cell-level LVS of every subcircuit cell (issue #116).

The two inputs are independent. The layout side is extracted from
layout/charge_pump.gds by the pinned ``klt``'s gf180mcu deck; the reference
side is ``.subckt charge_pump`` of design/charge_pump.spice expanded to one
literal-geometry device card per drawn device (layout/lvs/reference.spice,
regenerated here, never edited by hand). Nothing on the layout side is derived
from the reference: the layout netlist comes from the stream's shapes and the
five interface labels alone.

    python3 layout/lvs/run_lvs.py                 rewrite request.json, reference.spice, cells.spice and report.json
    python3 layout/lvs/run_lvs.py --check         exit 0 only when the committed request, references and report are
                                                  byte-identical to fresh ones, `klt lvs --check` holds and the
                                                  cell-level evidence is bound to the committed stream
    python3 layout/lvs/run_lvs.py --check --rerun also re-run the whole-stream compare and the compares of the
                                                  smallest and the largest subcircuit cell, and require the committed
                                                  reports to reproduce
    python3 layout/lvs/run_lvs.py --cells         compare every subcircuit cell below the top with its own subcircuit
                                                  and rewrite cells.spice, cells.json and the two full cell reports
    python3 layout/lvs/run_lvs.py --controls      run the negative controls on scratch copies

The cell-level compares (#116) take one subcircuit cell as layout top against
a reference circuit of its own (``cell_netlist``): the cell's ports bound to
the flattened nets they connect to, which is also how the generator labels the
cell's pins, and the devices of the cell's subtree. The committed summary
(``cells.json``) records every cell's net count and verdict; the full reports
of the smallest and the largest cell are committed beside it.

The deck is pinned through ``DECK_HASH``: every run, including each control,
must record that ``provenance.deck.content_hash`` (the pinned klt 0.9.2 predates
``--expect-deck-hash``, so the assertion is made here). ``--rerun`` replays the
committed request.json rather than ``klt lvs --check --rerun``, which cannot
reconstruct ``layout.top_cell_pins`` and would report a pin-count drift that is
not one.

Exit codes: 0 written, verified, or every control behaved as predicted; 1 klt
failed to run (no verdict) or a control did not behave as predicted; 2 a
committed file is missing; 3 drift (a committed file differs from a fresh one,
the recorded deck is not the pinned one, or a committed report no longer
holds). The compare's own verdict lives in the report and never changes these
codes: a ``mismatch`` report is current evidence, and `klt signoff` grades it.

Run under the pinned toolchain (signoff/requirements.txt and the PDK revision
from signoff/README.md); anything else is refused with exit 3 before a file is
read, by the shared guard layout/toolchain_pin.py.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(ROOT / "sim"))
import generate_layout  # noqa: E402
import toolchain_pin  # noqa: E402
from harness.strict_json import no_duplicate_keys  # noqa: E402

REQUEST = HERE / "request.json"
REFERENCE = HERE / "reference.spice"
REPORT = HERE / "report.json"
STREAM = HERE.parent / "charge_pump.gds"
CELLS = HERE / "cells.json"
CELL_REFERENCE = HERE / "cells.spice"
CELL_REPORTS = HERE / "cells"
NETLIST = generate_layout.NETLIST

DECK = "gf180mcu"
#: provenance.deck.content_hash klt 0.9.2 records for the gf180mcu deck with its default options.
DECK_HASH = "sha256:c3f2cce49000857a3a71cb65203aabf0eb27cd0ee6b1c60e29792355c455c4b1"
TOP_SUBCKT = generate_layout.TOP_SUBCKT
TOP_CELL = generate_layout.TOP_CELL
#: Device models the deck's curated reference table does not name, bound to the class it extracts them as.
DEVICE_MAP = {
    "ppolyf_u_1k_6p0": {"kind": "resistor", "class": "ppolyf_u_1k", "length_param": "r_length", "width_param": "r_width"},
    "pnp_05p00x05p00": {"kind": "bipolar", "class": "bjt"},
}
#: Negative controls: the supply pin that is cut, and the unit cell placed exactly once whose terminals are shorted.
CUT_PIN = "vdd"
REWIRE_UNIT = "NFET_03V3_W8_L1"
LABEL_LAYER = generate_layout.LABEL_LAYER
METAL1 = (34, 0)
STRAP_WIDTH = 10

EXIT_OK, EXIT_FAILED, EXIT_MISSING, EXIT_DRIFT = 0, 1, 2, 3


class LvsError(RuntimeError):
    """klt produced no verdict."""


class DeckDrift(RuntimeError):
    """The run did not use the pinned deck bytes."""


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def micro(value: float) -> str:
    """A geometry in metres as a plain micrometre literal."""
    return f"{round(value * 1e6, 6):.6f}".rstrip("0").rstrip(".")


def unit_count(card: str) -> int:
    return int(card.rsplit("m=", 1)[1]) if " m=" in card else 1


def device_card(path: str, inst: generate_layout.Instance, given: dict, nets: list[str]) -> str:
    kind = generate_layout.MODELS[inst.model][0]
    joined = " ".join(nets)
    if kind == "mos":
        return f"x{path} {joined} {inst.model} w={micro(given['w'])}u l={micro(given['l'])}u m={int(given['m'])}"
    if kind == "mim":
        return (f"x{path} {joined} {inst.model} c_length={micro(given['c_length'])}u "
                f"c_width={micro(given['c_width'])}u m={int(given['m'])}")
    if kind == "res":
        return f"x{path} {joined} {inst.model} r_width={micro(given['r_width'])}u r_length={micro(given['r_length'])}u"
    return f"x{path} {joined} {inst.model}"


def in_scope(lines: dict, top: str) -> set[str]:
    """Every subcircuit reachable from ``top``."""
    seen: set[str] = set()
    stack = [top]
    while stack:
        model = stack.pop()
        if model in seen:
            continue
        seen.add(model)
        stack.extend(inst.model for inst in lines[model] if inst.model in lines)
    return seen


class Nets(dict):
    """Formal net name -> actual net for one subcircuit instance; names local to it are qualified by ``prefix``."""

    def __init__(self, prefix: str):
        super().__init__()
        self.prefix = prefix

    def __missing__(self, name: str) -> str:
        return f"{self.prefix}{name}" if self.prefix else name


def walk_design(text: str, top: str = TOP_SUBCKT):
    """Walk ``top`` to ``(cards, nodes, ports, undrawn)``.

    ``cards`` are the literal-geometry device cards of ``top`` in netlist
    order. ``nodes`` maps the path of every subcircuit instance below ``top``
    to its model, the flattened nets of its ports (in port order) and the cards
    in its subtree. ``ports`` is every subcircuit's port list.
    """
    lines, ports, params, undrawn = generate_layout.parse(text)
    if top not in lines:
        raise generate_layout.DesignError(f"no .subckt {top} in the netlist")
    nodes: dict[str, dict] = {}

    def walk(path: str, model: str, scope: dict, nets: Nets) -> list[str]:
        scope = {**{k: generate_layout.evaluate(v, {}) for k, v in params[model].items()}, **scope}
        cards: list[str] = []
        for inst in lines[model]:
            sub_path = f"{path}.{inst.name}" if path else inst.name
            if inst.model in lines:
                if len(inst.nets) != len(ports[inst.model]):
                    raise generate_layout.DesignError(
                        f"{sub_path}: {len(inst.nets)} nets for {len(ports[inst.model])} ports of {inst.model}")
                bound = Nets(f"{sub_path}.")
                bound.update({formal: nets[actual] for formal, actual in zip(ports[inst.model], inst.nets, strict=True)})
                cards_below = walk(sub_path, inst.model, {k: generate_layout.evaluate(v, scope) for k, v in inst.params.items()}, bound)
                nodes[sub_path] = {"model": inst.model, "nets": [nets[net] for net in inst.nets], "cards": cards_below}
                cards += cards_below
                continue
            if inst.model in generate_layout.REFUSED_MODELS:
                raise generate_layout.DesignError(f"{inst.model} on {sub_path} is refused: it needs a decision record (CLAUDE.md)")
            if inst.model not in generate_layout.MODELS:
                raise generate_layout.DesignError(f"unclassified device {inst.model} on {sub_path}")
            given = {k: generate_layout.evaluate(v, scope) for k, v in inst.params.items()}
            m = given.setdefault("m", 1)
            if not float(m).is_integer() or m < 1:
                raise generate_layout.DesignError(f"{sub_path}: m must be a positive integer, got {m}")
            cards.append(device_card(sub_path, inst, given, [nets[net] for net in inst.nets]))
        return cards

    cards = walk("", top, {}, Nets(""))
    return cards, nodes, ports, undrawn


def reference_netlist(text: str) -> tuple[str, list[str]]:
    """``.subckt charge_pump`` expanded to literal-geometry cards; also the undrawn lines it omits.

    Every subcircuit of the design is walked with its parameters evaluated and
    its formal ports bound to the nets at the call site, so a device wrapper
    such as ``n6`` with a call-site ``w=`` becomes one card with the literal
    width and the caller's nets; a node internal to an instance is qualified by
    the instance's path. The assumed parasitic capacitors (``cr0``-``cr2``,
    ``cpa``, ``cpb``) are not drawn devices (layout/record.json ``undrawn``) and
    are left out; the header of the written file names them.
    """
    cards, _, ports, undrawn = walk_design(text)
    scope = in_scope(generate_layout.parse(text)[0], TOP_SUBCKT)
    omitted = [line for sub, line in undrawn if sub in scope]
    header = [
        "* LVS reference: design/charge_pump.spice .subckt charge_pump, flattened to drawn devices.",
        "* GENERATED by layout/lvs/run_lvs.py -- DO NOT EDIT. Check with: python3 layout/lvs/run_lvs.py --check",
        f"* {len(cards)} device cards, {sum(unit_count(card) for card in cards)} unit devices.",
        f"* Omitted ({len(omitted)}): assumed parasitic capacitors, not drawn devices (layout/record.json undrawn):",
        *[f"*   {line}" for line in omitted],
    ]
    body = [f".subckt {TOP_SUBCKT} {' '.join(ports[TOP_SUBCKT])}", *cards, f".ends {TOP_SUBCKT}"]
    return "\n".join([*header, *body]) + "\n", omitted


#: The vertical PNP's emitter geometry, read from the PDK cell name (``pnp_<w>x<l>``: 5.00 x 5.00 um).
_BJT_CELL = re.compile(r"pnp_(\d+)p(\d+)x(\d+)p(\d+)$")


def bjt_card(card: str) -> str:
    """A ``pnp_*`` device card as the plain-element ``Q`` card the layout's ``bjt`` class compares against.

    The deck's curated reference table has no emitter area for the gf180mcu
    PNP, so the ``subckt-call`` conversion gives the reference device ``AE=0``
    while the layout extracts the drawn emitter area; ``AE`` is one of the
    class's compared parameters, so every BJT would report a property mismatch
    once its nets match. The PDK cell name states the emitter, so the card
    states it too: ``AE`` in pm^2 (um^2) and ``PE`` in um, the units KLayout's
    reader scales to the layout side's.
    """
    tokens = card.split()
    model = next((token for token in tokens if token in generate_layout.MODELS), None)
    match = _BJT_CELL.fullmatch(model) if model is not None and generate_layout.MODELS[model][0] == "pnp" else None
    if match is None:
        raise generate_layout.DesignError(f"not a bipolar device card with its emitter geometry in the cell name: {card!r}")
    width, length = ((int(match.group(i)) + int(match.group(i + 1)) / 100) for i in (1, 3))
    terminals = [generate_layout.label_of(net) for net in tokens[1:1 + len(generate_layout.TERMINALS["pnp"])]]
    return f"Q{generate_layout.label_of(tokens[0][1:])} {' '.join(terminals)} bjt AE={width * length:g}p PE={2 * (width + length):g}u"


def cell_netlist(text: str) -> tuple[str, dict[str, dict]]:
    """Every subcircuit cell below the top as its own ``.subckt``, and a summary of each.

    The cells are named like the layout's (the instance path, upper case). Each
    one's ports are the flattened nets its subcircuit's ports bind to, spelled
    the way the layout's pin labels spell them (``.`` as ``_``) and named once
    each: a layout circuit has one pin per labelled net, so two ports of a
    device wrapper that the call site binds to one net (``xn1 m m vss vss``)
    are one pin on both sides. Its cards are the devices of its subtree with
    the same spelling. The layout and the reference then name every net alike,
    so the compare can assert each pin by name. The BJT cards are plain-element
    cards carrying the emitter geometry (``bjt_card``).
    """
    _, nodes, ports, _ = walk_design(text)
    summaries: dict[str, dict] = {}
    blocks = [
        "* LVS reference for the subcircuit cells: design/charge_pump.spice, one .subckt per subcircuit instance",
        "* below charge_pump: its ports are the flattened nets they bind to (each named once, '.' written as '_'),",
        "* its devices expanded to drawn devices; bipolar cards state the emitter geometry of the PDK cell name.",
        "* GENERATED by layout/lvs/run_lvs.py -- DO NOT EDIT. Check with: python3 layout/lvs/run_lvs.py --check",
    ]
    for path, node in nodes.items():
        cell = generate_layout.Node(path, node["model"]).cell_name
        cards = []
        for card in node["cards"]:
            tokens = card.split()
            model = next(token for token in tokens if token in generate_layout.MODELS)
            if generate_layout.MODELS[model][0] == "pnp":
                cards.append(bjt_card(card))
                continue
            # The instance names lose their dots too: KLayout's reader would otherwise nest the device in a
            # subcircuit per path component, away from the cell's own circuit.
            cards.append(" ".join(generate_layout.label_of(token) if index == 0 else token if "=" in token or token in generate_layout.MODELS
                                  else generate_layout.label_of(token) for index, token in enumerate(tokens)))
        pins = list(dict.fromkeys(generate_layout.label_of(net) for net in node["nets"]))
        blocks += [f".subckt {cell} {' '.join(pins)}", *cards, f".ends {cell}"]
        summaries[cell] = {"subckt": node["model"], "path": path, "ports": list(ports[node["model"]]), "nets": node["nets"],
                           "pins": pins, "devices": len(node["cards"]), "units": sum(unit_count(card) for card in node["cards"])}
    return "\n".join(blocks) + "\n", summaries


def cell_request(cell: str, layout_file: str = "../charge_pump.gds", reference_file: str = "cells.spice") -> dict:
    """The ``klt lvs`` request of one subcircuit cell: the cell as layout top against its ``.subckt``."""
    return {
        "layout": {"file": layout_file, "deck": DECK, "top": cell, "top_cell_pins": True},
        "reference": {
            "netlist": reference_file,
            "top": cell,
            "form": "subckt-call",
            "deck": DECK,
            "device_map": DEVICE_MAP,
        },
        "options": {"flatten_layout": True, "anchor_top_level_pins": True, "strict_top_level_pin_count": True},
    }


def canonical_request(layout_file: str = "../charge_pump.gds", reference_file: str = "reference.spice") -> dict:
    """The klt lvs request; paths are relative to the request file's own directory."""
    return {
        "layout": {"file": layout_file, "deck": DECK, "top": TOP_CELL, "top_cell_pins": True},
        "reference": {
            "netlist": reference_file,
            "top": TOP_SUBCKT,
            "form": "subckt-call",
            "deck": DECK,
            "device_map": DEVICE_MAP,
        },
        "options": {"flatten_layout": True, "anchor_top_level_pins": True, "strict_top_level_pin_count": True},
    }


def fresh_files() -> dict[Path, bytes]:
    request = (json.dumps(canonical_request(), indent=2) + "\n").encode()
    text = NETLIST.read_text()
    return {REQUEST: request, REFERENCE: reference_netlist(text)[0].encode(), CELL_REFERENCE: cell_netlist(text)[0].encode()}


def load_report(path: Path) -> dict:
    return json.loads(path.read_text(), object_pairs_hook=no_duplicate_keys)


def klt_lvs(request: Path, output: Path, klt: tuple[str, ...] = toolchain_pin.KLT) -> dict:
    """Run the compare and return its report. klt's exit 3 is the ``mismatch`` verdict, not a failure."""
    argv = [*klt, "lvs", str(request), "--format", "json", "-o", str(output)]
    try:
        proc = subprocess.run(argv, text=True, capture_output=True, check=False)
    except OSError as exc:
        raise LvsError(f"`{' '.join(argv)}` could not run: {exc}") from exc
    if proc.returncode not in (0, 3, 4) or not output.is_file():
        raise LvsError(f"`{' '.join(argv)}` exited {proc.returncode} without a report:\n{proc.stdout}\n{proc.stderr}")
    report = load_report(output)
    recorded = (report.get("provenance") or {}).get("deck") or {}
    if recorded.get("content_hash") != DECK_HASH:
        raise DeckDrift(
            f"the compare recorded deck {DECK} {recorded.get('content_hash')}, not the pinned {DECK_HASH}: "
            "the klt build is not the one this evidence was recorded with"
        )
    return report


def klt_check(report: Path, klt: tuple[str, ...] = toolchain_pin.KLT) -> dict:
    """``klt lvs --check`` in cheap mode: does the committed report still hold against its inputs."""
    argv = [*klt, "lvs", "--check", str(report), "--format", "json"]
    try:
        proc = subprocess.run(argv, text=True, capture_output=True, check=False)
    except OSError as exc:
        raise LvsError(f"`{' '.join(argv)}` could not run: {exc}") from exc
    if proc.returncode not in (0, 3):
        raise LvsError(f"`{' '.join(argv)}` exited {proc.returncode}:\n{proc.stdout}\n{proc.stderr}")
    try:
        return json.loads(proc.stdout)
    except ValueError as exc:
        raise LvsError(f"`{' '.join(argv)}` printed no JSON check report: {exc}\n{proc.stdout}") from exc


def binding_problems(report: dict, stream_sha256: str, reference_sha256: str) -> list[str]:
    """What a report must record about its inputs; the shortfalls (empty == bound)."""
    provenance = report.get("provenance") or {}
    environment = report.get("environment") or {}
    problems = []
    if (provenance.get("input") or {}).get("content_hash") != f"sha256:{stream_sha256}":
        problems.append("provenance.input.content_hash does not pin the committed stream")
    if environment.get("reference_sha256") != reference_sha256:
        problems.append("environment.reference_sha256 does not pin the committed reference")
    if (provenance.get("deck") or {}).get("content_hash") != DECK_HASH:
        problems.append("provenance.deck.content_hash is not the pinned deck")
    if not environment.get("engine") or not environment.get("engine_version"):
        problems.append("the engine is not named")
    return problems


# ---------------------------------------------------------------- cell level


def extremes(summaries: dict[str, dict]) -> tuple[str, str]:
    """The smallest and the largest subcircuit cell by the devices drawn in them (the name breaks a tie)."""
    ordered = sorted(summaries, key=lambda cell: (summaries[cell]["devices"], cell))
    return ordered[0], ordered[-1]


def cell_summary(cell: str, info: dict, report: dict) -> dict:
    """One row of cells.json: what was compared, and the verdict-bearing fields of the cell's report."""
    seen = observed(report)
    return {
        "cell": cell, "subckt": info["subckt"], "path": info["path"],
        "devices": info["devices"], "units": info["units"],
        "ports": info["ports"], "pins": info["pins"], "nets": [generate_layout.label_of(net) for net in info["nets"]],
        "status": seen["status"], "counts": report["counts"], "anchored": seen["anchored"], "rejected": seen["rejected"],
        "pin_count_error": seen["pin_count_error"], "mismatch_count": report["mismatch_count"], "error_count": report["error_count"],
        "category_counts": report["category_counts"],
        "body_verification": report["body_verification"]["status"],
        "power_connectivity": report["power_connectivity"]["status"],
    }


def compare_cells(summaries: dict[str, dict], cells=None, klt: tuple[str, ...] = toolchain_pin.KLT) -> dict[str, dict]:
    """Run the compare of each cell in ``cells`` (every one by default); return ``{cell: report}``.

    The requests are written beside the committed request so the paths they
    name resolve to the committed stream and cell reference, and the reports
    echo them repo-relative exactly as the whole-stream report does.
    """
    reports: dict[str, dict] = {}
    with tempfile.TemporaryDirectory(dir=HERE) as temp:
        scratch = Path(temp)
        for cell in cells or summaries:
            request = scratch / f"{cell}.json"
            request.write_text(json.dumps(cell_request(cell, "../../charge_pump.gds", "../cells.spice"), indent=2) + "\n")
            reports[cell] = klt_lvs(request, scratch / f"{cell}.report.json", klt)
    return reports


def render_cells(summaries: dict[str, dict], reports: dict[str, dict], smallest: str, largest: str) -> dict:
    return {
        "schema_version": 1,
        "kind": "gf180-charge-pump-cell-lvs",
        "issue": 116,
        "layout": {"path": STREAM.relative_to(ROOT).as_posix(), "sha256": file_sha256(STREAM), "top": "one subcircuit cell per compare"},
        "reference": {"path": CELL_REFERENCE.relative_to(ROOT).as_posix(), "sha256": file_sha256(CELL_REFERENCE),
                      "form": "subckt-call", "top": "the cell's own .subckt, named like the cell"},
        "deck": {"name": DECK, "content_hash": DECK_HASH},
        "options": {"flatten_layout": True, "anchor_top_level_pins": True, "strict_top_level_pin_count": True},
        "smallest": smallest, "largest": largest,
        "reports": {cell: (CELL_REPORTS / f"{cell}.report.json").relative_to(ROOT).as_posix() for cell in (smallest, largest)},
        "cells": [cell_summary(cell, summaries[cell], reports[cell]) for cell in summaries],
    }


def cell_binding_problems(committed: dict, summaries: dict[str, dict], stream_sha256: str, reference_sha256: str) -> list[str]:
    """What cells.json must record about its inputs and cells; the shortfalls (empty == bound)."""
    problems = []
    if (committed.get("layout") or {}).get("sha256") != stream_sha256:
        problems.append("layout.sha256 does not pin the committed stream")
    if (committed.get("reference") or {}).get("sha256") != reference_sha256:
        problems.append("reference.sha256 does not pin the committed cell reference")
    if (committed.get("deck") or {}).get("content_hash") != DECK_HASH:
        problems.append("deck.content_hash is not the pinned deck")
    rows = committed.get("cells") or []
    if [row.get("cell") for row in rows] != list(summaries):
        problems.append("the compared cells are not the design's subcircuit cells, in reference order")
        return problems
    for row in rows:
        info = summaries[row["cell"]]
        static = {"subckt": info["subckt"], "path": info["path"], "devices": info["devices"], "units": info["units"],
                  "ports": info["ports"], "pins": info["pins"],
                  "nets": [generate_layout.label_of(net) for net in info["nets"]]}
        if any(row.get(key) != value for key, value in static.items()) or row.get("status") not in ("match", "mismatch"):
            problems.append(f"cells[{row['cell']}] does not describe the design's cell")
    return problems


def write_cells(klt: tuple[str, ...] = toolchain_pin.KLT) -> int:
    """Compare every subcircuit cell; write cells.json and the full reports of the smallest and the largest."""
    summaries = cell_netlist(NETLIST.read_text())[1]
    try:
        reports = compare_cells(summaries, klt=klt)
    except LvsError as exc:
        print(exc, file=sys.stderr)
        return EXIT_FAILED
    except DeckDrift as exc:
        print(exc, file=sys.stderr)
        return EXIT_DRIFT
    stream_sha, reference_sha = file_sha256(STREAM), file_sha256(CELL_REFERENCE)
    problems = [f"{cell}: {problem}" for cell, report in reports.items() for problem in binding_problems(report, stream_sha, reference_sha)]
    if problems:
        print(f"{CELLS}: " + "; ".join(problems), file=sys.stderr)
        return EXIT_DRIFT
    smallest, largest = extremes(summaries)
    CELL_REPORTS.mkdir(exist_ok=True)
    for stale in CELL_REPORTS.glob("*.report.json"):
        stale.unlink()
    for cell in (smallest, largest):
        (CELL_REPORTS / f"{cell}.report.json").write_text(json.dumps(reports[cell], indent=2) + "\n")
    rendered = render_cells(summaries, reports, smallest, largest)
    CELLS.write_text(json.dumps(rendered, indent=2) + "\n")
    for path in (CELL_REFERENCE, CELLS, *(ROOT / rendered["reports"][cell] for cell in (smallest, largest))):
        print(f"wrote {path}")
    matched = sum(row["status"] == "match" for row in rendered["cells"])
    print(f"{len(rendered['cells'])} subcircuit cells compared, {matched} match; "
          f"smallest {smallest} ({summaries[smallest]['units']} devices), largest {largest} ({summaries[largest]['units']} devices)")
    return EXIT_OK


def check_cells(rerun: bool, klt: tuple[str, ...] = toolchain_pin.KLT) -> int:
    """cells.json and the two committed cell reports are bound to the committed inputs and still hold."""
    if not CELLS.is_file():
        print(f"{CELLS}: missing (run python3 layout/lvs/run_lvs.py --cells)", file=sys.stderr)
        return EXIT_MISSING
    summaries = cell_netlist(NETLIST.read_text())[1]
    committed = load_report(CELLS)
    stream_sha, reference_sha = file_sha256(STREAM), file_sha256(CELL_REFERENCE)
    problems = cell_binding_problems(committed, summaries, stream_sha, reference_sha)
    if problems:
        print(f"{CELLS}: " + "; ".join(problems), file=sys.stderr)
        return EXIT_DRIFT
    smallest, largest = extremes(summaries)
    if (committed["smallest"], committed["largest"]) != (smallest, largest):
        print(f"{CELLS}: its smallest and largest cells are not the design's", file=sys.stderr)
        return EXIT_DRIFT
    for cell in (smallest, largest):
        path = ROOT / committed["reports"][cell]
        if not path.is_file():
            print(f"{path}: missing (run python3 layout/lvs/run_lvs.py --cells)", file=sys.stderr)
            return EXIT_MISSING
        try:
            held = klt_check(path, klt)
        except LvsError as exc:
            print(exc, file=sys.stderr)
            return EXIT_FAILED
        if held.get("status") != "match":
            print(f"{path}: klt lvs --check reports {held.get('status')}:", file=sys.stderr)
            for entry in held.get("checks") or []:
                if not entry.get("match", True):
                    print(f"  {entry.get('field')}: expected {entry.get('expected')}, found {entry.get('actual')}", file=sys.stderr)
            return EXIT_DRIFT
        report = load_report(path)
        problems = binding_problems(report, stream_sha, reference_sha)
        if report.get("top") != cell:
            problems.append(f"top is {report.get('top')}, not {cell}")
        row = next((row for row in committed["cells"] if row["cell"] == cell), None)
        if row != cell_summary(cell, summaries[cell], report):
            problems.append("the cells.json summary of this cell is not its report's")
        if problems:
            print(f"{path}: " + "; ".join(problems), file=sys.stderr)
            return EXIT_DRIFT
        if rerun:
            try:
                again = compare_cells(summaries, [cell], klt)[cell]
            except LvsError as exc:
                print(exc, file=sys.stderr)
                return EXIT_FAILED
            except DeckDrift as exc:
                print(exc, file=sys.stderr)
                return EXIT_DRIFT
            differing = sorted(key for key in VERDICT_FIELDS if again.get(key) != report.get(key))
            if differing:
                print(f"{path}: a fresh compare differs from the committed report in {', '.join(differing)}", file=sys.stderr)
                return EXIT_DRIFT
    matched = sum(row["status"] == "match" for row in committed["cells"])
    print(f"{CELLS}: current{' and the smallest and largest cells reproduced' if rerun else ''}; "
          f"{len(committed['cells'])} subcircuit cells, {matched} match")
    return EXIT_OK


VERDICT_FIELDS = ("status", "counts", "mismatch_count", "error_count", "category_counts", "category_error_counts",
                  "body_verification", "power_connectivity", "net_correspondence", "top", "reference_top")


def supply_pin_label(layout, name: str):
    """The one top-cell label that makes ``name`` an interface pin."""
    top = layout.cell(TOP_CELL)
    label = layout.layer(*LABEL_LAYER)
    texts = [s for s in top.shapes(label).each() if s.is_text() and s.text.string == name]
    if len(texts) != 1:
        raise LvsError(f"expected one {name!r} label on {TOP_CELL}, found {len(texts)}")
    return top, label, texts[0]


def cut_supply_pin(layout, name: str = CUT_PIN) -> None:
    """Take one supply pin's label off its pad: the pad keeps its metal and loses its name."""
    top, label, text = supply_pin_label(layout, name)
    top.shapes(label).erase(text)


def rename_supply_pin(layout, name: str = CUT_PIN) -> None:
    """Relabel one supply pin, so a pin still sits on the pad but no longer under its name."""
    import klayout.db as db  # noqa: PLC0415

    top, label, text = supply_pin_label(layout, name)
    x, y = text.text.x, text.text.y
    top.shapes(label).erase(text)
    top.shapes(label).insert(db.Text(f"{name}_cut", x, y))


def rewire_device(layout, unit_name: str = REWIRE_UNIT) -> None:
    """Short every terminal of the one device built from ``unit_name`` with a Metal1 strap."""
    import klayout.db as db  # noqa: PLC0415

    unit = layout.cell(unit_name)
    if unit is None:
        raise LvsError(f"no unit cell {unit_name} in the stream")
    placements = sum(1 for cell in layout.each_cell() for inst in cell.each_inst() if inst.cell == unit)
    if placements != 1:
        raise LvsError(f"unit cell {unit_name} is placed {placements} times; the control needs exactly one device")
    metal = layout.layer(*METAL1)
    boxes = [s.box for s in unit.shapes(metal).each()]
    if len(boxes) < 2:
        raise LvsError(f"unit cell {unit_name} has {len(boxes)} Metal1 shapes; nothing to short")
    left, right = min(b.left for b in boxes), max(b.right for b in boxes)
    middle = (min(b.bottom for b in boxes) + max(b.top for b in boxes)) // 2
    unit.shapes(metal).insert(db.Box(left, middle - STRAP_WIDTH // 2, right, middle + STRAP_WIDTH // 2))


def observed(report: dict) -> dict:
    """The verdict-bearing fields the controls are predicted on.

    ``anchored`` is the set of interface pins the compare asserted by name
    (reference spelling, upper case); ``rejected`` those whose layout net is not
    the reference net of that name; ``pin_pairs`` the ``[layout, reference]``
    names of the pins the comparer paired.
    """
    anchored: set[str] = set()
    rejected: set[str] = set()
    for entry in report["mismatches"]:
        if entry["category"] == "topology.top_level_pins_anchored":
            anchored = set(entry["details"]["pins"])
        elif entry["category"] == "hints.rejected":
            rejected.add(entry["details"]["anchored_top_level_pin"])
    return {
        "status": report["status"],
        "devices": report["counts"]["devices"]["layout"],
        "nets": report["counts"]["nets"]["layout"],
        "pins": report["counts"]["pins"]["layout"],
        "anchored": sorted(anchored),
        "rejected": sorted(rejected),
        "pin_pairs": sorted([net["layout"], net["reference"]] for net in report.get("net_correspondence") or [] if net.get("pin")),
        "pin_count_error": any(entry["category"] == "pin.count" for entry in report["mismatches"]),
    }


CONTROLS = (
    ("cut_supply_pin", cut_supply_pin, "the vdd label is taken off its pad: the pad is no longer a pin"),
    ("rename_supply_pin", rename_supply_pin, "the vdd label is renamed: a pin sits on the pad, but not under its name"),
    ("rewire_device", rewire_device, "one device's terminals are shorted together"),
)


def without(pins: list[str], name: str) -> list[str]:
    return sorted(set(pins) - {name.upper()})


def run_controls(klt: tuple[str, ...] = toolchain_pin.KLT) -> list[dict]:
    """The negative controls on scratch copies; each row says whether the compare saw the corruption.

    A control is detected when the compare's verdict-bearing fields match its
    prediction on every asserted field, with a non-clean verdict. Each control
    asserts what is intrinsic to its corruption and relative to the committed
    report; the predictions therefore hold whether or not the committed report
    is itself clean, and whether or not the tiles are connected to the pads
    (#117): the two supply-pin controls predict that the pad's net leaves the
    VDD pairing (``pin_pairs``) and that the anchor set loses VDD, and the
    renamed pad keeps exactly one pin more than a pad with no label at all.
    The rewire control predicts the nets its strap merges from the design: the
    strap shorts the drain, source and bulk tie of one unit, so it merges the
    distinct nets those terminals are on.
    """
    base = observed(load_report(REPORT))
    unpaired = [pair for pair in base["pin_pairs"] if pair[1] != CUT_PIN.upper()]
    devices = [d for d in generate_layout.flatten(NETLIST.read_text())[1]
               if f"{d.model.upper()}_W{generate_layout.fmt(d.width)}_L{generate_layout.fmt(d.length)}" == REWIRE_UNIT]
    if len(devices) != 1:
        raise LvsError(f"no device drawn from unit cell {REWIRE_UNIT}; the rewire control needs exactly one")
    terminals = devices[0].nets
    merged = len({terminals[0], terminals[2], terminals[3]}) - 1
    predictions = {
        "cut_supply_pin": {"status": "mismatch", "devices": base["devices"],
                           "anchored": without(base["anchored"], CUT_PIN), "rejected": without(base["rejected"], CUT_PIN),
                           "pin_count_error": True, "pin_pairs": unpaired},
        "rename_supply_pin": {"status": "mismatch", "devices": base["devices"], "nets": base["nets"],
                              "anchored": without(base["anchored"], CUT_PIN), "rejected": without(base["rejected"], CUT_PIN),
                              "pin_count_error": base["pin_count_error"], "pin_pairs": unpaired},
        "rewire_device": {"status": "mismatch", "devices": base["devices"], "nets": base["nets"] - merged, "anchored": base["anchored"],
                          "pin_count_error": base["pin_count_error"]},
    }
    results = []
    with tempfile.TemporaryDirectory() as temp:
        scratch = Path(temp)
        for name, edit, what in CONTROLS:
            import klayout.db as db  # noqa: PLC0415

            layout = db.Layout()
            layout.read(str(STREAM))
            edit(layout)
            stream = scratch / f"{name}.gds"
            layout.write(str(stream))
            request = scratch / f"{name}.json"
            request.write_bytes((json.dumps(canonical_request(str(stream), str(REFERENCE)), indent=2) + "\n").encode())
            report = klt_lvs(request, scratch / f"{name}.report.json", klt)
            seen = observed(report)
            if name == "rename_supply_pin":
                # A renamed pad still carries a pin: one more than the cut pad's compare counted.
                predictions[name]["pins"] = results[0]["observed"]["pins"] + 1
            results.append({
                "control": name,
                "what": what,
                "predicted": predictions[name],
                "observed": seen,
                "detected": all(seen[key] == value for key, value in predictions[name].items()),
            })
    return results


def summarize(report: dict) -> str:
    counts = report["counts"]
    return (f"status: {report['status']}; devices matched {counts['devices']['matched']} of {counts['devices']['layout']}, "
            f"nets {counts['nets']['matched']} of {counts['nets']['layout']}, pins {counts['pins']['layout']}; "
            f"{report['mismatch_count']} mismatches")


def regenerate(fresh: dict[Path, bytes]) -> int:
    for path, content in fresh.items():
        path.write_bytes(content)
        print(f"wrote {path}")
    try:
        report = klt_lvs(REQUEST, REPORT)
    except LvsError as exc:
        print(exc, file=sys.stderr)
        return EXIT_FAILED
    except DeckDrift as exc:
        print(exc, file=sys.stderr)
        return EXIT_DRIFT
    problems = binding_problems(report, file_sha256(STREAM), file_sha256(REFERENCE))
    if problems:
        print(f"{REPORT}: " + "; ".join(problems), file=sys.stderr)
        return EXIT_DRIFT
    print(f"wrote {REPORT}")
    print(summarize(report))
    return EXIT_OK


def check(fresh: dict[Path, bytes], rerun: bool) -> int:
    for path, content in fresh.items():
        if not path.is_file():
            print(f"{path}: missing (run python3 layout/lvs/run_lvs.py)", file=sys.stderr)
            return EXIT_MISSING
        if path.read_bytes() != content:
            print(f"{path}: differs from a fresh generation by layout/lvs/run_lvs.py; regenerate it", file=sys.stderr)
            return EXIT_DRIFT
    if not REPORT.is_file():
        print(f"{REPORT}: missing (run python3 layout/lvs/run_lvs.py)", file=sys.stderr)
        return EXIT_MISSING
    try:
        held = klt_check(REPORT)
    except LvsError as exc:
        print(exc, file=sys.stderr)
        return EXIT_FAILED
    if held.get("status") != "match":
        print(f"{REPORT}: klt lvs --check reports {held.get('status')}:", file=sys.stderr)
        for entry in held.get("checks") or []:
            if not entry.get("match", True):
                print(f"  {entry.get('field')}: expected {entry.get('expected')}, found {entry.get('actual')}", file=sys.stderr)
        return EXIT_DRIFT
    committed = load_report(REPORT)
    problems = binding_problems(committed, file_sha256(STREAM), file_sha256(REFERENCE))
    if problems:
        print(f"{REPORT}: " + "; ".join(problems), file=sys.stderr)
        return EXIT_DRIFT
    if rerun:
        with tempfile.TemporaryDirectory() as temp:
            try:
                again = klt_lvs(REQUEST, Path(temp) / "report.json")
            except LvsError as exc:
                print(exc, file=sys.stderr)
                return EXIT_FAILED
            except DeckDrift as exc:
                print(exc, file=sys.stderr)
                return EXIT_DRIFT
        differing = sorted(key for key in set(again) | set(committed) if again.get(key) != committed.get(key))
        if differing:
            print(f"{REPORT}: a fresh compare differs from the committed report in {', '.join(differing)}", file=sys.stderr)
            return EXIT_DRIFT
    print(f"{REPORT}: current{' and reproduced' if rerun else ''}; {summarize(committed)}")
    return check_cells(rerun)


def controls() -> int:
    try:
        results = run_controls()
    except LvsError as exc:
        print(exc, file=sys.stderr)
        return EXIT_FAILED
    except DeckDrift as exc:
        print(exc, file=sys.stderr)
        return EXIT_DRIFT
    for row in results:
        print(f"{row['control']} ({row['what']}): {'detected' if row['detected'] else 'NOT DETECTED'}; "
              f"predicted {json.dumps(row['predicted'], sort_keys=True)}; "
              f"observed {json.dumps(row['observed'], sort_keys=True)}")
    return EXIT_OK if all(row["detected"] for row in results) else EXIT_FAILED


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true",
                        help="compare the committed request and references with fresh ones, run klt lvs --check on the "
                             "whole-stream and cell reports and verify the cell evidence is bound; exit 3 on drift")
    parser.add_argument("--rerun", action="store_true",
                        help="with --check: also re-run the whole-stream compare and the compares of the smallest and "
                             "largest subcircuit cell, and require the committed reports to reproduce")
    parser.add_argument("--cells", action="store_true",
                        help="compare every subcircuit cell below the top and rewrite cells.spice, cells.json and the "
                             "full reports of the smallest and largest cell")
    parser.add_argument("--controls", action="store_true",
                        help="run the negative controls on scratch copies instead")
    args = parser.parse_args(argv)
    if args.rerun and not args.check:
        parser.error("--rerun requires --check")
    if args.cells and (args.check or args.rerun or args.controls):
        parser.error("--cells cannot be combined with --check, --rerun or --controls")
    try:
        toolchain_pin.require_pinned()
    except (toolchain_pin.PinsError, toolchain_pin.ToolchainDrift) as exc:
        print(exc, file=sys.stderr)
        return EXIT_DRIFT
    if args.controls:
        return controls()
    if args.cells:
        return write_cells()
    try:
        fresh = fresh_files()
    except generate_layout.DesignError as exc:
        print(exc, file=sys.stderr)
        return EXIT_FAILED
    return check(fresh, args.rerun) if args.check else regenerate(fresh)


if __name__ == "__main__":
    sys.exit(main())
