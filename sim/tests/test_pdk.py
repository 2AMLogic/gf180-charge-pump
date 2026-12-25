"""find_pdk() resolution order (issue #339): an explicit choice wins; the search-root walk prefers the pin.

Pure Python: two throwaway stores stand in for a host holding more than one
install, so nothing here needs a real PDK and nothing skips.
"""

from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

SIM = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SIM))

from harness import ngspice_screen, pdk, simgate  # noqa: E402

VARIANT = "gf180mcuD"
MODEL_LIB = "libs.tech/ngspice/sm141064.ngspice"
MODEL_FILES = ("sm141064.ngspice", "sm141064.spice", "sm141064_mim.spice", "design.ngspice")
PINNED = "open_pdks pinnedrev"
UNPINNED = "open_pdks unpinnedrev"
PINS = json.dumps({"pdk_version": PINNED})


def fake_store(folder, version):
    """A store root holding one install whose SOURCES first line is ``version``."""
    root = folder / VARIANT
    (root / "libs.tech/ngspice").mkdir(parents=True)
    (root / "SOURCES").write_text(version + "\n")
    for name in MODEL_FILES:
        (root / "libs.tech/ngspice" / name).write_text(name)
    return folder


def fake_sim(folder, roots, pins=PINS):
    """A ``sim/`` whose pdk.json searches ``roots`` and whose toolchain.json holds ``pins`` (no file for ``None``)."""
    folder.mkdir()
    (folder / "pdk.json").write_text(json.dumps(
        {"name": "gf180", "default_variant": VARIANT, "model_lib": MODEL_LIB, "search_roots": [str(r) for r in roots]}))
    if pins is not None:
        (folder / "toolchain.json").write_text(pins)
    return folder


def two_stores(case):
    """An unpinned store and a pinned one under one temporary directory, removed with ``case``."""
    tmp = tempfile.TemporaryDirectory()
    case.addCleanup(tmp.cleanup)
    base = Path(tmp.name)
    return fake_store(base / "unpinned", UNPINNED), fake_store(base / "pinned", PINNED), base


@contextlib.contextmanager
def pdk_env(**overrides):
    """The three PDK variables off (then ``overrides`` applied) and no built-in search roots, so the host's own
    installs and environment never leak into the walk under test."""
    with mock.patch.dict(os.environ), mock.patch.object(pdk, "BUILTIN_SEARCH_ROOTS", ()):
        for var in ("GF180_PDK_PATH", "PDK_ROOT", "PDK"):
            os.environ.pop(var, None)
        os.environ.update(overrides)
        yield


class SearchRootsPreferThePin(unittest.TestCase):
    """The fallback walk, on a host holding an unpinned store listed before the pinned one."""

    def setUp(self):
        self.unpinned, self.pinned, self.base = two_stores(self)

    def find(self, roots, pins=PINS):
        sim = fake_sim(self.base / f"sim{len(list(self.base.glob('sim*')))}", roots, pins)
        with pdk_env():
            return pdk.find_pdk(sim)

    def test_the_pinned_install_is_returned_though_another_store_is_listed_first(self):
        install = self.find([self.unpinned, self.pinned])
        self.assertEqual((install.version, install.source), (PINNED, f"search_root:{self.pinned}"))

    def test_a_pinned_store_listed_first_is_still_the_one_returned(self):
        install = self.find([self.pinned, self.unpinned])
        self.assertEqual(install.source, f"search_root:{self.pinned}")

    def test_a_revision_read_error_does_not_hide_a_later_pin(self):
        with mock.patch.object(pdk.Pdk, "version", new_callable=mock.PropertyMock,
                               side_effect=[PermissionError("SOURCES"), PINNED]):
            install = self.find([self.unpinned, self.pinned])
        self.assertEqual(install.path, self.pinned / VARIANT)

    def test_an_undecodable_revision_only_wins_as_the_first_valid_fallback(self):
        (self.unpinned / VARIANT / "SOURCES").write_bytes(b"open_pdks first\n\xff\n")
        roots = [self.unpinned, self.pinned]
        self.assertEqual(self.find(roots).path, self.pinned / VARIANT)
        (self.pinned / VARIANT / "SOURCES").write_text(UNPINNED)
        self.assertEqual(self.find(roots).path, self.unpinned / VARIANT)

    def test_an_inaccessible_root_does_not_hide_the_pin_or_first_valid_store(self):
        inaccessible = self.base / "inaccessible"
        inaccessible.mkdir()
        is_file = Path.is_file

        def check_file(path):
            if path == inaccessible / VARIANT / MODEL_LIB:
                raise PermissionError(str(path))
            return is_file(path)

        cases = (
            ([self.unpinned, inaccessible, self.pinned], self.pinned),
            ([self.unpinned, inaccessible], self.unpinned),
        )
        with mock.patch.object(Path, "is_file", check_file):
            for index, (roots, expected) in enumerate(cases):
                with self.subTest(roots=roots), pdk_env():
                    sim = fake_sim(self.base / f"sim{index}", roots)
                    self.assertEqual(pdk.find_pdk(sim).path, expected / VARIANT)
                    self.assertTrue(simgate.can_find_pdk(sim))

    def test_an_inaccessible_pin_file_leaves_the_walk_as_it_was(self):
        sim = fake_sim(self.base / "sim", [self.unpinned, self.pinned])
        is_file = Path.is_file

        def check_file(path):
            if path == sim / "toolchain.json":
                raise PermissionError(str(path))
            return is_file(path)

        with pdk_env(), mock.patch.object(Path, "is_file", check_file):
            self.assertEqual(pdk.find_pdk(sim).path, self.unpinned / VARIANT)
            self.assertTrue(simgate.can_find_pdk(sim))

    def test_without_a_pinned_install_anywhere_the_first_valid_one_is_returned(self):
        (self.pinned / VARIANT / "SOURCES").write_text("open_pdks anotherrev\n")
        install = self.find([self.unpinned, self.pinned])
        self.assertEqual(install.source, f"search_root:{self.unpinned}")

    def test_without_a_pdk_pin_the_first_valid_one_is_returned(self):
        for pins in (None, '{"_comment": ["nothing is pinned"]}', '{"ngspice_min_major": 45}'):
            with self.subTest(pins=pins):
                install = self.find([self.unpinned, self.pinned], pins)
                self.assertEqual(install.source, f"search_root:{self.unpinned}")

    def test_a_malformed_pin_file_leaves_the_walk_as_it_was(self):
        """The pin check that refuses drift (toolchain.check, the CLI preflight) reports the file; discovery raises
        nothing it did not already, so a caller catching PdkNotFound/PdkConfigError still sees only those."""
        for pins in ("{", '{"pdk_version": "open_pdks x", "pdk_version": "open_pdks y"}', "[]"):
            with self.subTest(pins=pins):
                install = self.find([self.unpinned, self.pinned], pins)
                self.assertEqual(install.source, f"search_root:{self.unpinned}")


class ExplicitChoiceKeepsFirstHit(unittest.TestCase):
    """``PDK_ROOT`` and ``<NAME>_PDK_PATH`` are returned as given, pinned or not, and the drift refusal is untouched."""

    def setUp(self):
        self.unpinned, self.pinned, self.base = two_stores(self)
        self.sim = fake_sim(self.base / "sim", [self.unpinned, self.pinned])

    def test_pdk_root_is_returned_pinned_or_not(self):
        with pdk_env(PDK_ROOT=str(self.unpinned)):
            install = pdk.find_pdk(self.sim)
        self.assertEqual((install.version, install.source), (UNPINNED, "PDK_ROOT"))

    def test_pdk_path_is_returned_pinned_or_not(self):
        with pdk_env(GF180_PDK_PATH=str(self.unpinned / VARIANT)):
            install = pdk.find_pdk(self.sim)
        self.assertEqual((install.version, install.source), (UNPINNED, "GF180_PDK_PATH"))

    def test_verify_pdk_refuses_the_unpinned_pdk_root_choice(self):
        with (pdk_env(PDK_ROOT=str(self.unpinned)), mock.patch.object(ngspice_screen, "SIM", self.sim),
              self.assertRaisesRegex(RuntimeError, UNPINNED) as refused):
            ngspice_screen.verify_pdk({})
        self.assertIn("'discovered_via': 'PDK_ROOT'", str(refused.exception))

    def test_verify_pdk_accepts_the_pinned_install_the_walk_finds_behind_another(self):
        models = self.pinned / VARIANT / "libs.tech/ngspice"
        sha = {name: ngspice_screen.digest(models / name) for name in MODEL_FILES}
        with pdk_env(), mock.patch.object(ngspice_screen, "SIM", self.sim):
            install = ngspice_screen.verify_pdk(sha)
        self.assertEqual((install.version, install.source), (PINNED, f"search_root:{self.pinned}"))


if __name__ == "__main__":
    unittest.main()
