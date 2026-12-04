"""The terminal-stress inventory shared by the screen experiments (block-specific; extends, does not fork, the core).

``active-regulation`` and ``topology-compare`` both account every node against
its device's rated Vds/Vgs/Vdb. This module is the one implementation of the
hierarchical device-terminal inventory and the terminal-pair screen both used
to carry. :func:`inventory` resolves the primitive terminals ngspice actually
simulates through nested ``.subckt`` calls, :func:`extrema_pairs` derives the
node pairs whose signed extrema a deck reports, and :class:`TerminalPairs`
names, saves and prints them and reads their extrema back.
:func:`score_stress` is the one scoring of those extrema (per-family peaks and
exceedances against the proposed S6 bounds); each screen passes the bounds it
scores and keeps its own result shape. :class:`TerminalPairs` itself stays
free of scoring.

The walk is the union of the two it replaced: it skips ``*`` comments, stops
at ``.control`` and refuses a subcircuit defined twice. The PNP emitter-base
polarities screened are a required argument, because the two copies disagreed
and neither said which was intended: the committed active-regulation records
carry the forward emitter-base pair alone, the topology comparison both
polarities against the S6 reverse bound.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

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
#: Proposed 5 V S6 screens (spec/0001-target-spec.md §4). A positive PNP reverse allowance is open.
MOS_MIM_PNP_BOUNDS = {"03v3": 3.63, "06v0": 6.0, "forward": 0.30, "mim": 6.0, "pnp_reverse": 0.0}
POLY_BOUNDS_V = {"ppolyf_u_1k": 3.63, "ppolyf_u_1k_6p0": 6.0}
# An ordinary well uses the reverse limit of its device's voltage class.
WELL_CLASS = {"pfet_03v3": "03v3", "pfet_06v0": "06v0", "pnp_05p00x05p00": "03v3"}
S6 = {**MOS_MIM_PNP_BOUNDS, **POLY_BOUNDS_V,
      **{model + "_well": MOS_MIM_PNP_BOUNDS[family] for model, family in WELL_CLASS.items()}}
FORWARD_METRICS = ("db_forward", "sb_forward")


def inventory(*texts, resistors=None):
    """Resolve every hierarchical primitive terminal that ngspice simulates.

    ``texts`` are netlist fragments read in order as one deck. Only ``x``
    instances are walked: ``*`` comments are skipped and the rest of a
    fragment is ignored from its ``.control`` line. A subcircuit defined
    twice, a call with fewer or more nets than its definition's ports and a
    device that is neither a GF180D MOSFET, MIM, PNP nor poly resistor raise
    ``ValueError`` naming it. Returns ``(mos, caps, bipolar)``: the MOSFET
    instances as ``name -> (model, nets)``, the MIM and PNP instances as
    ``name -> nets``, with hierarchical names and nets resolved to the top
    level. If supplied, populate ``resistors`` with model and all three nets.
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
            elif model in POLY_BOUNDS_V:
                if len(actual) != 3:
                    raise ValueError(f"Expected two resistor ends and a substrate on {instance}")
                if resistors is not None:
                    resistors[instance] = (model, actual)
            else:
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


def well_junctions(devices, bipolar):
    """Ordinary PMOS wells share the grounded P-substrate in this bench.
    The vertical PNP explicitly exposes its substrate collector and N-well base.
    """
    for instance, (model, nets) in devices.items():
        if model.startswith("pfet"):
            yield instance, model, nets[3], "0"
    for instance, (collector, base, _) in bipolar.items():
        yield instance, "pnp_05p00x05p00", base, collector


@dataclass(frozen=True)
class TerminalPairs:
    """The terminal pairs of one deck and how a run reports their extrema."""

    devices: dict
    caps: dict
    bipolar: dict
    pairs: tuple
    resistors: dict

    @classmethod
    def of(cls, *texts, reverse_pnp, measure_poly=False, measure_wells=False):
        """Inventory ``texts`` (see :func:`inventory`) and derive their pairs."""
        resistors = {}
        devices, caps, bipolar = inventory(*texts, resistors=resistors)
        pairs = extrema_pairs(devices, caps, bipolar, reverse_pnp=reverse_pnp)
        if measure_poly:
            ends = {(end, sub) for _, (a, b, sub) in resistors.values() for end in (a, b) if end != sub}
            # Append new measurements to keep historical pair indices stable.
            pairs += tuple(sorted(ends.difference(pairs)))
        if measure_wells:
            wells = {(well, sub) for _, _, well, sub in well_junctions(devices, bipolar) if well != sub}
            pairs += tuple(sorted(wells.difference(pairs)))
        return cls(devices, caps, bipolar, pairs, resistors)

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


def mos_peaks(model, label, lo, hi):
    """Gate and DS limits are magnitudes. Diffusion/body limits are directional."""
    if label in ("db", "sb"):
        reverse, forward = (-lo, hi) if model.startswith("p") else (hi, -lo)
        return {label: reverse, label + "_forward": forward}
    return {label: max(abs(lo), abs(hi))}


def nonnegative_mos_peaks(groups):
    # Select the closest approach to conduction before clamping. This keeps a
    # zero-bias witness ahead of devices that stayed strictly reverse biased.
    return {family: {metric: [max(0.0, peak), instance] for metric, (peak, instance) in group.items()}
            for family, group in groups.items()}


def score_stress(pairs, result, bounds, *, sort_devices=True, families=(), dc_rails=None, refinement_margin_v=None):
    """Remove the printed extrema from ``result`` and score them against ``bounds``.

    ``bounds`` uses the :data:`S6` keys; a metric whose key is absent is
    grouped but not scored, so ``{"pnp_reverse": v}`` scores the reverse PNP
    emitter-base junction alone. ``sort_devices`` walks the instances by name
    (the tie-break among exactly equal peaks) rather than in netlist order, and
    ``families`` names the MOS families (``03v3``/``06v0``) present in the
    result even when no instance has them. Returns ``mos_v`` (family -> metric
    -> ``[peak, instance]``), the ``(value, instance)`` tuples ``max_mim_v``,
    ``max_pnp_eb_v`` and ``max_pnp_be_v``, and the ``exceedances`` list.
    """
    extrema = pairs.extrema(result)

    def span(a, b):
        return (0.0, 0.0) if a == b else extrema[a, b]

    groups, exceedances = {family: {} for family in families}, []
    pending = []
    margin = Decimal(str(refinement_margin_v)) if refinement_margin_v is not None else None

    def check(instance, model, metric, value, bound, node_a, node_b):
        if bound is None:
            return
        fixed = node_a == node_b or (dc_rails and node_a in dc_rails and node_b in dc_rails)
        finding = {"instance": instance, "model": model, "metric": metric,
                   "value_v": value, "bound_v": bound}
        if value > bound:
            exceedances.append(finding)
        if not fixed and margin is not None:
            limit = Decimal(str(bound))
            excess = Decimal(str(value)) - limit
            # A coarser timestep can miss a peak. Above a positive rating
            # only crossings within the deck's default voltage tolerance are unresolved.
            resolution = Decimal("1e-6") + Decimal("1e-3") * limit
            upper = margin if bound == 0 else resolution
            if -margin <= excess <= upper:
                pending.append(finding)

    devices = sorted(pairs.devices.items()) if sort_devices else pairs.devices.items()
    for instance, (model, nets) in devices:
        family = model[5:]
        group = groups.setdefault(family, {})
        for label, a, b in TERMINALS:
            lo, hi = span(nets[a], nets[b])
            for metric, value in mos_peaks(model, label, lo, hi).items():
                if metric not in group or value > group[metric][0]:
                    group[metric] = [value, instance]
                bound = bounds.get("forward" if metric in FORWARD_METRICS else family)
                check(instance, model, metric, max(0.0, value), bound, nets[a], nets[b])
    mims = {name: max(abs(x) for x in span(*nets)) for name, nets in pairs.caps.items()}
    pnps = {name: (span(nets[2], nets[1])[1], span(nets[1], nets[2])[1])
            for name, nets in pairs.bipolar.items()}
    max_mim = max(((v, k) for k, v in mims.items()), default=(None, None))
    max_pnp = max(((v[0], k) for k, v in pnps.items()), default=(None, None))
    max_pnp_rev = max(((v[1], k) for k, v in pnps.items()), default=(None, None))
    if "mim" in bounds:
        for name, value in mims.items():
            check(name, MIM_MODEL, "plate", value, bounds["mim"], *pairs.caps[name])
    if pnps and "pnp_reverse" in bounds:
        # The baseline reports the worst excursion. When refinement is enabled,
        # every instance matters because a fixed and a dynamic pair can grade differently.
        for name, (_, value) in pnps.items():
            if refinement_margin_v is not None or name == max_pnp_rev[1]:
                _, base, emitter = pairs.bipolar[name]
                check(name, "pnp_05p00x05p00", "eb_reverse", value, bounds["pnp_reverse"], base, emitter)

    def substrate_span(end, sub):
        if end == sub or (end, sub) in extrema:
            return span(end, sub)
        if (sub, end) in extrema:
            lo, hi = span(sub, end)
            return -hi, -lo
        # Older decks also recorded signed differences to the fixed DC supply.
        # Translating both extrema by a constant preserves their times and sign.
        if dc_rails and sub in dc_rails:
            if end in dc_rails:
                value = dc_rails[end] - dc_rails[sub]
                return value, value
            for rail, voltage in dc_rails.items():
                if (end, rail) in extrema:
                    offset = voltage - dc_rails[sub]
                    lo, hi = span(end, rail)
                    return lo + offset, hi + offset
        return None

    poly = {}
    for instance, (model, (a, b, sub)) in pairs.resistors.items():
        if model not in bounds:
            continue
        group = poly.setdefault(model, {"max_v": None, "at": None, "missing": []})
        for pin, end in enumerate((a, b), start=1):
            terminal = f"{instance}:{pin}"
            limits = substrate_span(end, sub)
            if limits is None:
                group["missing"].append(terminal)
                continue
            value = max(abs(v) for v in limits)
            if group["max_v"] is None or value > group["max_v"]:
                group.update(max_v=value, at=terminal)
            check(instance, model, f"t{pin}_sub", value, bounds[model], end, sub)
    scored = {"mos_v": nonnegative_mos_peaks(groups), "max_mim_v": max_mim, "max_pnp_eb_v": max_pnp,
              "max_pnp_be_v": max_pnp_rev, "exceedances": exceedances}
    if POLY_BOUNDS_V.keys() & bounds.keys():
        scored["poly_substrate"] = poly
    if any(model + "_well" in bounds for model in WELL_CLASS):
        wells = {}
        for instance, model, well, sub in well_junctions(pairs.devices, pairs.bipolar):
            if model + "_well" not in bounds:
                continue
            group = wells.setdefault(model, {"reverse": None, "forward": None, "missing": []})
            limits = substrate_span(well, sub)
            if limits is None:
                group["missing"].append(instance)
                continue
            lo, hi = limits
            for metric, value, bound in (("reverse", max(0.0, hi), bounds[model + "_well"]),
                                         ("forward", max(0.0, -lo), bounds["forward"])):
                if group[metric] is None or value > group[metric][0]:
                    group[metric] = [value, instance]
                check(instance, model, "well_" + metric, value, bound, well, sub)
        scored["well_substrate"] = wells
    if refinement_margin_v is not None:
        scored["unrefined_peaks"] = pending
    return scored
