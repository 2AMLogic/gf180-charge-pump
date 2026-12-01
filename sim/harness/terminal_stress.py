"""The terminal-stress inventory shared by the screen experiments (block-specific; extends, does not fork, the core).

``active-regulation`` and ``topology-compare`` both account every node against
its device's rated Vds/Vgs/Vdb. This module is the one implementation of the
hierarchical device-terminal inventory and the terminal-pair screen both used
to carry. :func:`inventory` resolves the primitive terminals ngspice actually
simulates through nested ``.subckt`` calls, :func:`extrema_pairs` derives the
node pairs whose signed extrema a deck reports, and :class:`TerminalPairs`
names, saves and prints them and reads their extrema back. Each screen keeps
its own scoring of those extrema: the active-regulation grouping and the
topology-compare S6 bounds.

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
