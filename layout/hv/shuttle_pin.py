"""The published wafer.space shuttle pin shared by both HV verification runners.

``IMAGE`` is the precheck container that ``layout/hv/verify.py`` runs the block checks in
and ``layout/hv/precheck/run_precheck.py`` runs the quarter-slot die in. ``SHUTTLE_PDK``
is the open_pdks revision inside it. Each runner writes the pair into its receipt as
``shuttle_image`` and ``shuttle_pdk``, so the block and full-die results are compared on
one deck. Change the two values together.
"""

IMAGE = "ghcr.io/wafer-space/gf180mcu-precheck@sha256:748cb125b06fe82c66c783c51a1ef63cdddde1e0851ded1939b607f2a5266e14"
SHUTTLE_PDK = "90e033ba34bd5ee3091c8ea0d61c04c5f038fd74"
