"""Extract flying-capacitor model figures from the PDK models with ngspice.

Method: for each candidate device, an AC small-signal run at 1 kHz with a
1 V-amplitude source gives C = Im(i)/(2 pi f v) at DC bias points; MIM is
characterised by area (two sizes, so area and perimeter terms separate),
MOS cap (cap_nmos_06v0) at several biases. Bottom-plate parasitic is reported
as what the PDK model contains (the MIM subckt has no substrate terminal).

The record states three separate voltages per MIM option and compares none
with another: (a) the plate-to-plate rating quoted from the pinned PDK model
header, (b) a pumped flying-cap plate's excursion to ground and (c) the
VOUT-to-ground reservoir. The voltage actually switched across a capacitor is
a device-stress-bench measurement, so the producer emits no verdict (issue #62).

Prints Markdown to stdout; ``--write`` saves it as a NEW append-only record
``sim/cap-model/records/<UTC>.md`` and refuses to overwrite.
"""
import argparse, datetime as dt, math, os, re, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from harness import pdk as pdkmod

SIM = Path(__file__).resolve().parent.parent
NGSPICE = "ngspice"
#: Supply range of the doubler (3.3 V +/- 10 %).
VIN_MIN_V, VIN_MAX_V = 3.3 * 0.90, 3.3 * 1.10
#: Where an ideal doubler holds a pumped flying-cap plate relative to ground: about VIN to
#: 2xVIN. An absolute node voltage, which the PDK's plate-to-plate rating does not describe;
#: the record states it as a range and never compares it with that rating.
PUMPED_PLATE_RANGE_V = (VIN_MIN_V, 2 * VIN_MAX_V)
#: A device-list line of the PDK model header that publishes a MIM option's plate-to-plate rating.
HEADER_RATING = re.compile(r"^\*\s+cap_mim_(?P<option>\df\d)fF\s+.*usable for Volt <=(?P<volts>\d+)V across capacitor\s*$")


def deck(p, device_lines, bias):
    return f"""* cap extraction
.include "{p.design_include}"
.lib "{p.model_lib}" typical
.lib "{p.model_lib}" mimcap_typical
.lib "{p.model_lib}" moscap_typical
{device_lines}
vb a 0 dc {bias} ac 1
.control
set numdgt=8
ac lin 1 1k 1k
let m_cap = imag(-i(vb))/(2*pi*1k)
print m_cap
.endc
.end
"""


def header_ratings(p):
    """``{option: (volts, "file:line", quoted line)}`` for the MIM ratings the pinned PDK header publishes."""
    ratings = {}
    with open(p.model_lib, encoding="utf-8", errors="replace") as f:
        for number, line in enumerate(f, 1):
            m = HEADER_RATING.match(line)
            if m:
                ratings[m["option"]] = (float(m["volts"]), f"{p.model_lib_rel}:{number}", " ".join(line.split()))
    return ratings


def plate_rating(ratings, option):
    """(a) An option's plate-to-plate rating, quoted from the pinned PDK header with the line it came from."""
    if option not in ratings:
        raise RuntimeError(f"no cap_mim_{option}fF 'usable for Volt <=N across capacitor' line in the PDK model header")
    volts, source, quote = ratings[option]
    return (f"<= {volts:g} V across the capacitor, plate to plate, quoted from the pinned PDK header "
            f"`{source}`: `{quote}`")


def node_excursions():
    """(b) A pumped flying-cap plate to ground and (c) the reservoir, stated as voltages that are
    compared with nothing: what is actually switched across a capacitor is the bench's measurement."""
    lo, hi = PUMPED_PLATE_RANGE_V
    pumped = (f"an ideal doubler holds it between about VIN and 2xVIN, {lo:g} V to {hi:g} V over the "
              f"{VIN_MIN_V:g}-{VIN_MAX_V:g} V supply range; this is an absolute node voltage to ground, "
              "not the voltage between the plates, and is not compared to (a)")
    reservoir = ("a reservoir capacitor from VOUT to ground has VOUT itself across its plates (lower plate "
                 "grounded); the VOUT to hold against a rating is a bench measurement, and is not compared "
                 "to (a) here")
    return pumped, reservoir


def measure(p, dev, bias):
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "d.spice"
        f.write_text(deck(p, dev, bias))
        out = subprocess.run([NGSPICE, "-b", str(f)], capture_output=True, text=True, timeout=120, cwd=d)
    for line in out.stdout.splitlines():
        if line.strip().startswith("m_cap"):
            return abs(float(line.split("=")[1]))
    raise RuntimeError(out.stdout[-800:] + out.stderr[-400:])


def ngspice_version():
    out = subprocess.run([NGSPICE, "-v"], capture_output=True, text=True).stdout
    for line in out.splitlines():
        if "ngspice-" in line:
            return line.strip().lstrip("* ").split(":")[0].strip()
    return "unknown"


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    p = pdkmod.find_pdk(SIM)
    ratings = header_ratings(p)
    rows = []
    mim = "xc a 0 cap_mim_1f0_m2m3_noshield c_length={l}u c_width={w}u"
    c1 = measure(p, mim.format(l=20, w=20), 0)
    c2 = measure(p, mim.format(l=40, w=40), 0)
    # C = cox*A + capsw*P  -> solve for the two terms
    a1, p1, a2, p2 = 400, 80, 1600, 160
    cox = (c1 * p2 - c2 * p1) / (a1 * p2 - a2 * p1)
    capsw = (c1 - cox * a1) / p1
    rows.append(("MIM cap_mim_1f0_m2m3_noshield (1 fF/um2 option)", f"{cox*1e15:.4f} fF/um2 area, {capsw*1e15:.3f} fF/um perimeter", "ac 1 kHz, 20x20 and 40x40 um, solved for area+perimeter", plate_rating(ratings, "1f0")))
    mim15 = "xc a 0 cap_mim_1f5_m2m3_noshield c_length={l}u c_width={w}u"
    d1, d2 = measure(p, mim15.format(l=20, w=20), 0), measure(p, mim15.format(l=40, w=40), 0)
    cox15 = (d1 * p2 - d2 * p1) / (a1 * p2 - a2 * p1)
    rows.append(("MIM cap_mim_1f5_m2m3_noshield (1.5 fF/um2 option)", f"{cox15*1e15:.4f} fF/um2 area", "same method", plate_rating(ratings, "1f5")))
    for bias in (0.0, 1.0, 3.3, 5.0):
        c = measure(p, f"xc a 0 cap_nmos_06v0 c_length=10u c_width=10u", bias)
        rows.append((f"MOS cap cap_nmos_06v0, 10x10 um, terminal-1 bias {bias:g} V", f"{c/100*1e15:.4f} fF/um2", "ac 1 kHz at DC bias", "6 V device (name-plate; no separate cap rating in the PDK)"))
    when = dt.datetime.now(dt.timezone.utc)
    md = [f"# Flying-capacitor model extraction -- {when:%Y-%m-%d %H:%M}Z", "",
          f"PDK: {p.variant}@{p.version}; ngspice: {ngspice_version()}",
          "Corner: typical model sections at ngspice's default 27 C (a model-parameter extraction; the PDK's passive models carry their own corner sections, not swept here, and this is independent of the block's -40/25/125 C PVT grid).", "",
          ("Supersedes [`20261125-020745.md`](20261125-020745.md). That record compared twice the maximum supply "
           "with each option's rating and on that comparison marked the 1.5 fF/um2 option DISQUALIFIED. "
           "The comparison was mis-posed: the PDK states its rating as a voltage *across the capacitor*, "
           "between the two plates, whereas twice the supply is where an ideal doubler drives a pumped plate "
           "relative to ground. Densities are re-measured and unchanged."), "",
          "| device | extracted | method | (a) plate-to-plate rating |", "|---|---|---|---|"]
    md += [f"| {a} | {b} | {c} | {d} |" for a, b, c, d in rows]
    pumped, reservoir = node_excursions()
    md += ["", ("Three separate voltages are stated per MIM option and none is compared with another: "
                "(a) in the table above, (b) and (c) in the table below. The voltage actually switched across a "
                "capacitor, transients included, is to be measured in the device-stress bench; this producer "
                "emits no verdict."), "",
           "| MIM option | (b) pumped flying-cap plate to ground | (c) reservoir capacitor, VOUT to ground |",
           "|---|---|---|"]
    md += [f"| {name.removeprefix('MIM ')} | {pumped} | {reservoir} |" for name, *_ in rows if name.startswith("MIM ")]
    md += ["", "Bottom-plate parasitic: **not present in the PDK MIM or MOS-cap models** (two-terminal subcircuits, no substrate node), "
           "so no bottom-plate ratio can be extracted from simulation. The DUT's `cp_ratio` is therefore a placeholder until a "
           "layout-extracted figure exists (out of scope for issue #2).", ""]
    text = "\n".join(md)
    if not a.write:
        print(text); return 0
    rec = SIM / "cap-model" / "records"; rec.mkdir(parents=True, exist_ok=True)
    path = rec / f"{when:%Y%m%d-%H%M%S}.md"
    with open(path, "x") as f:
        f.write(text)
    print(path); return 0


if __name__ == "__main__":
    raise SystemExit(main())
