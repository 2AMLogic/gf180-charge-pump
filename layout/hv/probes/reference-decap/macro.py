"""Regenerate the macro with the proposed reference bypass in a scratch tree and rerun its verification.

`reference-bypass.patch` is the design change: the HV variant's bandgap takes an
eight-unit reference bypass. Applied to a copy of `design/`, `layout/` and
`sim/harness`, it regenerates `design/charge_pump_hv.spice` and
`layout/hv/charge_pump_hv.gds`, and `layout/hv/verify.py` then runs there, so
the foundry DRC and LVS, the project decks and both disconnected-pad controls
see the macro the change would produce. The repository is only read; the
receipt is printed, or written with `--output`, or compared with the
committed one by `--check`.
"""

import argparse
from hashlib import sha256
import json
import os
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
#: Verification entries that must equal the committed macro's; the rest count devices.
UNCHANGED = ("shuttle_image", "shuttle_pdk", "native_drc", "native_ldmos_junctions",
             "klt_drc", "klt_vout_open")


def run(cwd, argv, env=None):
    result = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"{' '.join(map(str, argv))} exited {result.returncode}:\n{result.stderr[-1500:]}")


def regenerated_netlists(scratch, python):
    """Write both netlists in `scratch` after the patch and confirm that only the HV bypass moved."""
    scratch = Path(scratch)

    def generate(*argv):
        run(scratch, [python, "design/generate_netlist.py", *argv])

    generate("--check")
    generate("--hv")
    generate("--hv", "--check")
    if ((scratch / "design/charge_pump.spice").read_bytes()
            != (ROOT / "design/charge_pump.spice").read_bytes()):
        raise ValueError("the 5 V netlist changed")
    patched = (scratch / "design/charge_pump_hv.spice").read_text()
    committed = (ROOT / "design/charge_pump_hv.spice").read_text()
    old, new = committed.splitlines(), patched.splitlines()
    moved = [(o, n) for o, n in zip(old, new) if o != n]
    if len(old) != len(new) or [n for _, n in moved] != [BYPASS] or not moved[0][0].startswith("xdec ref vss "):
        raise ValueError("the patched HV netlist differs from the committed one by more than the bypass")
    return committed, patched


def build(work, python, drc_klt, lvs_klt):
    scratch = Path(tempfile.mkdtemp(prefix="macro-", dir=work))
    for folder in ("design", "layout", "sim/harness"):
        shutil.copytree(ROOT / folder, scratch / folder, ignore=shutil.ignore_patterns("__pycache__"))
    (scratch / "layout/hv/verification.json").unlink()
    run(scratch, ["git", "apply", str(PATCH)])
    committed, patched = regenerated_netlists(scratch, python)
    env = dict(os.environ, PATH=f"{Path(drc_klt).resolve().parent}:{os.environ['PATH']}")
    run(scratch, [python, "layout/hv/generate.py"], env)
    subprocess.run([python, "layout/hv/verify.py", "--work", str(Path(work) / "verify"),
                    "--lvs-klt", str(lvs_klt)], cwd=scratch, env=env, capture_output=True, text=True)
    verification = json.loads((scratch / "layout/hv/verification.json").read_text())
    committed_receipt = json.loads((ROOT / "layout/hv/verification.json").read_text())
    record = json.loads((scratch / "layout/hv/record.json").read_text())
    if record["gds_sha256"] != verification["gds_sha256"] or record["netlist_sha256"] != sha256(patched.encode()).hexdigest():
        raise ValueError("the verified stream is not the regenerated macro of the patched netlist")
    differing = sorted(k for k in committed_receipt if committed_receipt[k] != verification.get(k))
    return {
        "patch_sha256": sha256(PATCH.read_bytes()).hexdigest(),
        "committed_design_netlist_sha256": sha256(committed.encode()).hexdigest(),
        "design_netlist_sha256": record["netlist_sha256"],
        "record": record,
        "verification": verification,
        "entries_differing_from_the_committed_macro": differing,
        "entries_equal_to_the_committed_macro": sorted(set(committed_receipt) - set(differing)),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--python", default=sys.executable,
                        help="interpreter with the layout toolchain layout/hv/README.md reproduces with")
    parser.add_argument("--drc-klt", default="klt", help="klayout-tools of the project DRC deck")
    parser.add_argument("--lvs-klt", default="klt", help="klayout-tools of both project LVS comparisons")
    parser.add_argument("--output", type=Path, help="write the receipt here instead of printing it")
    parser.add_argument("--check", action="store_true", help="compare a fresh receipt with the committed one")
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as work:
        receipt = build(work, args.python, args.drc_klt, args.lvs_klt)
    verification = receipt["verification"]
    failed = [entry for entry in UNCHANGED if entry not in receipt["entries_equal_to_the_committed_macro"]]
    if (verification["native_lvs"]["status"] != "match"
            or verification["native_vout_open"]["status"] != "mismatch"
            or verification["native_ldmos_junctions"]["status"] != "match"
            or verification["klt_vout_open"]["status"] != "mismatch"
            or verification["klt_drc"]["violations"]
            or verification["klt_lvs"]["status"] != "match"):
        failed.append("a check the committed macro passes")
    if failed:
        raise SystemExit(f"The regenerated macro fails: {failed}. See the receipt.")
    serialized = json.dumps(receipt, indent=2) + "\n"
    if args.output:
        args.output.write_text(serialized)
    elif args.check:
        if RECEIPT.read_text() != serialized:
            raise SystemExit("macro receipt differs")
        print(f"{RECEIPT} reproduces")
    else:
        print(serialized, end="")


if __name__ == "__main__":
    main()
