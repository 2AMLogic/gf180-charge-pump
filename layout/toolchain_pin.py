"""The layout/ toolchain pin: the one shared, loud check every layout/ runner imports.

layout/toolchain.json is a CAPABILITY pin, not a version record: a layout/ runner
calls :func:`require_pinned` before it draws, resolves or grades anything, and a
drift is fatal (exit 3) rather than a silently skipped check. What is checked,
and why each one is a hard refusal rather than a warning:

- ``klt_version`` -- ``klt --version`` must print exactly ``klt <version>``. A
  post-tag build (``klt 0.9.3.devNNNN+g...``) is a floating version: its decks,
  grader and reports are not the ones this repo's evidence was recorded with.
- ``klt_last_verified_commit`` -- ``klt version --format json`` must report that
  commit, release-built and clean. It is the commit ``klt_install`` pins, so the
  two fields are validated against each other at load time.
- ``klt_required_commands`` -- every entry must appear in ``klt --help``'s
  subcommand list. A missing one is an installation error, never a skipped check.
- ``klayout_package_min`` / ``klayout_package_exact`` -- the pip ``klayout``
  package the runner itself imports. The stream is only verified byte-identical
  under the exact release; an older release is refused by the floor.
- ``pdk_version`` -- the open_pdks stamp ``klt pdk find --expect-version``
  reports. The PCells the stream is built from are the PDK's, so a different
  revision is a different layout.
- ``drc_deck_hash`` -- the ``provenance.deck.content_hash`` ``klt deck hash``
  resolves for the curated gf180mcu deck (``klt drc`` has no expectation flag
  of its own), checked by :func:`require_deck` before and against every DRC
  report (issue #55).

``KLT`` is the command prefix every subprocess goes through; tests replace it.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "sim"))
from harness.strict_json import no_duplicate_keys  # noqa: E402

PINS_FILENAME = "toolchain.json"
KLT = ("klt",)
PDK_VARIANT = "gf180mcuD"
DRC_DECK = "gf180mcu"

#: What a `--pdk` resolve must report, derived from the pinned open_pdks stamp.
_HEX40 = re.compile(r"[0-9a-f]{40}")
_SHA256 = re.compile(r"sha256:[0-9a-f]{64}")
_DOTTED = re.compile(r"[0-9]+(?:\.[0-9]+)*")
_COMMAND = re.compile(r"(?m)^ {2,4}([a-z][a-z0-9-]*) {2,}\S")

PIN_KEYS = (
    "klt_install",
    "klt_version",
    "klt_required_commands",
    "klt_last_verified_commit",
    "klayout_package_min",
    "klayout_package_exact",
    "pdk_version",
    "drc_deck_hash",
)


class PinsError(RuntimeError):
    """The pins file exists but cannot be used."""


class ToolchainDrift(RuntimeError):
    """The installed tools do not satisfy the pin; nothing may be generated."""


@dataclass(frozen=True)
class Drift:
    """One pinned tool whose installed state does not satisfy the pin."""

    tool: str
    pinned: str
    found: str
    detail: str

    def as_dict(self) -> dict:
        return {"tool": self.tool, "pinned": self.pinned, "found": self.found, "detail": self.detail}

    def __str__(self) -> str:
        return f"{self.tool}: {self.detail} (pinned {self.pinned}, found {self.found})"


def _dotted(pins: dict, key: str, source: str) -> None:
    value = pins[key]
    if not isinstance(value, str) or not _DOTTED.fullmatch(value):
        raise PinsError(f"{source}: field {key!r} must be a dotted version such as \"0.30.13\", got {value!r}")


def validate_pins(pins: object, source: str = "pins") -> dict:
    """Validate a pin mapping and return it without ``_`` commentary keys.

    Absent keys are fine (nothing pinned for that tool); a present key must be
    well-formed, so a pin that is recorded is always a pin that is enforced.
    """
    if not isinstance(pins, dict):
        raise PinsError(f"{source} must contain a JSON object")
    out: dict = {}
    for key, value in pins.items():
        if not isinstance(key, str):
            raise PinsError(f"{source}: pin key {key!r} must be a string")
        if key.startswith("_"):
            continue
        if key not in PIN_KEYS:
            raise PinsError(
                f"{source}: unknown pin key {key!r} (expected one of {', '.join(PIN_KEYS)}; "
                "prefix a comment key with '_')"
            )
        out[key] = value

    if "klt_install" in out:
        value = out["klt_install"]
        if not isinstance(value, str) or not re.fullmatch(r"git\+\S+@[0-9a-f]{40}", value):
            raise PinsError(
                f"{source}: field 'klt_install' must be a VCS URL pinned with @<40-hex commit>, "
                f"never a branch or tag, got {value!r}"
            )
    if "klt_version" in out:
        _dotted(out, "klt_version", source)
    if "klt_required_commands" in out:
        value = out["klt_required_commands"]
        if (
            not isinstance(value, list)
            or not value
            or any(not isinstance(c, str) or not c.strip() for c in value)
            or len(set(value)) != len(value)
        ):
            raise PinsError(f"{source}: field 'klt_required_commands' must be a non-empty list of unique names, got {value!r}")
    if "klt_last_verified_commit" in out:
        value = out["klt_last_verified_commit"]
        if not isinstance(value, str) or not _HEX40.fullmatch(value):
            raise PinsError(f"{source}: field 'klt_last_verified_commit' must be a 40-hex commit, got {value!r}")
        install = out.get("klt_install")
        if isinstance(install, str) and install.rsplit("@", 1)[-1] != value:
            raise PinsError(f"{source}: klt_install pins {install.rsplit('@', 1)[-1]} but klt_last_verified_commit is {value}; update both together")
    for key in ("klayout_package_min", "klayout_package_exact"):
        if key in out:
            _dotted(out, key, source)
    if "pdk_version" in out:
        value = out["pdk_version"]
        if not isinstance(value, str) or not re.fullmatch(r"open_pdks [0-9a-f]{40}", value):
            raise PinsError(f"{source}: field 'pdk_version' must be an \"open_pdks <40-hex>\" SOURCES stamp, got {value!r}")
    if "drc_deck_hash" in out:
        value = out["drc_deck_hash"]
        if not isinstance(value, str) or not _SHA256.fullmatch(value):
            raise PinsError(f"{source}: field 'drc_deck_hash' must be a \"sha256:<64-hex>\" deck content hash, got {value!r}")
    return out


def load_pins(layout_dir: Path | None = None) -> dict:
    """Read and validate ``layout/toolchain.json`` (duplicate keys are fatal)."""
    path = (layout_dir or HERE) / PINS_FILENAME
    if not path.is_file():
        return {}
    try:
        pins = json.loads(path.read_text(), object_pairs_hook=no_duplicate_keys)
    except ValueError as exc:
        raise PinsError(f"{path} is not valid JSON: {exc}") from exc
    return validate_pins(pins, str(path))


def commands_in_help(text: str) -> list[str]:
    """The subcommand names `klt --help` lists (two-space indent, padded columns)."""
    return _COMMAND.findall(text)


def _version_tuple(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in str(text).split("."))


def check(
    version_text: str,
    help_text: str,
    identity: object,
    klayout_version: str,
    pdk_version: str,
    pins: dict | None = None,
) -> list[Drift]:
    """Compare one resolved toolchain against the pins. Empty list == pinned."""
    pins = load_pins() if pins is None else validate_pins(pins)
    drifts: list[Drift] = []

    pinned = pins.get("klt_version")
    if pinned:
        found = version_text.strip()
        if found != f"klt {pinned}":
            drifts.append(
                Drift(
                    tool="klt",
                    pinned=pinned,
                    found=found or "unknown",
                    detail="`klt --version` is not the pinned release (a dev build is a floating version)",
                )
            )

    pinned = pins.get("klt_last_verified_commit")
    if pinned:
        found = identity if isinstance(identity, dict) else {}
        commit = found.get("git_commit")
        if commit != pinned or found.get("is_release") is not True or found.get("dirty") is not False:
            drifts.append(
                Drift(
                    tool="klt",
                    pinned=pinned,
                    found=str(commit or (identity if identity is not None else "unknown")),
                    detail="`klt version --format json` does not report the pinned commit as a clean release build",
                )
            )

    required = pins.get("klt_required_commands")
    if required:
        present = set(commands_in_help(help_text))
        for command in required:
            if command not in present:
                drifts.append(
                    Drift(
                        tool="klt",
                        pinned=command,
                        found="absent",
                        detail="`klt --help` does not list the required subcommand",
                    )
                )

    for key, relation in (("klayout_package_min", ">="), ("klayout_package_exact", "==")):
        pinned = pins.get(key)
        if pinned:
            found = klayout_version or "unknown"
            mismatch = (
                not _DOTTED.fullmatch(found)
                or (_version_tuple(found) < _version_tuple(pinned) if relation == ">=" else found != pinned)
            )
            if mismatch:
                drifts.append(
                    Drift(
                        tool="klayout",
                        pinned=f"{relation} {pinned}",
                        found=found,
                        detail=(
                            "the imported klayout package is older than the floor"
                            if relation == ">="
                            else "the stream is only verified byte-identical under the exact pinned klayout release"
                        ),
                    )
                )

    pinned = pins.get("pdk_version")
    if pinned:
        found = pdk_version or "unknown"
        if found != pinned:
            drifts.append(
                Drift(
                    tool="pdk",
                    pinned=pinned,
                    found=found,
                    detail="different PDK revision -- its PCells, and therefore the layout, differ from the pinned ones",
                )
            )
    return drifts


def fixes(pins: dict) -> list[str]:
    """The install commands that bring a drifted host back to the pin."""
    pins = validate_pins(pins)
    lines = []
    if "klt_version" in pins:
        lines.append(f"  klt:      python3 -m pip install klayout-tools=={pins['klt_version']}")
    if "klt_install" in pins:
        lines.append(f"              or: uv tool install \"{pins['klt_install']}\"")
    if "klayout_package_exact" in pins:
        lines.append(f"  klayout:  python3 -m pip install klayout=={pins['klayout_package_exact']}")
    if "pdk_version" in pins:
        lines.append(
            "  pdk:      ciel enable --pdk-family gf180mcu "
            f"{pins['pdk_version'].split()[1]}"
        )
    return lines


def format_drifts(drifts: list[Drift], pins: dict) -> str:
    """The loud, actionable message printed before refusing to run."""
    lines = [
        "layout toolchain drift: the installed tools do not match the versions this",
        "repo's layout evidence is pinned to (layout/toolchain.json):",
        "",
    ]
    lines += [f"  - {drift}" for drift in drifts]
    lines += [
        "",
        "Nothing was generated, resolved or graded. Install the pinned tools:",
        *fixes(pins),
    ]
    return "\n".join(lines)


def _run(argv: list[str]) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(argv, text=True, capture_output=True, check=False)
    except OSError as exc:
        return 127, "", str(exc)
    return proc.returncode, proc.stdout, proc.stderr


def resolve_pdk(pins: dict, klt: tuple[str, ...] = KLT) -> tuple[dict | None, list[Drift]]:
    """Resolve the pinned PDK through ``klt pdk find``; return ``(report, drifts)``."""
    pins = validate_pins(pins)
    stamp = pins.get("pdk_version", "")
    sha = stamp.split()[1] if stamp else None
    argv = [*klt, "pdk", "find", "--pdk", PDK_VARIANT]
    if sha:
        argv += ["--expect-version", sha]
    code, out, err = _run([*argv, "--format", "json"])
    if code == 6:
        try:
            report = json.loads(out)
        except ValueError:
            report = None
        found = (report or {}).get("version") or "unknown"
        return report, [
            Drift(tool="pdk", pinned=stamp, found=str(found),
                  detail="`klt pdk find` resolved a different PDK revision than the pin")
        ]
    if code != 0:
        raise ToolchainDrift(f"`{' '.join(argv)}` exited {code}:\n{out}\n{err}")
    try:
        report = json.loads(out)
    except ValueError as exc:
        raise ToolchainDrift(f"`{' '.join(argv)}` printed no JSON report: {exc}\n{out}") from exc
    drifts = check("", "", None, "", report.get("version", ""), pins)
    return report, [d for d in drifts if d.tool == "pdk"]


def require_deck(pins: dict, klt: tuple[str, ...] = KLT, deck: str = DRC_DECK) -> dict:
    """Refuse (``ToolchainDrift``) unless ``klt deck hash`` resolves the pinned ``drc_deck_hash``.

    Returns the ``klt deck hash`` report, whose ``content_hash`` is what a DRC
    report's ``provenance.deck.content_hash`` must then carry.
    """
    pins = validate_pins(pins)
    pinned = pins.get("drc_deck_hash")
    if not pinned:
        raise ToolchainDrift("layout/toolchain.json pins no drc_deck_hash, so the deck identity would go unchecked")
    argv = [*klt, "deck", "hash", "--deck", deck, "--format", "json"]
    code, out, err = _run(argv)
    if code != 0:
        raise ToolchainDrift(f"`{' '.join(argv)}` exited {code}:\n{out}\n{err}")
    try:
        report = json.loads(out)
    except ValueError as exc:
        raise ToolchainDrift(f"`{' '.join(argv)}` printed no JSON report: {exc}\n{out}") from exc
    found = report.get("content_hash")
    if found != pinned or report.get("released") is not True or report.get("deck") != deck:
        raise ToolchainDrift(format_drifts(
            [Drift(tool="klt deck", pinned=pinned, found=str(found or "unknown"),
                   detail="`klt deck hash` does not resolve the pinned deck content hash as a released deck")],
            pins,
        ))
    return report


def require_pinned(klt: tuple[str, ...] = KLT) -> tuple[dict, dict]:
    """Refuse (exit 3) unless every pinned tool is the pinned one; return ``(pins, pdk_report)``."""
    pins = load_pins()
    if not pins:
        raise ToolchainDrift("layout/toolchain.json pins nothing, so 'no drift' would be vacuous")
    code, version, err = _run([*klt, "--version"])
    if code != 0:
        raise ToolchainDrift(f"`{' '.join(klt)} --version` exited {code}:\n{err}")
    _, help_text, _ = _run([*klt, "--help"])
    code, identity_text, err = _run([*klt, "version", "--format", "json"])
    try:
        identity = json.loads(identity_text) if code == 0 else None
    except ValueError:
        identity = None
    try:
        import klayout  # noqa: PLC0415 - the runner's own engine, imported on purpose

        klayout_version = klayout.__version__
    except ImportError:
        klayout_version = ""
    pdk_report, pdk_drifts = resolve_pdk(pins, klt)
    # A PDK drift is reported once: by resolve_pdk when the resolve itself
    # refused (it names the revision it found), otherwise by check().
    drifts = [
        *(d for d in check(version, help_text, identity, klayout_version, (pdk_report or {}).get("version", ""), pins)
          if not (d.tool == "pdk" and pdk_drifts)),
        *pdk_drifts,
    ]
    if drifts:
        raise ToolchainDrift(format_drifts(drifts, pins))
    return pins, pdk_report


def main() -> int:
    """CLI entry: print the pin state; exit 3 on drift (for shells and CI)."""
    try:
        pins, pdk = require_pinned()
    except (PinsError, ToolchainDrift) as exc:
        print(exc, file=sys.stderr)
        return 3
    print(f"pinned: klt {pins['klt_version']} ({pins['klt_last_verified_commit']}), klayout {pins['klayout_package_exact']}, {pdk['version']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
