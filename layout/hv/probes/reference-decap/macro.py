"""Bind the macro that landed the reference bypass to the patch that proposed it.

`reference-bypass.patch` was the proposal of PR #263: applied to a copy of
`design/`, `layout/` and `sim/harness`, it regenerated
`design/charge_pump_hv.spice` and `layout/hv/charge_pump_hv.gds`, and
`layout/hv/verify.py` ran there; `macro.json` is that receipt. The patch has
since landed (issue #260), and the stage-1 shunt repair has replaced the macro
it landed on (issue #271), so `../former-macro` holds the generator, netlist,
stream record and verification receipt it is checked against. Reversing the
patch in a scratch copy of that generator gives the netlist the study started
from, and the frozen record and receipt equal the proposal's. Nothing is
regenerated and the repository is only read.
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
#: The macro that landed the bypass, frozen when the stage-1 shunt repair replaced it.
LANDING = HERE.parent / "former-macro"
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
    (scratch / "design").mkdir(parents=True)
    shutil.copyfile(LANDING / "generate_netlist.py", scratch / "design/generate_netlist.py")
    shutil.copyfile(ROOT / "design/charge_pump.spice", scratch / "design/charge_pump.spice")
    # Keep git apply rooted at the scratch tree even when TMPDIR is inside the checkout.
    run(scratch, ["git", "init", "--quiet"])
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
    """Compare the design and macro that landed the bypass with the proposal's receipt."""
    former, landed = unpatched_netlist(scratch, sys.executable), (LANDING / "charge_pump_hv.spice").read_text()
    if [(o, n) for o, n in zip(former.splitlines(), landed.splitlines()) if o != n] != [(FORMER, BYPASS)]:
        raise ValueError("the netlist that landed the bypass differs from the study's by more than the bypass")
    record = json.loads((LANDING / "record.json").read_text())
    verification = json.loads((LANDING / "verification.json").read_text())
    return {
        "patch_sha256": sha256(PATCH.read_bytes()).hexdigest(),
        "committed_design_netlist_sha256": sha256(former.encode()).hexdigest(),
        "design_netlist_sha256": sha256(landed.encode()).hexdigest(),
        "record": record,
        "verification": verification,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="compare the frozen design and macro with the receipt")
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as scratch:
        current = landing(scratch)
    mismatches = sorted(k for k, v in current.items() if v != json.loads(RECEIPT.read_text()).get(k))
    if mismatches:
        raise SystemExit(f"The landed design differs from the receipt in {mismatches}.")
    print(f"{RECEIPT} binds the macro that landed the bypass to the patch" if args.check else json.dumps(current, indent=2))


if __name__ == "__main__":
    main()
