"""Join wafer.space precheck marker databases by stage, rule, cell, and geometry."""

from __future__ import annotations

import argparse
import csv
import json
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

# The public zero-area step also names its report "density.klayout.lyrdb".
REPORTS = {
    "density": "07-klayout-density/reports/density.klayout.lyrdb",
    "zero_area": "09-klayout-zeroareapolygons/reports/density.klayout.lyrdb",
    "antenna": "11-klayout-antenna/reports/antenna.klayout.lyrdb",
    "magic_drc": "13-magic-drc/reports/drc.magic.lyrdb",
    "klayout_drc": "15-klayout-drc/reports/drc.klayout.lyrdb",
}


def read_markers(path: Path) -> Counter:
    items = ET.parse(path).findall("items/item")
    return Counter(
        (
            item.findtext("category").strip("'"),
            item.findtext("cell"),
            tuple(value.text for value in item.findall("values/value")),
        )
        for item in items
    )


def iter_marker_rows(die_run: Path, frame_run: Path):
    for stage, report in REPORTS.items():
        die = read_markers(die_run / report)
        frame = read_markers(frame_run / report)
        for rule, cell, values in sorted(die.keys() | frame.keys()):
            key = (rule, cell, values)
            yield [stage, rule, cell, die[key], frame[key], json.dumps(values)]


def write_marker_rows(rows, stream=None) -> None:
    writer = csv.writer(stream or sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(["stage", "rule", "cell", "with_pump", "frame_only", "values_um"])
    for row in rows:
        writer.writerow(row)


def compare(die_run: Path, frame_run: Path, stream=None) -> None:
    write_marker_rows(iter_marker_rows(die_run, frame_run), stream)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("die_run", type=Path, help="Composed die LibreLane run directory")
    parser.add_argument("frame_run", type=Path, help="Frame-only control run directory")
    args = parser.parse_args()
    compare(args.die_run, args.frame_run)


if __name__ == "__main__":
    main()
