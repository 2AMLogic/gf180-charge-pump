"""Helpers shared by the `sim/tests` modules: load a script by path as a module, digest bytes, patch the former design."""

import hashlib
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
#: The HV macro before the stage-1 shunt repair landed (issue #271), frozen for the records measured on it.
FORMER = ROOT / "layout/hv/probes/former-macro"
#: The HV macro before the EN-low clock park landed (issue #422), frozen for the records measured on it.
PRIOR = ROOT / "layout/hv/probes/bypass8-west-vout/design"
#: The committed paths the archived HV patches change, and the frozen copies they were written against.
FORMER_FILES = {
    "design/generate_netlist.py": FORMER / "generate_netlist.py",
    "layout/hv/erc/supply-spec.json": FORMER / "erc/supply-spec.json",
    "layout/hv/precheck/charge_pump_hv_quarter.compose.json": FORMER / "precheck/charge_pump_hv_quarter.compose.json",
}


def load(name, path, register=False):
    """Return the script at `path` as the module `name`.

    `register` also binds the module in `sys.modules` before its body runs, as an import does.
    """
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    if register:
        sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def patch_former_design(temp, patch):
    """Apply the archived `patch` to the former design's files under `temp`, and return that tree.

    The composer's pin is left out: no copy of `compose_die.py` is frozen, and the compose record carries the pin.
    """
    temp = Path(temp)
    for name, source in FORMER_FILES.items():
        (temp / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, temp / name)
    # Keep git apply rooted at the scratch tree even when TMPDIR is inside the checkout.
    subprocess.run(["git", "init", "--quiet"], cwd=temp, check=True)
    subprocess.run(["git", "apply", "--exclude=layout/hv/precheck/compose_die.py", str(patch)], cwd=temp, check=True)
    return temp


def hv_netlist_of(tree):
    """The path of the HV netlist the generator under `tree` writes."""
    netlist = Path(tree) / "charge_pump_hv.spice"
    subprocess.run([sys.executable, str(Path(tree) / "design/generate_netlist.py"), "--hv", "--output", str(netlist)],
                   check=True, capture_output=True, text=True)
    return netlist


def sha256_hex(data):
    """Return the lowercase hex SHA-256 digest of `data`."""
    return hashlib.sha256(data).hexdigest()
