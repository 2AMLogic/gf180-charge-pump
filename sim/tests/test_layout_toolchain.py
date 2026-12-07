"""Pin validation and drift checks for the layout toolchain."""

import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "layout"))
import toolchain_pin  # noqa: E402
from sim.harness.strict_json import no_duplicate_keys  # noqa: E402
from sim.tests.test_layout import COMMIT, LAYOUT, PDK_STAMP, PINS, SIM, copy_tree, requirement, run_generator  # noqa: E402

COMMANDS = ("drc", "pdk", "signoff", "deck", "extract", "lvs", "ring-check", "tap-distance", "erc")
OTHER_COMMIT = "f" * 40
OTHER_PDK = "open_pdks " + "0" * 40
DECK_HASH = "sha256:c3f2cce49000857a3a71cb65203aabf0eb27cd0ee6b1c60e29792355c455c4b1"
OTHER_DECK_HASH = "sha256:" + "0" * 64
IDENTITY = {"git_commit": COMMIT, "is_release": True, "dirty": False}
HELP = ("usage: klt [-h]\n\n  drc      run DRC\n  pdk      find the PDK\n  signoff  grade evidence\n  deck     identify decks\n"
        "  extract  extract a netlist\n  lvs      compare netlists\n  ring-check  check rings\n  tap-distance  measure taps\n"
        "  erc      check supplies and wells\n")


def fake_klt(folder, version="0.9.2", commands=COMMANDS, identity=None, pdk=PDK_STAMP, pdk_exit=0,
             deck_hash=DECK_HASH, released=True, *, malformed_json_for=None, log_calls=False, extra_branches=""):
    """Write a klt stand-in for the pin checks, optionally extending its dispatch with extra elif branches."""
    identity = IDENTITY if identity is None else identity
    script = Path(folder) / "fake_klt.py"
    script.write_text(f'''
import json, sys
from pathlib import Path

args = sys.argv[1:]
if {log_calls!r}:
    with Path(__file__).with_name("calls.log").open("a") as log:
        log.write(json.dumps(args) + "\\n")
if args[:2] == {malformed_json_for!r}:
    print("not json")
elif args == ["--version"]:
    print("klt {version}")
elif args == ["--help"]:
    print("usage: klt [-h]")
    for name in {commands!r}:
        print("  " + name + "  summary")
elif args[:2] == ["version", "--format"]:
    print(json.dumps({identity!r}))
elif args[:2] == ["pdk", "find"]:
    print(json.dumps({{"root": "/pdk", "variant": "gf180mcuD", "version": {pdk!r}, "has_pcell_library": True}}))
    sys.exit({pdk_exit})
elif args[:2] == ["deck", "hash"]:
    print(json.dumps({{"schema_version": 1, "deck": args[3], "content_hash": {deck_hash!r}, "released": {released!r}}}))
{extra_branches}
else:
    sys.exit(2)
''')
    bindir = Path(folder) / "bin"
    bindir.mkdir(exist_ok=True)
    wrapper = bindir / "klt"
    wrapper.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n')
    wrapper.chmod(0o755)
    return script


class ToolchainPin(unittest.TestCase):
    """layout/toolchain.json pins the toolchain; check() and require_pinned() see every drift."""

    CONFORMING = dict(version_text="klt 0.9.2", help_text=HELP, identity=IDENTITY,
                      klayout_version="0.30.14", pdk_version=PDK_STAMP)

    def drifts(self, **overrides):
        state = {**self.CONFORMING, **overrides}
        return toolchain_pin.check(state["version_text"], state["help_text"], state["identity"],
                                   state["klayout_version"], state["pdk_version"], toolchain_pin.load_pins())

    def test_committed_pin_is_well_formed_and_agrees_with_the_other_pins(self):
        pins = toolchain_pin.load_pins()
        self.assertEqual(set(pins), set(toolchain_pin.PIN_KEYS))
        self.assertEqual(pins["klt_version"], requirement("klayout-tools"))
        self.assertEqual(pins["klayout_package_exact"], requirement("klayout"))
        self.assertEqual(pins["klt_install"], f"git+https://github.com/2AMLogic/klayout-tools@{COMMIT}")
        self.assertEqual(pins["klt_last_verified_commit"], COMMIT)
        self.assertEqual(pins["pdk_version"], json.loads((SIM / "toolchain.json").read_text())["pdk_version"])
        self.assertEqual(set(pins["klt_required_commands"]), set(COMMANDS))
        self.assertEqual(pins["drc_deck_hash"], DECK_HASH)
        drc = json.loads((LAYOUT / "reports/drc.json").read_text(), object_pairs_hook=no_duplicate_keys)
        self.assertEqual(pins["drc_deck_hash"], drc["provenance"]["deck"]["content_hash"])
        self.assertEqual(self.drifts(), [])
        self.assertEqual(toolchain_pin.commands_in_help(HELP), list(COMMANDS))

    def test_version_drift(self):
        for version in ("klt 0.9.3.dev6074+g439a0a2c79de", "klt 0.9.1", "klt 0.9.2.post1", ""):
            with self.subTest(version=version):
                (drift,) = self.drifts(version_text=version)
                self.assertEqual((drift.tool, drift.pinned, drift.found), ("klt", "0.9.2", version or "unknown"))
                self.assertIn("floating version", drift.detail)
        self.assertEqual(self.drifts(version_text="  klt 0.9.2\n"), [])

    def test_missing_subcommand_is_drift(self):
        drifts = self.drifts(help_text="usage: klt\n  drc      run DRC\n  pdk      find the PDK\n")
        self.assertEqual([(d.tool, d.pinned, d.found) for d in drifts],
                         [("klt", name, "absent") for name in COMMANDS[2:]])
        self.assertEqual([d.pinned for d in self.drifts(help_text="usage: klt\n")], list(COMMANDS))

    def test_unpinned_build_identity_is_drift(self):
        for identity in (None, {}, {**IDENTITY, "git_commit": OTHER_COMMIT}, {**IDENTITY, "is_release": False},
                        {**IDENTITY, "dirty": True}, "0.9.2"):
            with self.subTest(identity=identity):
                (drift,) = self.drifts(identity=identity)
                self.assertEqual((drift.tool, drift.pinned), ("klt", COMMIT))
                self.assertIn("clean release build", drift.detail)

    def test_klayout_release_drift(self):
        for version in ("0.30.13", "0.30.15", "0.31.0"):
            with self.subTest(version=version):
                (drift,) = self.drifts(klayout_version=version)
                self.assertEqual((drift.tool, drift.pinned, drift.found), ("klayout", "== 0.30.14", version))
        for version in ("", "unknown", "0.29.9"):
            with self.subTest(version=version):
                drifts = self.drifts(klayout_version=version)
                self.assertEqual({d.pinned for d in drifts}, {">= 0.30", "== 0.30.14"})
                self.assertTrue(all(d.found == (version or "unknown") for d in drifts))

    def test_pdk_revision_drift(self):
        (drift,) = self.drifts(pdk_version=OTHER_PDK)
        self.assertEqual((drift.tool, drift.pinned, drift.found), ("pdk", PDK_STAMP, OTHER_PDK))
        (drift,) = self.drifts(pdk_version="")
        self.assertEqual((drift.tool, drift.found), ("pdk", "unknown"))

    def test_every_drift_at_once_lists_each_tool(self):
        drifts = self.drifts(version_text="klt 0.9.3.dev6074", help_text="", identity={}, klayout_version="", pdk_version="")
        self.assertEqual(len(drifts), len(toolchain_pin.load_pins()["klt_required_commands"]) + 5)
        self.assertEqual({d.tool for d in drifts}, {"klt", "klayout", "pdk"})
        self.assertEqual([d.pinned for d in drifts if d.tool == "klt" and d.found == "absent"], list(COMMANDS))
        text = toolchain_pin.format_drifts(drifts, toolchain_pin.load_pins())
        for needle in ("layout toolchain drift", "found klt 0.9.3.dev6074", "Nothing was generated",
                       "pip install klayout-tools==0.9.2", "pip install klayout==0.30.14",
                       "ciel enable --pdk-family gf180mcu " + PDK_STAMP.split()[1], "klayout-tools@" + COMMIT):
            self.assertIn(needle, text)

    def test_malformed_pins_are_refused(self):
        base = toolchain_pin.load_pins()
        bad = {
            "typo": {**base, "klt_verison": "0.9.2"},
            "branch install": {**base, "klt_install": "git+https://github.com/2AMLogic/klayout-tools@main"},
            "short commit": {**base, "klt_last_verified_commit": "046ba74"},
            "install and commit disagree": {**base, "klt_last_verified_commit": OTHER_COMMIT},
            "floating version": {**base, "klt_version": "0.9.3.dev6074"},
            "empty commands": {**base, "klt_required_commands": []},
            "duplicate commands": {**base, "klt_required_commands": ["drc", "drc"]},
            "bare pdk hash": {**base, "pdk_version": "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"},
            "bare deck hash": {**base, "drc_deck_hash": "c3f2cce49000857a3a71cb65203aabf0eb27cd0ee6b1c60e29792355c455c4b1"},
            "non-object": [],
        }
        for label, pins in bad.items():
            with self.subTest(label=label), self.assertRaises(toolchain_pin.PinsError):
                toolchain_pin.validate_pins(pins)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "toolchain.json"
            path.write_text(json.dumps(base)[:-1] + ', "klt_version": "0.9.2"}')
            with self.assertRaisesRegex(toolchain_pin.PinsError, "duplicate JSON object key 'klt_version'"):
                toolchain_pin.load_pins(Path(temp))
            path.write_text("{not json")
            with self.assertRaisesRegex(toolchain_pin.PinsError, "is not valid JSON"):
                toolchain_pin.load_pins(Path(temp))

    def test_unreadable_pin_file_is_a_pins_error_not_a_traceback(self):
        """#168: every layout/ runner catches PinsError (exit 3) and none catches OSError, so the load must wrap it."""
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "toolchain.json"
            path.write_bytes(PINS.read_bytes())
            path.chmod(0o000)
            with self.assertRaisesRegex(toolchain_pin.PinsError, "cannot be read"):
                toolchain_pin.load_pins(Path(temp))

    def test_generator_cli_exits_3_on_an_unreadable_pin_file(self):
        """#168: an unreadable layout/toolchain.json is the designed exit 3, not an uncaught traceback (exit 1)."""
        with tempfile.TemporaryDirectory() as temp:
            root = copy_tree(temp)
            (root / "layout/toolchain.json").chmod(0o000)
            result = run_generator("--check", generator=root / "layout/generate_layout.py", cwd=root)
            self.assertEqual(result.returncode, 3, result.stderr)
            self.assertEqual(result.stdout, "")
            self.assertIn("cannot be read", result.stderr)
            self.assertNotIn("Traceback", result.stderr)

    def test_core_erc_uses_repo_paths_from_another_directory(self):
        from erc import run_erc as core_erc

        report = json.loads(core_erc.REPORT.read_text())
        deck = report["provenance"]["deck"]["content_hash"]
        stream = Path(report["file"]["path"])
        clean = subprocess.CompletedProcess([], 4, stdout=json.dumps(report))
        with (
            tempfile.TemporaryDirectory() as temp,
            chdir(temp),
            patch("subprocess.run", return_value=clean) as run,
        ):
            for path in (stream, ROOT / stream):
                with self.subTest(path=path):
                    core_erc.run_erc(path, deck)
                    self.assertEqual(
                        run.call_args.args[0][2:4], [str(stream), report["spec"]]
                    )
                    self.assertEqual(run.call_args.kwargs["cwd"], ROOT)

    def test_erc_cli_exits_3_on_pin_failures(self):
        with tempfile.TemporaryDirectory() as temp:
            root = copy_tree(temp)
            env = {**os.environ, "PATH": str(root / "empty-bin")}
            for case, pin_text, diagnostic in (
                ("missing klt", PINS.read_text(), "klt --version"),
                ("malformed pin", "{", "toolchain.json is not valid JSON"),
            ):
                with self.subTest(case=case):
                    (root / "layout/toolchain.json").write_text(pin_text)
                    result = subprocess.run(
                        [sys.executable, "layout/erc/run_erc.py", "--check"],
                        cwd=root, env=env, capture_output=True, text=True, check=False,
                    )
                    self.assertEqual(result.returncode, 3, result.stderr)
                    self.assertEqual(result.stdout, "")
                    self.assertIn(diagnostic, result.stderr)
                    self.assertNotIn("Traceback", result.stderr)

    def require(self, script, klayout_version="0.30.14", pins_dir=None):
        """require_pinned() against a stand-in klt; a fake klayout module stands in for the import."""
        fake = types.ModuleType("klayout")
        fake.__version__ = klayout_version
        with patch.dict(sys.modules, {"klayout": fake}), patch.object(toolchain_pin, "HERE", pins_dir or LAYOUT):
            return toolchain_pin.require_pinned((sys.executable, str(script)))

    def test_require_pinned_accepts_the_pinned_toolchain(self):
        with tempfile.TemporaryDirectory() as temp:
            pins, report = self.require(fake_klt(temp))
        self.assertEqual(pins["klt_version"], "0.9.2")
        self.assertEqual((report["root"], report["version"]), ("/pdk", PDK_STAMP))

    def test_require_pinned_fails_loudly_on_every_drift(self):
        cases = {
            "dev version": dict(version="0.9.3.dev6074+g439a0a2c79de", needle="floating version", listed=True),
            "missing command": dict(commands=("drc", "pdk"), needle="does not list the required subcommand", listed=True),
            "dirty build": dict(identity={**IDENTITY, "dirty": True}, needle="clean release build", listed=True),
            "other pdk": dict(pdk=OTHER_PDK, pdk_exit=6, needle="resolved a different PDK revision", listed=True),
            "pdk unusable": dict(pdk_exit=1, needle="exited 1"),
            "no json": dict(malformed_json_for=["pdk", "find"], needle="printed no JSON report"),
        }
        for label, case in cases.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as temp:
                script = fake_klt(temp, **{
                    k: v for k, v in case.items() if k not in ("needle", "listed")})
                with self.assertRaises(toolchain_pin.ToolchainDrift) as caught:
                    self.require(script)
                message = str(caught.exception)
                self.assertIn(case["needle"], message)
                self.assertEqual("Install the pinned tools" in message, case.get("listed", False), message)
        with tempfile.TemporaryDirectory() as temp:
            script = fake_klt(temp)
            with self.assertRaisesRegex(toolchain_pin.ToolchainDrift, "== 0.30.14"):
                self.require(script, klayout_version="0.30.13")
            with self.assertRaisesRegex(toolchain_pin.ToolchainDrift, "found unknown"):
                self.require(script, klayout_version="")
            with self.assertRaisesRegex(toolchain_pin.ToolchainDrift, "exited 2"):
                self.require(Path(temp) / "no-such-klt")
            with self.assertRaisesRegex(toolchain_pin.ToolchainDrift, "pins nothing"):
                self.require(script, pins_dir=Path(temp))

    def test_require_deck_refuses_anything_but_the_pinned_released_deck(self):
        def require(script, pins=None):
            return toolchain_pin.require_deck(pins or toolchain_pin.load_pins(), (sys.executable, str(script)))

        with tempfile.TemporaryDirectory() as temp:
            self.assertEqual(require(fake_klt(temp))["content_hash"], DECK_HASH)
            for label, knobs, needle in (
                ("other deck", dict(deck_hash=OTHER_DECK_HASH), "pinned " + DECK_HASH + ", found " + OTHER_DECK_HASH),
                ("unreleased deck", dict(released=False), "released deck"),
            ):
                with self.subTest(label=label), tempfile.TemporaryDirectory() as other:
                    with self.assertRaisesRegex(toolchain_pin.ToolchainDrift, needle) as caught:
                        require(fake_klt(other, **knobs))
                    self.assertIn("pip install klayout-tools==0.9.2", str(caught.exception))
            with self.assertRaisesRegex(toolchain_pin.ToolchainDrift, "printed no JSON report"):
                require(fake_klt(temp, malformed_json_for=["deck", "hash"]))
            with self.assertRaisesRegex(toolchain_pin.ToolchainDrift, "exited 2"):
                require(Path(temp) / "no-such-klt")
            with self.assertRaisesRegex(toolchain_pin.ToolchainDrift, "pins no drc_deck_hash"):
                require(fake_klt(temp), {k: v for k, v in toolchain_pin.load_pins().items() if k != "drc_deck_hash"})

    def test_generator_cli_fails_loudly_on_a_drifted_or_missing_pin(self):
        with tempfile.TemporaryDirectory() as temp:
            root = copy_tree(temp)
            fake_klt(temp, version="0.9.3.dev6074+g439a0a2c79de", pdk=OTHER_PDK, pdk_exit=6)
            env = {**os.environ, "PATH": str(Path(temp) / "bin") + os.pathsep + os.environ["PATH"]}
            copied = root / "layout/generate_layout.py"

            def run_copy():
                return run_generator("--check", generator=copied, cwd=root, env=env)

            drifted = run_copy()
            self.assertEqual(drifted.returncode, 3)
            self.assertEqual(drifted.stdout, "")
            self.assertIn("layout toolchain drift", drifted.stderr)
            self.assertIn("found klt 0.9.3.dev6074+g439a0a2c79de", drifted.stderr)
            self.assertIn("pip install klayout-tools==0.9.2", drifted.stderr)
            self.assertIn("resolved a different PDK revision than the pin", drifted.stderr)
            self.assertEqual(drifted.stderr.count(" - pdk:"), 1, drifted.stderr)
            (root / "layout/toolchain.json").unlink()
            unpinned = run_copy()
            self.assertEqual(unpinned.returncode, 3)
            self.assertIn("pins nothing", unpinned.stderr)


if __name__ == "__main__":
    unittest.main()
