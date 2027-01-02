"""The opt-in ``generate_netlist_en_low_cut.py`` against the ``standby.py`` overlay it ports (#144, #152).

The two start from different parents (the overlay edits the #144 candidate, the generator the
design of record), so the comparison is between what each one changes, with the spelling
differences removed: the overlay has no ground pins, calls the input ``vin`` at the top level
and the driver rail ``drv``, and splits the gated rail through three 0 V probe sources.
"""

import contextlib
import io
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
ACTIVE = ROOT / "sim" / "active-regulation"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "design"))
import generate_netlist as generator  # noqa: E402
import generate_netlist_en_low_cut as option  # noqa: E402
from sim.tests.test_ngspice_screen import load_script  # noqa: E402

TOP_NETS = {"vin": "vdd", "drv": "vr", "bgref": "vbg", "bgdrv": "vbg", "bgsh": "vbg"}


def cards(text, rename=None):
    """Netlist cards without comments, with ground pins dropped and ``rename`` applied to net names."""
    return Counter(
        " ".join((rename or {}).get(t, t) for t in line.split() if t not in ("0", "vss"))
        for line in text.splitlines() if line.strip() and not line.startswith("*")
    )


def top_level(text):
    return text[text.index(".subckt charge_pump_core "):].split(".ends")[0]


def regulator_block(text):
    return text[text.index(".subckt ota "):text.index(".subckt charge_pump_core ")]


class Option(unittest.TestCase):
    def test_the_default_generator_and_committed_netlist_do_not_carry_the_cut(self):
        self.assertEqual(generator.netlist(), generator.NETLIST.read_text())
        self.assertNotIn("vbg", generator.netlist())
        self.assertIn("vbg", option.netlist())

    def test_command_line_never_writes_the_cut_over_a_committed_netlist(self):
        for argv in ([], ["--output", str(generator.NETLIST)], ["--output", str(generator.NETLIST_HV)]):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    option.main(argv)
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            path = str(Path(folder) / "cut.spice")
            self.assertEqual(option.main(["--output", path]), 0)
            self.assertEqual(Path(path).read_text(), option.netlist())
            self.assertEqual(option.main(["--output", path, "--check"]), 0)


class AgainstTheOverlay(unittest.TestCase):
    def setUp(self):
        self.standby = SimpleNamespace(**load_script(ACTIVE / "standby.py"))
        self.plain, self.cut = generator.netlist(), option.netlist()

    def test_regulator_edits_are_the_overlays(self):
        parent = self.standby.REGULATORS.read_text()
        overlay = cards(self.standby.apply(parent, self.standby.REGULATOR_EDITS)) - cards(parent)
        ours = cards(regulator_block(self.cut)) - cards(regulator_block(self.plain))
        # One intended difference: the design's shunt error amplifier is already powered from
        # the driver rail, so the generator does not route the gated rail to the shunt.
        overlay_shunt = Counter([".subckt regshunt vin vbg ref vout", "xerr fb ref gate vin vbg otan tail=.8"])
        our_shunt = Counter(["xerr fb ref gate vr vr otan tail=.8"])
        self.assertEqual(overlay - overlay_shunt, ours - our_shunt)
        self.assertEqual(overlay & overlay_shunt, overlay_shunt)
        self.assertEqual(ours & our_shunt, our_shunt)

    def test_added_devices_and_rewiring_are_the_overlays(self):
        probes = ("vbref ", "vbdrv ", "vbsh ")
        added = cards("\n".join(c for c in self.standby.ADDED if not c.startswith(probes)), TOP_NETS)
        ours = cards(top_level(self.cut)) - cards(top_level(self.plain))
        # The overlay's delayed-enable chain is named xosc; the design already has an xosc.
        added = Counter({card.replace("xosc en_n en_d", "xendel en_n en_d"): n for card, n in added.items()})
        rewired = Counter(["xref vdd vbg ref bandgap", "xdrv vdd vbg en en_n ref vr regdriver",
                           "xosc en_d vr cfa_clk cfb_clk oscillator"])
        mim = lambda counter: Counter(c for c in counter.elements() if not c.startswith("xcn "))
        self.assertEqual(mim(ours), mim(added) + rewired)
        self.assertIn(f"xcn en_n vss {generator._mim('40u', 2)}", self.cut.splitlines())
        overlay_circuit = [new for _, new in self.standby.CIRCUIT_EDITS]
        for card in rewired - Counter(["xosc en_d vr cfa_clk cfb_clk oscillator"]):
            self.assertIn(card, [" ".join(TOP_NETS.get(t, t) for t in c.split()) for c in overlay_circuit])
        # The overlay gates its inlined ring from en_d; the design passes en_d to the oscillator.
        self.assertTrue(any("en_d" in c and c.startswith("xnand2 ") for c in overlay_circuit))

    def test_generated_standby_deck_is_built_from_the_option(self):
        bench = SimpleNamespace(**load_script(ACTIVE / "standby_generated.py"))
        text, pairs, *_ = bench.deck(bench.SENTINEL_POINTS["nominal"], "/models")
        self.assertIn(self.cut, text)
        self.assertTrue(any("xhdr" in name for name in pairs.devices))

    def test_generated_bench_measures_and_parses_recovery_as_the_overlay_does(self):
        bench = SimpleNamespace(**load_script(ACTIVE / "standby_generated.py"))
        point = bench.SENTINEL_POINTS["nominal"]
        recovery = lambda lines: [line for line in lines if line.startswith("meas tran recovery_")]
        ours = recovery(bench.measurements(point)[2])
        self.assertEqual(len(ours), 16)
        self.assertEqual(ours, recovery(self.standby.measurements(point)[2]))
        _, pairs, required, optional = bench.deck(point, "/models")
        log = lambda end: "".join(f"{key} = {end if key == 'end_time' else 1.0}\n" for key in sorted(required))
        row = bench.parse(point, 0.2, pairs, required, optional, log(51e-6))
        self.assertIsNone(row["recovery_a"]["enter_s"])
        for output, message in (("", f"Incomplete {point.key()} generated standby transient: Missing"),
                                (log(40e-6), f"Incomplete {point.key()} transient, end_time 4e-05")):
            with self.assertRaises(ValueError) as caught:
                bench.parse(point, 0.2, pairs, required, optional, output)
            self.assertTrue(str(caught.exception).startswith(message), caught.exception)


if __name__ == "__main__":
    unittest.main()
