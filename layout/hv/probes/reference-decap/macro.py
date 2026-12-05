"""Bind the landed macro to the patch that proposed the reference bypass.

`reference-bypass.patch` was the proposal of PR #263: applied to a copy of
`design/`, `layout/` and `sim/harness`, it regenerated
`design/charge_pump_hv.spice` and `layout/hv/charge_pump_hv.gds`, and
`layout/hv/verify.py` ran there; `macro.json` is that receipt. The patch has
since landed (issue #260), so the committed design now carries the change.
This script checks that it carries exactly that change: reversing the patch in
a scratch copy of `design/` gives the netlist the study started from, and the
committed stream record and verification receipt equal the proposal's. Nothing
is regenerated and the repository is only read.
"""

import argparse

from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
PATCH = HERE / "reference-bypass.patch"
RECEIPT = HERE / "macro.json"
BYPASS = "xdec ref vss cap_mim_2f0_m4m5_noshield c_length=40u c_width=40u m=8"
FORMER = "xdec ref vss cap_mim_2f0_m4m5_noshield c_length=26u c_width=26u"
#: Verification entries that count no devices; they did not change with the bypass.
UNCHANGED = ("shuttle_image", "shuttle_pdk", "native_drc", "native_ldmos_junctions",
             "klt_drc", "klt_vout_open")


def run(cwd, argv):
    result = subprocess.run(argv, cwd=cwd, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"{' '.join(map(str, argv))} exited {result.returncode}:\n{result.stderr[-1500:]}")


def unpatched_netlist(scratch, python):
    """The HV netlist before the patch, regenerated in `scratch` with the patch reversed."""
    scratch = Path(scratch)
    shutil.copytree(ROOT / "design", scratch / "design", ignore=shutil.ignore_patterns("__pycache__"))
    run(scratch, ["git", "apply", "--reverse", str(PATCH)])
    generate = ["design/generate_netlist.py", "--check"]
    run(scratch, [python, *generate])
    run(scratch, [python, "design/generate_netlist.py", "--hv"])
    run(scratch, [python, "design/generate_netlist.py", "--hv", "--check"])
    if ((scratch / "design/charge_pump.spice").read_bytes()
            != (ROOT / "design/charge_pump.spice").read_bytes()):
        raise ValueError("the 5 V netlist is not the one the patch leaves in place")
    return (scratch / "design/charge_pump_hv.spice").read_text()


def landing(scratch):
    """Compare the committed design and macro with the proposal's receipt."""
    receipt = json.loads(RECEIPT.read_text())
    former, landed = unpatched_netlist(scratch, sys.executable), (ROOT / "design/charge_pump_hv.spice").read_text()
    if [(o, n) for o, n in zip(former.splitlines(), landed.splitlines()) if o != n] != [(FORMER, BYPASS)]:
        raise ValueError("the committed HV netlist differs from the study's by more than the bypass")
    record = json.loads((ROOT / "layout/hv/record.json").read_text())
    verification = json.loads((ROOT / "layout/hv/verification.json").read_text())
    return {
        "patch_sha256": sha256(PATCH.read_bytes()).hexdigest(),
        "committed_design_netlist_sha256": sha256(former.encode()).hexdigest(),
        "design_netlist_sha256": sha256(landed.encode()).hexdigest(),
        "record": record,
        "verification": verification,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="compare the committed design and macro with the receipt")
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as scratch:
        current = landing(scratch)
    mismatches = sorted(k for k, v in current.items() if v != json.loads(RECEIPT.read_text()).get(k))
    if mismatches:
        raise SystemExit(f"The landed design differs from the receipt in {mismatches}.")
    print(f"{RECEIPT} binds the landed macro to the patch" if args.check else json.dumps(current, indent=2))


if __name__ == "__main__":
    main()
