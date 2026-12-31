"""The terminal-stress inventory shared by the screen experiments (block-specific; extends, does not fork, the core).

``active-regulation`` and ``topology-compare`` both account every node against
its device's rated Vds/Vgs/Vdb. This module is the one implementation of the
hierarchical device-terminal inventory and the terminal-pair screen both used
to carry. :func:`inventory` resolves the primitive terminals ngspice actually
simulates through nested ``.subckt`` calls, :func:`extrema_pairs` derives the
node pairs whose signed extrema a deck reports, and :class:`TerminalPairs`
names, saves and prints them and reads their extrema back.
:func:`score_stress` is the one scoring of those extrema (per-family peaks and
exceedances against the proposed S6 bounds, a per-label bound for a class
rated by terminal pair, and an optional well pass); each screen passes the
bounds it scores and keeps its own result shape. :func:`max_metric` reduces
the ``mos_v`` of scored records to a family's largest peak over the metrics
named, as both compare drivers summarise a record.
:class:`TerminalPairs` itself stays free of scoring.

The walk is the union of the two it replaced: it skips ``*`` comments, stops
at ``.control`` and refuses a subcircuit defined twice. The PNP emitter-base
polarities screened are a required argument, because the two copies disagreed
and neither said which was intended: the committed active-regulation records
carry the forward emitter-base pair alone, the topology comparison both
polarities against the S6 reverse bound.
"""

from __future__ import annotations

from dataclasses import dataclass

TERMINALS = (
    ("gs", 1, 2),
    ("gd", 1, 0),
    ("gb", 1, 3),
    ("ds", 0, 2),
    ("db", 0, 3),
    ("sb", 2, 3),
)
MOS_MODELS = ("nfet_03v3", "pfet_03v3", "nfet_06v0", "pfet_06v0", "nfet_10v0_asym", "pfet_10v0_asym")
MIM_MODEL = "cap_mim_2f0_m4m5_noshield"
#: Proposed bounds scored against (PR #6, spec/0001-target-spec.md @ 06ee017).
S6 = {"03v3": 3.63, "06v0": 6.0, "forward": 0.30, "mim": 6.0, "pnp_reverse": 3.63}
FORWARD_METRICS = ("db_forward", "sb_forward")


def inventory(*texts):
    """Resolve every hierarchical primitive terminal that ngspice simulates.

    ``texts`` are netlist fragments read in order as one deck. Only ``x``
    instances are walked: ``*`` comments are skipped and the rest of a
    fragment is ignored from its ``.control`` line. A subcircuit defined
    twice, a call with fewer or more nets than its definition's ports and a
    device that is neither a GF180D MOSFET, MIM, PNP nor poly resistor raise
    ``ValueError`` naming it. Returns ``(mos, caps, bipolar)``: the MOSFET
    instances as ``name -> (model, nets)``, the MIM and PNP instances as
    ``name -> nets``, with hierarchical names and nets resolved to the top
    level.
    """
    blocks, ports = {"": []}, {}
    current = ""
    for text in texts:
        for raw in text.lower().splitlines():
            tokens = raw.split()
            if not tokens or tokens[0].startswith("*"):
                continue
            if tokens[0] == ".control":
                break
            if tokens[0] == ".subckt":
                current = tokens[1]
                if current in blocks:
                    raise ValueError(f"Duplicate subcircuit {current}")
                ports[current] = tokens[2:tokens.index("params:") if "params:" in tokens else None]
                blocks[current] = []
            elif tokens[0] == ".ends":
                current = ""
            elif tokens[0].startswith("x"):
                end = next((i for i, word in enumerate(tokens) if "=" in word), len(tokens))
                blocks[current].append((tokens[0], tokens[end - 1], tokens[1:end - 1]))
    mos, caps, bipolar = {}, {}, {}

    def walk(block, prefix, mapping):
        for name, model, nets in blocks[block]:
            instance = prefix + name
            actual = [mapping.get(n, "0" if n == "0" else prefix + n) for n in nets]
            if model in blocks:
                if len(ports[model]) != len(actual):
                    raise ValueError(f"Port-count mismatch on {instance}")
                walk(model, instance + ".", dict(zip(ports[model], actual)))
            elif model in MOS_MODELS:
                mos[instance] = (model, actual)
            elif model.startswith("cap_mim_"):
                caps[instance] = actual
            elif model.startswith("pnp_"):
                bipolar[instance] = actual
            elif not model.startswith("ppolyf_"):
                raise ValueError(f"Unclassified device {model} on {instance}")

    walk("", "", {})
    return mos, caps, bipolar


def voltage(node):
    """The ngspice expression for a node's voltage; ground is the literal ``0``."""
    return "0" if node == "0" else "v(" + node + ")"


def extrema_pairs(devices, caps, bipolar, *, reverse_pnp):
    """The sorted node pairs whose signed extrema a deck reports.

    Every MOSFET contributes the six :data:`TERMINALS` differences, every MIM
    its plate differential and every PNP its forward emitter-base pair
    ``(emitter, base)``. ``reverse_pnp`` adds the base-emitter polarity, which
    the topology comparison scores against the S6 reverse bound; the committed
    active-regulation records screen the forward pair alone, so they pass
    ``False``. A pair between a node and itself is dropped.
    """
    pairs = set()
    for _, nets in devices.values():
        pairs.update((nets[a], nets[b]) for _, a, b in TERMINALS)
    pairs.update(tuple(nets) for nets in caps.values())
    pairs.update((nets[2], nets[1]) for nets in bipolar.values())
    if reverse_pnp:
        pairs.update((nets[1], nets[2]) for nets in bipolar.values())
    return tuple(sorted((a, b) for a, b in pairs if a != b))


@dataclass(frozen=True)
class TerminalPairs:
    """The terminal pairs of one deck and how a run reports their extrema."""

    devices: dict
    caps: dict
    bipolar: dict
    pairs: tuple

    @classmethod
    def of(cls, *texts, reverse_pnp):
        """Inventory ``texts`` (see :func:`inventory`) and derive their pairs."""
        devices, caps, bipolar = inventory(*texts)
        return cls(devices, caps, bipolar, extrema_pairs(devices, caps, bipolar, reverse_pnp=reverse_pnp))

    @property
    def keys(self):
        """The measurement keys a run of :attr:`lines` prints."""
        return {f"pair{i}_{op}" for i in range(len(self.pairs)) for op in ("min", "max")}

    @property
    def nodes(self):
        """Every non-ground node a pair names, sorted, for the deck's ``save`` line."""
        return sorted({n for pair in self.pairs for n in pair if n != "0"})

    @property
    def lines(self):
        """Control-block lines that print each pair's extrema once the transient has run."""
        lines = []
        for i, (a, b) in enumerate(self.pairs):
            lines.append(f"let delta_v = {voltage(a)} - {voltage(b)}")
            for op in ("min", "max"):
                lines += [f"let pair{i}_{op} = vec{op}(delta_v)", f"print pair{i}_{op}"]
        return lines

    def extrema(self, result):
        """Remove the printed extrema from parsed ``result``, keyed by pair as ``(min, max)``."""
        return {pair: tuple(result.pop(f"pair{i}_{op}") for op in ("min", "max"))
                for i, pair in enumerate(self.pairs)}


def score_stress(pairs, result, bounds, *, sort_devices=True, families=(), label_bounds=None, well_bounds=None,
                 all_instances=False):
    """Remove the printed extrema from ``result`` and score them against ``bounds``.

    ``bounds`` uses the :data:`S6` keys; a metric whose key is absent is
    grouped but not scored, so ``{"pnp_reverse": v}`` scores the reverse PNP
    emitter-base junction alone. ``sort_devices`` walks the instances by name
    (the tie-break among exactly equal peaks) rather than in netlist order, and
    ``families`` names the MOS families (``03v3``/``06v0``) present in the
    result even when no instance has them. ``label_bounds`` overrides the
    family bound per terminal label (``{family: {label: bound}}``), for a
    class rated by pair rather than by family. ``well_bounds`` (family ->
    bound) adds the well pass: the caller's ``pairs`` pair every raised body
    to ground, and each MOSFET with one is scored at that pair, reported as
    ``well_v`` (family -> ``[peak, instance]``) and exceedanced as
    ``well_reverse`` after the terminal pairs. Returns ``mos_v`` (family ->
    metric -> ``[peak, instance]``), the ``(value, instance)`` tuples
    ``max_mim_v``, ``max_pnp_eb_v`` and ``max_pnp_be_v``, and the
    ``exceedances`` list. Set ``all_instances`` to list every violating well and PNP for per-device comparison.
    """
    extrema = pairs.extrema(result)

    def span(a, b):
        return (0.0, 0.0) if a == b else extrema[a, b]

    per_label = label_bounds or {}
    groups, exceedances = {family: {} for family in families}, []
    devices = sorted(pairs.devices.items()) if sort_devices else pairs.devices.items()
    well = {}
    well_violations = []
    if well_bounds is not None:
        for instance, (model, nets) in devices:
            if nets[3] != "0":
                value = max(abs(x) for x in extrema[nets[3], "0"])
                family = model[5:]
                if all_instances and value > well_bounds[family]:
                    well_violations.append((family, (value, instance)))
                if family not in well or value > well[family][0]:
                    well[family] = [value, instance]
    for instance, (model, nets) in devices:
        family = model[5:]
        group = groups.setdefault(family, {})
        for label, a, b in TERMINALS:
            lo, hi = span(nets[a], nets[b])
            metrics = {label: max(abs(lo), abs(hi))}
            if label in ("db", "sb"):
                metrics[label + "_forward"] = hi if model.startswith("p") else -lo
            for metric, value in metrics.items():
                if metric not in group or value > group[metric][0]:
                    group[metric] = [value, instance]
                key = "forward" if metric in FORWARD_METRICS else family
                bound = per_label.get(key, {}).get(label, bounds.get(key))
                if bound is not None and value > bound:
                    exceedances.append({"instance": instance, "model": model, "metric": metric,
                                        "value_v": value, "bound_v": bound})
    if well_bounds is not None:
        for family, (value, instance) in (well_violations if all_instances else sorted(well.items())):
            if value > well_bounds[family]:
                exceedances.append({"instance": instance, "model": family, "metric": "well_reverse",
                                    "value_v": value, "bound_v": well_bounds[family]})
    mims = {name: max(abs(x) for x in span(*nets)) for name, nets in pairs.caps.items()}
    pnps = {name: (span(nets[2], nets[1])[1], span(nets[1], nets[2])[1])
            for name, nets in pairs.bipolar.items()}
    max_mim = max((v, k) for k, v in mims.items())
    max_pnp = max((v[0], k) for k, v in pnps.items())
    max_pnp_rev = max((v[1], k) for k, v in pnps.items())
    if "mim" in bounds:
        for name, value in mims.items():
            if value > bounds["mim"]:
                exceedances.append({"instance": name, "model": MIM_MODEL, "metric": "plate",
                                    "value_v": value, "bound_v": bounds["mim"]})
    if "pnp_reverse" in bounds:
        peaks = ((v[1], name) for name, v in pnps.items()) if all_instances else [max_pnp_rev]
        for value, name in peaks:
            if value > bounds["pnp_reverse"]:
                exceedances.append({"instance": name, "model": "pnp_05p00x05p00", "metric": "eb_reverse",
                                    "value_v": value, "bound_v": bounds["pnp_reverse"]})
    scored = {"mos_v": groups}
    if well_bounds is not None:
        scored["well_v"] = well
    scored.update(max_mim_v=max_mim, max_pnp_eb_v=max_pnp, max_pnp_be_v=max_pnp_rev, exceedances=exceedances)
    return scored


def max_metric(records, family, names):
    """The largest peak of ``family``'s ``names`` metrics over ``records``, or ``None`` when none has one.

    Each record's ``mos_v`` is what :func:`score_stress` returned: a record
    without the family, or without a metric, contributes nothing.
    """
    values = [row["mos_v"][family][name][0] for row in records
              for name in names if name in row["mos_v"].get(family, {})]
    return max(values) if values else None
