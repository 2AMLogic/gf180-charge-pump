"""Render the selected schematic's nominal 10 µs pulse and enabled-dwell energy probe."""

from compare import FULL_TIMELINE, SENTINELS, Point, build_deck


def deck():
    # Start the release after 10 full µs at 10 mA following the 1 ns rising edge.
    timeline = {**FULL_TIMELINE, "load_off_s": 20.001e-6, "release_window_s": (20.002e-6, 21e-6)}
    text, _, _, _ = build_deck("cross_coupled", Point(*SENTINELS["nominal"]), "shunt", timeline, measure_poly=False)
    # A series 0 V sense source gives delivered power on both edges too.
    measures = """let pin = -v(vdd)*i(vinput)
let pout = v(out)*i(vload)
meas tran pre_input_j integ pin from=0.1u to=10u
meas tran pulse_input_j integ pin from=10u to=20.002u
meas tran pulse_output_j integ pout from=10u to=20.002u
meas tran flat_input_j integ pin from=10.001u to=20.001u
meas tran flat_output_j integ pout from=10.001u to=20.001u
meas tran post_input_j integ pin from=20.002u to=24u
meas tran event_input_j integ pin from=0.1u to=24u"""
    for original, replacement in (
        ("iload out 0 pwl(", "vload out load 0\niload load 0 pwl("),
        (" i(vinput)\ntran ", " i(vinput) i(vload)\ntran "),
        ("\nquit\n", "\n" + measures + "\nquit\n"),
    ):
        if text.count(original) != 1:
            raise ValueError(f"expected one {original!r} in the selected deck")
        text = text.replace(original, replacement)
    return text


if __name__ == "__main__":
    print(deck(), end="")
