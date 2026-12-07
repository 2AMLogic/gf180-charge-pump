"""Run klt ERC and verify the report against the deck, stream and supply spec."""

import json
import subprocess
from hashlib import sha256
from pathlib import Path

from toolchain_pin import DRC_DECK, KLT, ROOT


def digest(path):
    return "sha256:" + sha256(Path(path).read_bytes()).hexdigest()


def _report_path(path):
    # klt records its arguments in the report. Keep in-repository paths portable.
    return str(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path)


def run_erc(stream, deck_hash, top, spec, klt=KLT):
    stream, spec = Path(stream).resolve(), Path(spec).resolve()
    args = [
        *klt,
        "erc",
        _report_path(stream),
        _report_path(spec),
        "--top",
        top,
        "--deck",
        DRC_DECK,
        "--findings-only",
        "--compact",
        "--format",
        "json",
    ]
    proc = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, check=False)
    # ERC findings exit 3. A clean --findings-only run leaves antenna unchecked (exit 4).
    if proc.returncode not in (3, 4):
        raise ValueError(
            f"klt erc exited {proc.returncode}: {proc.stderr or proc.stdout}"
        )
    report = json.loads(proc.stdout)
    provenance = report["provenance"]
    if (
        provenance["deck"]["content_hash"],
        provenance["input"]["content_hash"],
        provenance["spec"]["content_hash"],
    ) != (deck_hash, digest(stream), digest(spec)):
        raise ValueError(
            "ERC provenance differs from the pinned deck, input stream or supply spec"
        )
    return report
