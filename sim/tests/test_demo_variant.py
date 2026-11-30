"""Keep the demo-variant report tied to its netlists, records, the spec record and the pinned shuttle floor (#86)."""

import contextlib
import io
import json
from pathlib import Path
import runpy
import struct
import sys
import tempfile
import unittest

SIM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM))

from harness import pdk  # noqa: E402

ACTIVE = SIM / "active-regulation"
REPORT = ACTIVE / "records" / "demo-variant.json"
SPEC = SIM.parent / "spec" / "run3-demo-variant.md"
PRODUCER = runpy.run_path(str(ACTIVE / "demo_variant.py"))
build_report = PRODUCER["build_report"]
verify_pdk = PRODUCER["verify_pdk"]
ROWS = ("S2", "S4", "S5", "S8")
OPTION_ORDER = ["on_die", "ext_reservoir", "ext_flying", "ext_both"]


# GDSII record kind -> data type code (0 none, 1 bit array, 2 int16, 3 int32, 5 real8, 6 ascii)
GDS_DATATYPE = {0x00: 2, 0x01: 2, 0x02: 6, 0x03: 5, 0x05: 2, 0x06: 6, 0x0D: 2, 0x0E: 2,
                0x0F: 3, 0x10: 3, 0x12: 6, 0x13: 2, 0x1A: 1, 0x21: 2, 0x30: 3, 0x31: 3}


def gds_record(kind, body=b""):
    return struct.pack(">HBB", len(body) + 4, kind, GDS_DATATYPE.get(kind, 0)) + body


def gds_real8(value):
    exponent, mantissa = 64, value
    while mantissa < 1 / 16:
        mantissa *= 16
        exponent -= 1
    while mantissa >= 1:
        mantissa /= 16
        exponent += 1
    return bytes([exponent]) + round(mantissa * (1 << 56)).to_bytes(7, "big")


def synthetic_gds(path, pathtype=2):
    """A child square at the origin, placed three ways under a top cell."""
    def xy(*pts):
        return gds_record(0x10, struct.pack(f">{len(pts)}i", *pts))

    header = gds_record(0x00, struct.pack(">H", 600)) + gds_record(0x01, b"\0" * 24)
    header += gds_record(0x02, b"LIB\0") + gds_record(0x03, gds_real8(0.001) + gds_real8(1e-9))
    child = gds_record(0x05, b"\0" * 24) + gds_record(0x06, b"CHILD\0")
    child += gds_record(0x08) + gds_record(0x0D, struct.pack(">i", 1)) + gds_record(0x0E, struct.pack(">i", 0))
    child += xy(0, 0, 1000, 0, 1000, 1000, 0, 1000, 0, 0) + gds_record(0x11) + gds_record(0x07)
    top = gds_record(0x05, b"\0" * 24) + gds_record(0x06, b"TOP\0")
    top += gds_record(0x0A) + gds_record(0x12, b"CHILD\0") + xy(0, 0) + gds_record(0x11)
    top += gds_record(0x0A) + gds_record(0x12, b"CHILD\0") + gds_record(0x1A, struct.pack(">H", 0x8000))
    top += gds_record(0x10, struct.pack(">2i", 5000, 0)) + gds_record(0x11)
    top += gds_record(0x0B) + gds_record(0x12, b"CHILD\0") + gds_record(0x13, struct.pack(">hh", 2, 2))
    top += gds_record(0x10, struct.pack(">6i", 0, 5000, 4000, 5000, 0, 11000)) + gds_record(0x11)
    top += gds_record(0x09) + gds_record(0x0D, struct.pack(">h", 1)) + gds_record(0x0E, struct.pack(">h", 0))
    top += gds_record(0x21, struct.pack(">h", pathtype)) + gds_record(0x0F, struct.pack(">i", 200))
    top += xy(-5000, -5000, -5000, -3000) + gds_record(0x11) + gds_record(0x07)
    path.write_bytes(header + child + top + gds_record(0x04))


def path_gds(path, pts, pathtype=None, ext=None, width=200):
    """A library whose top cell holds one PATH `width` dbu wide, for checking the reader's path box against KLayout."""
    lib = gds_record(0x00, struct.pack(">H", 600)) + gds_record(0x01, b"\0" * 24)
    lib += gds_record(0x02, b"LIB\0") + gds_record(0x03, gds_real8(0.001) + gds_real8(1e-9))
    lib += gds_record(0x05, b"\0" * 12) + gds_record(0x06, b"TOP\0")
    element = gds_record(0x09) + gds_record(0x0D, struct.pack(">h", 1)) + gds_record(0x0E, struct.pack(">h", 0))
    if pathtype is not None:
        element += gds_record(0x21, struct.pack(">h", pathtype))
    element += gds_record(0x0F, struct.pack(">i", width))
    if ext is not None:
        element += gds_record(0x30, struct.pack(">i", ext[0])) + gds_record(0x31, struct.pack(">i", ext[1]))
    element += gds_record(0x10, struct.pack(f">{2 * len(pts)}i", *(c for pt in pts for c in pt))) + gds_record(0x11)
    path.write_bytes(lib + element + gds_record(0x07) + gds_record(0x04))


class DemoVariant(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = build_report()
        cls.text = json.dumps(cls.report, indent=2, ensure_ascii=False) + "\n"
        cls.spec = SPEC.read_text()
        cls.options = {o["id"]: o for o in cls.report["options"]}

    def test_report_reproduces_committed_json_deterministically(self):
        self.assertEqual(REPORT.read_text(), self.text)
        self.assertEqual(self.text, json.dumps(build_report(), indent=2, ensure_ascii=False) + "\n")
        self.assertNotIn(str(SIM), self.text)

    def test_check_mode_accepts_committed_report_and_rejects_drift(self):
        main = PRODUCER["main"]
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["--check"]), 0)
        self.assertIn("matches", out.getvalue())
        with tempfile.TemporaryDirectory() as folder:
            stale = Path(folder) / "demo-variant.json"
            stale.write_text(self.text.replace('"issue": 86', '"issue": 87'))
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main(["--check", "--output", str(stale)]), 1)
            self.assertIn("stale", err.getvalue())
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["--output", str(stale)]), 0)
            self.assertEqual(stale.read_text(), self.text)

    def test_mim_inventory_comes_from_the_netlists(self):
        inventory = self.report["mim_inventory"]
        units = PRODUCER["mim_units"]()
        self.assertEqual({role: sum(c.values()) for role, c in units.items()},
                         {"flying": 112, "reservoir": 109, "timing": 3, "bandgap": 3,
                          "clock_rail_ldo": 17, "output_shunt": 2})
        self.assertEqual(dict(units["clock_rail_ldo"]), {20: 1, 40: 16})
        self.assertEqual(dict(units["bandgap"]), {26: 1, 40: 2})
        self.assertEqual(inventory["baseline"]["units"]["flying"], 112)
        self.assertEqual(inventory["baseline"]["units"]["reservoir"], 109)
        self.assertEqual(sum(inventory["baseline"]["units"][r] for r in ("timing", "bandgap", "clock_rail_ldo", "output_shunt")), 25)
        self.assertEqual(inventory["baseline"]["plates_mm2"], 0.386868)
        self.assertEqual(inventory["demo_scale_k"], 0.1)
        self.assertEqual(inventory["demo"]["units"],
                         {"flying": 12, "reservoir": 11, "timing": 3, "bandgap": 3,
                          "clock_rail_ldo": 3, "output_shunt": 2})
        self.assertEqual(inventory["demo"]["plates_mm2"], 0.047668)
        self.assertEqual(PRODUCER["scaled_instances"](),
                         {"clock_drivers": {"xtrue": 5, "xtrueout": 30, "xcomp2": 5, "xcompout": 30},
                          "pump_switches": {"xn1": 10, "xn2": 10, "xp1": 10, "xp2": 10},
                          "clock_rail_ldo": {"xpass": 40}, "output_shunt": {"xclamp": 40}})

    def test_coupon_bbox_is_read_from_the_committed_gds(self):
        dbu, top, bbox, cells = PRODUCER["gds_bbox"](ACTIVE / "records" / "capacitors.gds")
        self.assertEqual((dbu, top), (0.001, "ACTIVE_REG_CAP_ARRAY"))
        self.assertEqual([round((bbox[2] - bbox[0]) * dbu, 1), round((bbox[3] - bbox[1]) * dbu, 1)],
                         [804.4, 550.0])
        self.assertEqual(cells["ACTIVE_REG_CAP_ARRAY"], 246)
        self.assertEqual(self.report["basis"]["coupon_gds"]["bbox_um"], [804.4, 550.0])
        self.assertEqual(self.options["on_die"]["baseline_10ma"]["mim_coupon_mm2"], 0.44242)

    def test_gds_reader_handles_rotated_mirrored_and_array_references(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "synthetic.gds"
            synthetic_gds(path)
            dbu, top, bbox, cells = PRODUCER["gds_bbox"](path)
        self.assertEqual((top, cells), ("TOP", {"CHILD": 1, "TOP": 4}))
        # Same bbox KLayout (RBA Layout#read, top.bbox) reports for this file; the fixture is valid GDSII.
        self.assertEqual(bbox, (-5100, -5100, 6000, 9000))
        self.assertEqual(dbu, 0.001)

    def test_gds_reader_trims_flush_path_ends(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "synthetic.gds"
            synthetic_gds(path, pathtype=0)
            dbu, top, bbox, cells = PRODUCER["gds_bbox"](path)
        # Same bbox KLayout (RBA Layout#read, top.bbox) reports for this file: flush ends add no axial half-width.
        self.assertEqual(bbox, (-5100, -5000, 6000, 9000))
        self.assertEqual((dbu, top, cells), (0.001, "TOP", {"CHILD": 1, "TOP": 4}))

    def test_gds_reader_path_box_follows_pathtype(self):
        single = [(-5000, -5000), (-5000, -3000)]
        elbow = [(0, 0), (0, 2000), (3000, 2000)]
        back = [(3000, 2000), (0, 2000), (0, 0)]
        zigzag = [(0, 0), (1000, 0), (1000, 1000), (2000, 1000)]
        doubling = [(0, 0), (0, 2000), (0, 500)]
        diagonal = [(0, 0), (1000, 1000)]
        stair = [(0, 0), (1000, 1000), (3000, 1000)]
        peak = [(0, 0), (1000, 1000), (2000, 0)]
        hairpin = [(0, 0), (1000, 10), (0, 20)]
        peaks = [(0, 0), (1000, 1000), (2000, 0), (3000, 1000)]
        shallow = [(0, 0), (1000, 300)]
        horizontal = [(0, 0), (1000, 0)]
        dot = [(0, 0)]
        # The bbox KLayout 0.30.12 (RBA Layout#read, top.bbox) reports for each file, in database units.
        cases = [
            ("no PATHTYPE record reads as flush", {"pts": single}, (-5100, -5000, -4900, -3000)),
            ("flush", {"pts": single, "pathtype": 0}, (-5100, -5000, -4900, -3000)),
            ("round ends box like square ends", {"pts": single, "pathtype": 1}, (-5100, -5100, -4900, -2900)),
            ("square", {"pts": single, "pathtype": 2}, (-5100, -5100, -4900, -2900)),
            ("unsupported type reads as flush", {"pts": single, "pathtype": 3}, (-5100, -5000, -4900, -3000)),
            ("custom ends", {"pts": single, "pathtype": 4, "ext": (50, 100)}, (-5100, -5050, -4900, -2900)),
            ("custom ends, negative", {"pts": single, "pathtype": 4, "ext": (-50, -50)}, (-5100, -4950, -4900, -3050)),
            ("custom cut-back longer than the segment", {"pts": [(0, 0), (0, -19)], "pathtype": 4, "ext": (-100, 104)},
             (-100, -123, 100, -100)),
            ("custom cut-back inverting the segment", {"pts": [(5, 0), (-5, 0)], "pathtype": 4, "ext": (-19, 244)},
             (-249, -100, -14, 100)),
            ("flush elbow", {"pts": elbow, "pathtype": 0}, (-100, 0, 3000, 2100)),
            ("square elbow", {"pts": elbow, "pathtype": 2}, (-100, -100, 3100, 2100)),
            ("custom elbow", {"pts": elbow, "pathtype": 4, "ext": (50, 150)}, (-100, -50, 3150, 2100)),
            ("flush elbow, reversed", {"pts": back, "pathtype": 0}, (-100, 0, 3000, 2100)),
            ("square elbow, reversed", {"pts": back, "pathtype": 2}, (-100, -100, 3100, 2100)),
            ("flush zigzag", {"pts": zigzag, "pathtype": 0}, (0, -100, 2000, 1100)),
            ("square zigzag", {"pts": zigzag, "pathtype": 2}, (-100, -100, 2100, 1100)),
            ("flush path doubling back", {"pts": doubling, "pathtype": 0}, (-100, 0, 100, 2100)),
            ("square path doubling back", {"pts": doubling, "pathtype": 2}, (-100, -100, 100, 2100)),
            ("custom path doubling back", {"pts": doubling, "pathtype": 4, "ext": (50, 150)}, (-100, -50, 100, 2100)),
            ("flush path doubling back sideways", {"pts": [(0, 0), (2000, 0), (500, 0)], "pathtype": 0}, (0, -100, 2100, 100)),
            ("reversal join beside a flush end", {"pts": [(488, -2396), (541, -2396), (362, -2396)], "pathtype": 0},
             (362, -2496, 641, -2296)),
            ("zero-length end segment", {"pts": [(0, 0), (0, 1000), (0, 1000)], "pathtype": 2}, (-100, -100, 100, 1100)),
            ("zero-length start segment", {"pts": [(0, 0), (0, 0), (1000, 0)], "pathtype": 2}, (-100, -100, 1100, 100)),
            ("single point", {"pts": [(0, 0)], "pathtype": 2}, (-100, -100, 100, 100)),
            ("flush diagonal", {"pts": diagonal, "pathtype": 0}, (-71, -71, 1071, 1071)),
            ("round diagonal", {"pts": diagonal, "pathtype": 1}, (-142, -142, 1142, 1142)),
            ("square diagonal", {"pts": diagonal, "pathtype": 2}, (-142, -142, 1142, 1142)),
            ("custom diagonal, 35", {"pts": diagonal, "pathtype": 4, "ext": (35, 35)}, (-96, -96, 1096, 1096)),
            ("custom diagonal, 50", {"pts": diagonal, "pathtype": 4, "ext": (50, 50)}, (-106, -106, 1106, 1106)),
            ("custom diagonal, 150", {"pts": diagonal, "pathtype": 4, "ext": (150, 150)}, (-177, -177, 1177, 1177)),
            ("custom diagonal, 200", {"pts": diagonal, "pathtype": 4, "ext": (200, 200)}, (-212, -212, 1212, 1212)),
            ("custom diagonal, asymmetric", {"pts": diagonal, "pathtype": 4, "ext": (-100, 150)}, (0, 0, 1177, 1177)),
            ("custom diagonal, cut back", {"pts": diagonal, "pathtype": 4, "ext": (-150, -150)}, (35, 35, 965, 965)),
            ("flush diagonal then horizontal", {"pts": stair, "pathtype": 0}, (-71, -71, 3000, 1100)),
            ("square diagonal then horizontal", {"pts": stair, "pathtype": 2}, (-142, -142, 3100, 1100)),
            ("flush diagonal peak", {"pts": peak, "pathtype": 0}, (-71, -71, 2071, 1142)),
            ("square diagonal peak", {"pts": peak, "pathtype": 2}, (-142, -142, 2142, 1142)),
            ("flush diagonal cut-off corner", {"pts": [(0, 0), (1000, 1000), (1000, 0)], "pathtype": 0}, (-71, -71, 1100, 1142)),
            ("flush diagonal doubling back", {"pts": [(0, 0), (1000, 1000), (0, 0)], "pathtype": 0}, (-71, -71, 1142, 1142)),
            ("flush diagonal hairpin", {"pts": hairpin, "pathtype": 0}, (-1, -100, 1101, 120)),
            ("square diagonal hairpin", {"pts": hairpin, "pathtype": 2}, (-101, -101, 1101, 121)),
            ("flush acute join", {"pts": [(0, 0), (1000, 0), (500, 200)], "pathtype": 0}, (0, -100, 1130, 293)),
            ("flush short hairpin", {"pts": [(0, 0), (100, 0), (0, 10)], "pathtype": 0}, (-10, -100, 209, 110)),
            ("flush shallow diagonal", {"pts": shallow, "pathtype": 0}, (-29, -96, 1029, 396)),
            ("square shallow diagonal", {"pts": shallow, "pathtype": 2}, (-125, -125, 1125, 425)),
            ("flush steep diagonal", {"pts": [(y, x) for x, y in shallow], "pathtype": 0}, (-96, -29, 396, 1029)),
            ("flush zigzag of diagonals", {"pts": peaks, "pathtype": 0}, (-71, -142, 3071, 1142)),
            ("square zigzag of diagonals", {"pts": peaks, "pathtype": 2}, (-142, -142, 3142, 1142)),
            ("custom zigzag of diagonals", {"pts": peaks, "pathtype": 4, "ext": (-50, 150)}, (-36, -142, 3177, 1177)),
            ("flush diagonal with a collinear point", {"pts": [(0, 0), (500, 500), (1000, 1000)], "pathtype": 0}, (-71, -71, 1071, 1071)),
            ("odd width flush horizontal", {"pts": horizontal, "pathtype": 0, "width": 201}, (0, -101, 1000, 101)),
            ("odd width square horizontal", {"pts": horizontal, "pathtype": 2, "width": 201}, (-100, -101, 1100, 101)),
            ("odd width square elbow", {"pts": elbow, "pathtype": 2, "width": 201}, (-101, -100, 3100, 2101)),
            ("odd width flush diagonal", {"pts": diagonal, "pathtype": 0, "width": 201}, (-71, -71, 1071, 1071)),
            ("odd width round diagonal", {"pts": diagonal, "pathtype": 1, "width": 201}, (-142, -142, 1142, 1142)),
            ("odd width custom diagonal", {"pts": diagonal, "pathtype": 4, "ext": (49, 151), "width": 201},
             (-106, -106, 1178, 1178)),
            ("narrow odd width square", {"pts": [(0, 0), (10, 0)], "pathtype": 2, "width": 3}, (-1, -2, 11, 2)),
            ("unit width square", {"pts": [(0, 0), (10, 0)], "pathtype": 2, "width": 1}, (0, -1, 10, 1)),
            ("zero width diagonal", {"pts": diagonal, "pathtype": 2, "width": 0}, (0, 0, 1000, 1000)),
            ("single point, flush", {"pts": dot, "pathtype": 0}, (0, -100, 0, 100)),
            ("single point, no PATHTYPE record", {"pts": dot}, (0, -100, 0, 100)),
            ("single point, custom", {"pts": [(5, 7)], "pathtype": 4, "ext": (50, 150)}, (-45, -93, 155, 107)),
            ("single point, odd width", {"pts": dot, "pathtype": 0, "width": 201}, (0, -101, 0, 101)),
            ("repeated single point", {"pts": [(3, 4), (3, 4), (3, 4)], "pathtype": 0}, (3, -96, 3, 104)),
            ("repeated points along a diagonal", {"pts": [(0, 0), (0, 0), (1000, 1000), (1000, 1000)], "pathtype": 1},
             (-142, -142, 1142, 1142)),
        ]
        with tempfile.TemporaryDirectory() as folder:
            for name, fixture, expected in cases:
                with self.subTest(case=name):
                    path = Path(folder) / "path.gds"
                    path_gds(path, **fixture)
                    self.assertEqual(PRODUCER["gds_bbox"](path)[2], expected)

    def test_gds_reader_path_box_rounds_odd_widths_like_klayout(self):
        vertical = [(0, 0), (0, 2000)]
        # The bbox KLayout 0.30.12 (RBA Layout#read, top.bbox) reports for each file, in database units.
        # KLayout keeps a PATH in whole database units and rounds its half-width differently either
        # way: an odd width w reaches ceil(w/2) across each segment, on both sides at every centreline
        # coordinate, but its round and square ends extend by w / 2 truncated, so width 3 spans 4 dbu
        # across and reaches 1 dbu along, and a vertex where the path doubles back keeps the across
        # value (RBA::Path#polygon). A negative width keeps its sign on the end extension only. A
        # one-point PATH is a zero-length horizontal segment there: the end extensions run along x and
        # the width across y.
        cases = [
            ("width 1, flush", {"pts": vertical, "width": 1}, (-1, 0, 1, 2000)),
            ("width 1, flush explicit", {"pts": vertical, "pathtype": 0, "width": 1}, (-1, 0, 1, 2000)),
            ("width 1, round", {"pts": vertical, "pathtype": 1, "width": 1}, (-1, 0, 1, 2000)),
            ("width 1, square", {"pts": vertical, "pathtype": 2, "width": 1}, (-1, 0, 1, 2000)),
            ("width 1, custom", {"pts": vertical, "pathtype": 4, "ext": (50, 100), "width": 1}, (-1, -50, 1, 2100)),
            ("width 2, square", {"pts": vertical, "pathtype": 2, "width": 2}, (-1, -1, 1, 2001)),
            ("width 3, flush", {"pts": vertical, "width": 3}, (-2, 0, 2, 2000)),
            ("width 3, round", {"pts": vertical, "pathtype": 1, "width": 3}, (-2, -1, 2, 2001)),
            ("width 3, square", {"pts": vertical, "pathtype": 2, "width": 3}, (-2, -1, 2, 2001)),
            ("width 3, custom", {"pts": vertical, "pathtype": 4, "ext": (50, 100), "width": 3}, (-2, -50, 2, 2100)),
            ("width 200, square", {"pts": vertical, "pathtype": 2, "width": 200}, (-100, -100, 100, 2100)),
            ("width 201, flush", {"pts": vertical, "pathtype": 0, "width": 201}, (-101, 0, 101, 2000)),
            ("width 201, square", {"pts": vertical, "pathtype": 2, "width": 201}, (-101, -100, 101, 2100)),
            ("width 201, custom", {"pts": vertical, "pathtype": 4, "ext": (50, 100), "width": 201}, (-101, -50, 101, 2100)),
            ("width 999, square", {"pts": vertical, "pathtype": 2, "width": 999}, (-500, -499, 500, 2499)),
            ("width 2000, square", {"pts": vertical, "pathtype": 2, "width": 2000}, (-1000, -1000, 1000, 3000)),
            ("width 2001, flush", {"pts": vertical, "pathtype": 0, "width": 2001}, (-1001, 0, 1001, 2000)),
            ("width 2001, square", {"pts": vertical, "pathtype": 2, "width": 2001}, (-1001, -1000, 1001, 3000)),
            ("width 0, square", {"pts": vertical, "pathtype": 2, "width": 0}, (0, 0, 0, 2000)),
            ("width -3, square", {"pts": vertical, "pathtype": 2, "width": -3}, (-2, 1, 2, 1999)),
            ("width -200, square", {"pts": vertical, "pathtype": 2, "width": -200}, (-100, 100, 100, 1900)),
            ("horizontal, width 3, square", {"pts": [(0, 0), (2000, 0)], "pathtype": 2, "width": 3}, (-1, -2, 2001, 2)),
            ("horizontal, width 2001, square", {"pts": [(0, 0), (2000, 0)], "pathtype": 2, "width": 2001},
             (-1000, -1001, 3000, 1001)),
            ("width 3 on x = -1", {"pts": [(-1, 0), (-1, 2000)], "pathtype": 2, "width": 3}, (-3, -1, 1, 2001)),
            ("width 3 on x = 2001, flush", {"pts": [(2001, 0), (2001, 2000)], "pathtype": 0, "width": 3},
             (1999, 0, 2003, 2000)),
            ("width 3 on y = -5, round", {"pts": [(0, -5), (2000, -5)], "pathtype": 1, "width": 3}, (-1, -7, 2001, -3)),
            ("width 3 from y = -2001 to -1", {"pts": [(0, -2001), (0, -1)], "pathtype": 2, "width": 3},
             (-2, -2002, 2, 0)),
            ("width 7 from x = -5 to 5", {"pts": [(-5, 0), (5, 0)], "pathtype": 2, "width": 7}, (-8, -4, 8, 4)),
            ("width 3 elbow, flush", {"pts": [(0, 0), (0, 2000), (3000, 2000)], "pathtype": 0, "width": 3},
             (-2, 0, 3000, 2002)),
            ("width 3 elbow, square", {"pts": [(0, 0), (0, 2000), (3000, 2000)], "pathtype": 2, "width": 3},
             (-2, -1, 3001, 2002)),
            ("width 3 zigzag, square", {"pts": [(0, 0), (1000, 0), (1000, 1000), (2000, 1000)], "pathtype": 2, "width": 3},
             (-1, -2, 2001, 1002)),
            ("width 3 doubling back, flush", {"pts": [(0, 0), (0, 2000), (0, 500)], "pathtype": 0, "width": 3},
             (-2, 0, 2, 2002)),
            ("width 3 doubling back, square", {"pts": [(0, 0), (0, 2000), (0, 500)], "pathtype": 2, "width": 3},
             (-2, -1, 2, 2002)),
            ("width 201 doubling back sideways, square", {"pts": [(0, 0), (2000, 0), (500, 0)], "pathtype": 2, "width": 201},
             (-100, -101, 2101, 101)),
            ("width 3 reversal join beside a flush end",
             {"pts": [(488, -2396), (541, -2396), (362, -2396)], "pathtype": 2, "width": 3}, (361, -2398, 543, -2394)),
            ("width 3 zero-length end segment", {"pts": [(0, 0), (0, 1000), (0, 1000)], "pathtype": 2, "width": 3},
             (-2, -1, 2, 1001)),
            ("width 3 zero-length start segment", {"pts": [(0, 0), (0, 0), (1000, 0)], "pathtype": 2, "width": 3},
             (-1, -2, 1001, 2)),
            ("width 3 cut-back longer than the segment",
             {"pts": [(0, 0), (0, -19)], "pathtype": 4, "ext": (-100, 104), "width": 3}, (-2, -123, 2, -100)),
            ("width 201 cut-back inverting the segment",
             {"pts": [(5, 0), (-5, 0)], "pathtype": 4, "ext": (-19, 244), "width": 201}, (-249, -101, -14, 101)),
            ("single point, width 3, flush", {"pts": [(0, 0)], "pathtype": 0, "width": 3}, (0, -2, 0, 2)),
            ("single point, width 3, square", {"pts": [(0, 0)], "pathtype": 2, "width": 3}, (-1, -2, 1, 2)),
            ("single point, width 3, custom", {"pts": [(0, 0)], "pathtype": 4, "ext": (50, 100), "width": 3},
             (-50, -2, 100, 2)),
            ("single point, width 201, square", {"pts": [(0, 0)], "pathtype": 2, "width": 201}, (-100, -101, 100, 101)),
            ("single point, width 200, flush", {"pts": [(0, 0)], "pathtype": 0, "width": 200}, (0, -100, 0, 100)),
            ("single point, width 200, custom", {"pts": [(0, 0)], "pathtype": 4, "ext": (50, 100), "width": 200},
             (-50, -100, 100, 100)),
            ("single point at (5, -7), width 3, square", {"pts": [(5, -7)], "pathtype": 2, "width": 3}, (4, -9, 6, -5)),
            ("single point at (5, -7), width 3, cut back", {"pts": [(5, -7)], "pathtype": 4, "ext": (-50, -50), "width": 3},
             (-45, -9, 55, -5)),
        ]
        with tempfile.TemporaryDirectory() as folder:
            for name, fixture, expected in cases:
                with self.subTest(case=name):
                    path = Path(folder) / "path.gds"
                    path_gds(path, **fixture)
                    self.assertEqual(PRODUCER["gds_bbox"](path)[2], expected)

    def test_shuttle_floor_matches_the_pinned_slot_file(self):
        floor = self.report["shuttle_floor"]
        check = self.report["sources"]["check_size"]
        self.assertEqual([check[k] for k in ("USER_PROJECT_WIDTH", "USER_PROJECT_HEIGHT", "SEAL_RING_SIZE", "SAW_STREET_MINIMUM")],
                         [3880, 5070, 26, 60])
        self.assertEqual(floor["slots"]["0p5x0p5"]["die_um"], [1936.0, 2531.0])
        self.assertEqual(floor["slots"]["1x1"]["die_um"], [3932.0, 5122.0])
        self.assertEqual(floor["slots"]["0p5x1"]["die_um"], [1936.0, 5122.0])
        self.assertEqual(floor["slots"]["1x0p5"]["die_um"], [3932.0, 2531.0])
        self.assertEqual(floor["die_um"], self.report["sources"]["slot_0p5x0p5"]["DIE_AREA"][2:])
        self.assertEqual(floor["die_mm2"], 4.900016)
        self.assertEqual(floor["core_um"], [1052, 1647])
        self.assertEqual(floor["core_mm2"], 1.732644)
        self.assertEqual(floor["pad_frame"]["count"], 56)
        self.assertEqual(floor["pad_frame"]["by_type"],
                         {"analog": 4, "bidir": 38, "clk": 1, "dvdd": 3, "dvss": 3, "inputs": 4,
                          "rst_n": 1, "vdd": 1, "vss": 1})
        self.assertEqual(floor["pad_frame"]["cell_mm2"], 0.02625)
        self.assertEqual(floor["pad_frame"]["cells_mm2"], 1.47)
        self.assertEqual(floor["stack"]["forbidden"]["Via5"], [82, 0])
        self.assertEqual(floor["stack"]["forbidden"]["MetalTop"], [53, 0])
        self.assertEqual(floor["stack"]["required"], {"GUARD_RING_MK": [167, 5]})
        self.assertEqual(self.report["sources"]["pad_lef_um"]["gf180mcu_fd_io__cor"], [355.0, 355.0])
        self.assertEqual(self.report["sources"]["guard_ring"]["GR.6"]["um"], 16)
        self.assertEqual(self.report["sources"]["guard_ring"]["GR.2"]["um"], 10)

    def test_four_options_carry_pads_esd_and_every_row(self):
        self.assertEqual([o["id"] for o in self.report["options"]], OPTION_ORDER)
        delta = {"on_die": 0, "ext_reservoir": 2, "ext_flying": 4, "ext_both": 6}
        over_3v3 = {"on_die": [], "ext_reservoir": ["VOUT"],
                    "ext_flying": ["CA_TOP", "CB_TOP", "CA_CLK", "CB_CLK"],
                    "ext_both": ["VOUT", "CA_TOP", "CB_TOP", "CA_CLK", "CB_CLK"]}
        pads = self.report["pad_budget"]["per_option"]
        for oid, option in self.options.items():
            for scale in ("demo", "baseline_10ma"):
                entry = option[scale]
                with self.subTest(option=oid, scale=scale):
                    self.assertEqual(set(entry["rows"]), set(ROWS))
                    for row in entry["rows"].values():
                        self.assertIn("first-order", row["basis"])
                    self.assertEqual(entry["electrical_basis"], "first-order scaling / analytic estimate; not simulated")
                    nodes = entry["esd"]["nodes_over_3v3"]
                    self.assertEqual([n["node"] for n in nodes], over_3v3[oid])
                    self.assertTrue(all("D3" in n["d3"] for n in nodes))
            self.assertEqual(pads[oid]["delta_vs_on_die"], delta[oid])
            self.assertEqual(pads[oid]["count"], 5 + delta[oid])
            self.assertEqual(option["demo"]["pads"]["count"], 5 + delta[oid])
            self.assertEqual(option["demo"]["pads"]["area_mm2"], round((5 + delta[oid]) * 0.02625, 6))
            self.assertEqual(option["demo"]["pads"]["marginal_area_in_fixed_frame_mm2"], 0.0)
            self.assertEqual(option["demo"]["scale_k"], 0.1)
            self.assertEqual(option["baseline_10ma"]["scale_k"], 1.0)
        self.assertEqual(self.options["on_die"]["demo"]["esd"]["resolution"],
                         "No node above VDD leaves the die: VOUT is observed through an on-die divider and the "
                         "load is switched on-die, so gf180mcu_fd_io with DVDD = VDD = 3.3 V applies.")
        for oid in ("ext_reservoir", "ext_flying", "ext_both"):
            self.assertIn("gf180mcu_ocd_io", self.options[oid]["demo"]["esd"]["resolution"])
        self.assertIn("no pad resolution exists", self.options["ext_flying"]["demo"]["esd"]["resolution"])
        self.assertEqual(self.options["ext_flying"]["demo"]["esd"]["nodes_over_3v3"][0]["range_v"], [-0.958, 5.893])
        self.assertEqual(self.options["ext_flying"]["demo"]["esd"]["nodes_over_3v3"][1]["range_v"], [-0.991, 5.945])
        self.assertEqual(self.report["pad_budget"]["minimum_active_pads_on_die"][0]["name"], "VIN")
        self.assertEqual([p["name"] for p in pads["on_die"]["list"]], ["VIN", "VSS", "EN", "LOAD_EN", "VOUT_SENSE"])
        self.assertEqual([p["name"] for p in pads["ext_reservoir"]["list"]][5:], ["VOUT", "VSS_RET"])
        self.assertEqual([p["name"] for p in pads["ext_flying"]["list"]][5:], ["CA_TOP", "CA_CLK", "CB_TOP", "CB_CLK"])
        self.assertIn("DVDD >= 5.5 V", self.report["pad_budget"]["dvdd_dvss_domain"]["gf180mcu_ocd_io"])

    def test_baseline_rows_reproduce_the_committed_anchors(self):
        anchors = self.report["measured_anchors"]
        self.assertEqual(anchors["cases"], 135)
        self.assertEqual((anchors["fsw_min_mhz"], anchors["fsw_max_mhz"]), (122.83, 343.83))
        self.assertEqual((anchors["vout_floor_min_v"], anchors["vout_floor_min_point"]), (4.62248, "ss/ff/ss/ss/125C/2.97V"))
        self.assertEqual((anchors["hold_swing_max_mv"], anchors["release_100ns_max_v"]), (40.19, 5.44194))
        self.assertEqual(anchors["en_entry_us"], [0.12164, 0.18607])
        self.assertEqual(anchors["release_1ns_max_v"], 5.50468)
        self.assertEqual(anchors["unloaded_shunt_w_max_mw"], 131.535)
        self.assertEqual(anchors["unit_40um_pf"]["mimcap_typical"], 3.222128)
        rows = self.options["on_die"]["baseline_10ma"]["rows"]
        self.assertEqual(rows["S2"]["vout_floor_v"], 4.62248)
        self.assertEqual(rows["S2"]["r_out_measured_ohm"], 131.752)
        self.assertEqual(rows["S4"]["t_en_us"], [0.12164, 0.18607])
        self.assertEqual(rows["S5"]["ripple_total_mv"], 40.19)
        self.assertEqual(rows["S8"]["release_1ns_peak_v"], 5.50468)
        self.assertFalse(rows["S8"]["meets_s8"])

    def test_demo_scaling_keeps_the_electrical_rows_within_rounding(self):
        base = self.options["on_die"]["baseline_10ma"]["rows"]
        demo = self.options["on_die"]["demo"]["rows"]
        self.assertLess(abs(demo["S2"]["vout_floor_v"] - base["S2"]["vout_floor_v"]), 0.02)
        self.assertLess(abs(demo["S5"]["ripple_total_mv"] - base["S5"]["ripple_total_mv"]), 0.5)
        self.assertLess(abs(demo["S4"]["t_en_us"][1] - base["S4"]["t_en_us"][1]), 0.001)
        self.assertLessEqual(demo["S8"]["release_1ns_peak_v"], base["S8"]["release_1ns_peak_v"])
        self.assertEqual(demo["S8"]["no_load_shunt_ma"], round(base["S8"]["no_load_shunt_ma"] / 10, 3))
        self.assertLess(self.options["ext_flying"]["demo"]["rows"]["S2"]["vout_floor_v"], demo["S2"]["vout_floor_v"])
        self.assertGreater(self.options["ext_reservoir"]["demo"]["rows"]["S4"]["t_en_us"][1], demo["S4"]["t_en_us"][1])
        self.assertLess(self.options["ext_reservoir"]["demo"]["rows"]["S5"]["ripple_total_mv"], demo["S5"]["ripple_total_mv"])
        self.assertLess(self.options["ext_reservoir"]["demo"]["rows"]["S5"]["ripple_edge_mv"] / self.options["ext_reservoir"]["demo"]["rows"]["S5"]["ripple_fsw_mv"], 3)
        self.assertLess(self.options["ext_reservoir"]["demo"]["rows"]["S8"]["release_1ns_peak_v"], 5.5)
        for oid in OPTION_ORDER:
            self.assertTrue(all(self.options[oid]["demo"]["rows"][row]["meets_" + row.lower()] for row in ("S2", "S4", "S5")))

    def test_core_areas_and_s7_restatement(self):
        on_die = self.options["on_die"]["demo"]
        self.assertEqual(on_die["core_outline_um"], [305.2, 483.0])
        self.assertEqual(on_die["core_outline_mm2"], 0.147415)
        self.assertEqual(on_die["mim_coupon_um"], [253.2, 253.2])
        self.assertEqual(on_die["active_block_mm2"], 0.02816)
        self.assertEqual(on_die["guard_ring_um"], 26.0)
        self.assertGreater(on_die["core_outline_mm2"], on_die["core_inner_mm2"])
        self.assertEqual(self.options["ext_reservoir"]["demo"]["mim_units_by_role"]["reservoir"], 6)
        self.assertEqual(self.options["ext_flying"]["demo"]["mim_units_by_role"]["flying"], 0)
        cores = [self.options[oid]["demo"]["core_outline_mm2"] for oid in OPTION_ORDER]
        self.assertEqual(cores, sorted(cores, reverse=True))
        pads = [self.report["shuttle_floor"]["pad_frame"]["cell_mm2"] * (0, 2, 4, 6)[i] for i in range(4)]
        self.assertTrue(all(cores[0] - cores[i] < pads[i] for i in (1, 2, 3)))
        s7 = self.report["s7_restatement"]
        self.assertEqual((s7["status"], s7["proposed_s7_mm2"]), ("proposed", 0.2))
        self.assertIn("0.147415", s7["basis"])
        self.assertIn("withdrawn", s7["withdrawn"])
        self.assertEqual(s7["baseline_coupon_plus_active_mm2"], 0.543934)
        self.assertGreater(s7["baseline_coupon_plus_active_mm2"], 0.5)
        self.assertIn("1 mA", s7["companion_rows"]["S3"])
        self.assertEqual(self.report["recommendation"]["option"], "on_die")
        self.assertEqual(set(self.report["recommendation"]["reasons"]), set(OPTION_ORDER))

    def test_spec_record_carries_the_headline_figures(self):
        self.assertTrue(self.spec.startswith("# Minimum demo-size shuttle variant of the charge pump\n\nStatus: proposed\n"))
        for key, value in self.report["headline"].items():
            with self.subTest(headline=key):
                self.assertIn(value, self.spec)
        for figure in ("0.134474", "0.115792", "0.104649", "4.63456", "1.70581–1.77024", "5.52 mV", "5.03114",
                       "0.543934", "0.021573", "0.105000", "0.008989", "4.57417", "0.196 mm²", "0.026250 mm²",
                       "1.470000 mm²", "0.504100 mm²", "122.83 MHz", "4.62248 V", "40.19 mV", "5.50468 V"):
            with self.subTest(figure=figure):
                self.assertIn(figure, self.spec)
        for citation in ("493be696a6573dc3ff0431f2c5eca061cdbe3733", "01a69b1d2581e11bb1fa3cdd433ccd70d85929be",
                         "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7",
                         "c2c7e0ed1d946371aa34580b7a106036fef8b34ae2a0b2b3035abb5167002bdb",
                         "ffdc8da31a2ec69eee95d18190a044957d148d7ed217ab553726e0c2825cc4d8",
                         "683e070cbd1137c4f3673aaa0eee92de97e749c71a5c51f42e56d0185c1a5a69",
                         "f96eeee64b42501b10a4b236048f261e14ad93e66e0a88c330c8137b48dd8284",
                         "check_size.py", "slot_0p5x0p5.yaml", "guard_ring.rb", "gf180mcu_fd_io__asig_5p0",
                         "D3 ASIG5V DVDD diode_pd2nw_06v0", "r21-ws5", "r21-ws6", "first-order"):
            with self.subTest(citation=citation):
                self.assertIn(citation, self.spec)
        for ruling in ("the new target for the wafer.space attempt", "0.50 mm² S7 acceptance is withdrawn",
                       "Not readable from any public source", "All on-die (option 1)"):
            self.assertIn(ruling, self.spec)
        self.assertIn("run3-demo-variant.md", (SIM.parent / "spec" / "README.md").read_text())

    def test_embedded_pdk_constants_agree_with_an_installed_pdk(self):
        try:
            install = pdk.find_pdk(SIM)
        except (pdk.PdkNotFound, pdk.PdkConfigError):
            return
        self.assertEqual(install.variant, "gf180mcuD")
        self.assertEqual(verify_pdk(install.path), [])


if __name__ == "__main__":
    unittest.main()
