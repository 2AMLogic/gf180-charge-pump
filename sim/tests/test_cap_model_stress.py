"""The capacitor-model producer states capacitor voltages and emits no verdict (issue #62).

``20261125-020745.md`` compared twice the maximum supply, the absolute excursion of a pumped
plate to ground, with the PDK's plate-to-plate rating and disqualified the 1.5 fF/um2 MIM
option on that comparison. These tests fail if that shortcut returns: the producer must quote
each rating from the pinned header with the file and line it read, state the pumped-plate
excursion and the reservoir as ranges that are compared with nothing, and leave the voltage
actually switched across a capacitor to the device-stress bench.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import io
import re
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

SIM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM))

from harness import pdk  # noqa: E402
from harness.simgate import requires_sim  # noqa: E402

from tests.support import load  # noqa: E402
from tests.test_markdown_tables import split_cells  # noqa: E402

EXTRACT = SIM / "cap-model" / "extract.py"
SUPERSEDED = "20261125-020745.md"
MODEL = "libs.tech/ngspice/sm141064.ngspice"
#: The pinned header's MIM entries, on lines other than its 89 and 90 so a record passes only
#: by naming the line it read. The 2 fF/um2 entry is not an option the producer measures.
HEADER = (
    "*      device            description\n"
    "*      cap_mim_2f0fF       Subcircuit Model for 2fF/um2 MIM      -usable for Volt <=6V across capacitor\n"
    "*\n"
    "*      cap_mim_1f5fF       Subcircuit Model for 1.5fF/um2 MIM (*)-usable for Volt <=6V across capacitor\n"
    ".lib mimcap_typical\n"
    "*\n"
    "*      cap_mim_1f0fF       Subcircuit Model for 1.0fF/um2 MIM (*)-usable for Volt <=20V across capacitor\n"
    ".endl\n"
)
#: option -> (line of its header entry, plate-to-plate rating in volts)
OPTIONS = {"1f0": (7, "20"), "1f5": (4, "6")}
QUOTED = re.compile(r"`(?P<source>\S+):(?P<line>\d+)`: `(?P<quote>[^`]+)`")
VERDICT = re.compile(r"\bOK\b|DISQUALIFIED")
#: Any rendering of twice the maximum supply (7.26 V, rounded to 7.3 V, or as 2xVIN).
BOUND = re.compile(r"\b7\.(26|3)\b|2[x×]VIN")


def fake_pdk(folder: Path, header: str = HEADER) -> pdk.Pdk:
    root = folder / "gf180mcuD"
    (root / MODEL).parent.mkdir(parents=True)
    (root / MODEL).write_text(header)
    (root / "SOURCES").write_text("open_pdks test\n")
    return pdk.Pdk(
        name="gf180",
        path=root,
        variant="gf180mcuD",
        source="test",
        model_lib_rel=MODEL,
        design_include_rel="libs.tech/ngspice/design.ngspice",
    )


def fake_measure(p, dev, bias):
    """1 fF/um2 of area and 0.33 fF/um of perimeter for a MIM plate; 2 fF/um2 for the MOS cap."""
    size = re.search(r"cap_mim_\S+ c_length=(\d+)u c_width=(\d+)u", dev)
    if not size:
        return 2e-13
    length, width = (float(side) for side in size.groups())
    return 1e-15 * length * width + 0.33e-15 * 2 * (length + width)


def rendered(fake: pdk.Pdk, records: Path | None = None, *argv: str) -> str:
    """The producer's stdout for ``argv`` on ``fake``: no simulator, and ``--write`` lands in ``records``."""
    extract = load("cap_model_extract", EXTRACT)
    frozen = types.SimpleNamespace(
        datetime=types.SimpleNamespace(
            now=lambda tz: dt.datetime(2026, 12, 7, 19, 30, tzinfo=tz)
        ),
        timezone=dt.timezone,
    )
    out = io.StringIO()
    with (
        patch.object(extract.pdkmod, "find_pdk", return_value=fake),
        patch.object(extract, "measure", fake_measure),
        patch.object(extract, "ngspice_version", lambda: "ngspice-test"),
        patch.object(extract, "SIM", records or SIM),
        patch.object(extract, "dt", frozen),
        patch.object(sys, "argv", ["extract.py", *argv]),
        contextlib.redirect_stdout(out),
    ):
        extract.main()
    return out.getvalue()


def option_rows(text: str) -> list[tuple[str, list[str]]]:
    """``(device, cells)`` for the four-cell density row and the three-cell node-voltage row of each MIM option."""
    return [
        (cells[0].removeprefix("MIM "), cells)
        for cells in map(split_cells, text.splitlines())
        if cells and cells[0].startswith(("MIM cap_mim_", "cap_mim_"))
    ]


def rows_for(text: str, option: str) -> tuple[list[str], list[str]]:
    """The density row and the node-voltage row of ``option``."""
    device = f"cap_mim_{option}_m2m3_noshield"
    rows = []
    for width in (4, 3):
        (cells,) = [
            cells
            for name, cells in option_rows(text)
            if name.startswith(device) and len(cells) == width
        ] or [None]
        if cells is None:
            raise AssertionError(f"no {width}-cell table row for {device}:\n{text}")
        rows.append(cells)
    return rows


def densities(cell: str) -> list[float]:
    return [float(value) for value in re.findall(r"(\d+\.\d+) fF/um", cell)]


class StatedNotCompared(unittest.TestCase):
    """The record the producer renders, with no PDK or simulator: the guard that runs everywhere."""

    def test_flying_cap_voltage_constant_is_gone(self):
        self.assertNotIn("FLY_CAP_V", EXTRACT.read_text())

    def test_plate_rating_is_labelled_and_quoted_from_the_header_line_it_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            text = rendered(fake_pdk(Path(tmp)))
        for option, (line, volts) in OPTIONS.items():
            with self.subTest(option=option):
                rating = rows_for(text, option)[0][3]
                self.assertRegex(
                    rating, rf"^<= {volts} V across the capacitor, plate to plate"
                )
                quoted = QUOTED.search(rating)
                self.assertIsNotNone(quoted, rating)
                self.assertEqual((quoted["source"], quoted["line"]), (MODEL, str(line)))
                self.assertEqual(
                    quoted["quote"], " ".join(HEADER.splitlines()[line - 1].split())
                )

    def test_node_excursions_are_ranges_compared_with_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            text = rendered(fake_pdk(Path(tmp)))
        for option in OPTIONS:
            with self.subTest(option=option):
                density, nodes = rows_for(text, option)
                _, pumped, reservoir = nodes
                for cell in (density[3], pumped, reservoir):
                    self.assertNotRegex(cell, VERDICT)
                for cell in (pumped, reservoir):
                    self.assertIn("not compared to (a)", cell)
                    self.assertNotIn("<=", cell)
                self.assertIn("to ground", pumped)
                self.assertRegex(pumped, r"\d+(\.\d+)? V to \d+(\.\d+)? V")
                self.assertIn("VOUT to ground", reservoir)

    def test_pumped_plate_bound_appears_only_as_an_uncompared_node_voltage(self):
        with tempfile.TemporaryDirectory() as tmp:
            text = rendered(fake_pdk(Path(tmp)))
        bound = [line for line in text.splitlines() if BOUND.search(line)]
        self.assertEqual(len(bound), len(OPTIONS))
        for line in bound:
            self.assertIn("to ground", line)
            self.assertIn("not compared to (a)", line)

    def test_switched_stress_is_left_to_the_bench_and_no_verdict_is_emitted(self):
        with tempfile.TemporaryDirectory() as tmp:
            text = rendered(fake_pdk(Path(tmp)))
        self.assertIn("to be measured in the device-stress bench", text)
        self.assertNotRegex(text, r"\bOK\b")
        self.assertEqual(text.count("DISQUALIFIED"), 1)

    def test_superseded_record_is_linked_with_the_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            text = rendered(fake_pdk(Path(tmp)))
        (supersedes,) = [
            line for line in text.splitlines() if line.startswith("Supersedes ")
        ]
        self.assertIn(f"[`{SUPERSEDED}`]({SUPERSEDED})", supersedes)
        self.assertRegex(
            supersedes, r"twice the maximum supply.*DISQUALIFIED.*across the capacitor"
        )

    def test_densities_are_still_extracted(self):
        with tempfile.TemporaryDirectory() as tmp:
            text = rendered(fake_pdk(Path(tmp)))
        self.assertIn(
            "| MIM cap_mim_1f0_m2m3_noshield (1 fF/um2 option) | 1.0000 fF/um2 area, "
            "0.330 fF/um perimeter | ac 1 kHz, 20x20 and 40x40 um, solved for area+perimeter |",
            text,
        )
        self.assertIn(
            "| MIM cap_mim_1f5_m2m3_noshield (1.5 fF/um2 option) | 1.0000 fF/um2 area | same method |",
            text,
        )
        self.assertIn(
            "| MOS cap cap_nmos_06v0, 10x10 um, terminal-1 bias 3.3 V | 2.0000 fF/um2 |",
            text,
        )

    def test_write_appends_a_new_record_and_refuses_to_overwrite_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = fake_pdk(Path(tmp))
            record = Path(rendered(fake, Path(tmp), "--write").strip())
            self.assertEqual(record.parent, Path(tmp) / "cap-model" / "records")
            self.assertEqual(record.name, "20261207-193000.md")
            self.assertEqual(record.read_text().strip(), rendered(fake).strip())
            with self.assertRaises(FileExistsError):
                rendered(fake, Path(tmp), "--write")
            self.assertEqual(record.read_text().strip(), rendered(fake).strip())


class PinnedExtraction(unittest.TestCase):
    """The real producer on the pinned PDK: it quotes the header it read and keeps the densities."""

    @requires_sim()
    def test_record_quotes_the_pinned_header_and_keeps_the_superseded_densities(self):
        text = subprocess.check_output([sys.executable, EXTRACT], text=True)
        header = (
            (pdk.find_pdk(SIM).path / MODEL)
            .read_text(encoding="utf-8", errors="replace")
            .splitlines()
        )
        superseded = (SIM / "cap-model" / "records" / SUPERSEDED).read_text()
        for option, (line, volts) in OPTIONS.items():
            with self.subTest(option=option):
                density, nodes = rows_for(text, option)
                quoted = QUOTED.search(density[3])
                self.assertIsNotNone(quoted, density[3])
                self.assertEqual(quoted["source"], MODEL)
                self.assertEqual(
                    quoted["quote"], " ".join(header[int(quoted["line"]) - 1].split())
                )
                self.assertIn(
                    f"usable for Volt <={volts}V across capacitor", quoted["quote"]
                )
                for cell in (density[3], *nodes[1:]):
                    self.assertNotRegex(cell, VERDICT)
                (was,) = [
                    cells
                    for name, cells in option_rows(superseded)
                    if name.startswith(f"cap_mim_{option}_") and len(cells) == 4
                ]
                self.assertEqual((density[0], density[2]), (was[0], was[2]))
                self.assertEqual(len(densities(density[1])), len(densities(was[1])))
                for now, before in zip(densities(density[1]), densities(was[1])):
                    self.assertAlmostEqual(now, before, places=3)


if __name__ == "__main__":
    unittest.main()
