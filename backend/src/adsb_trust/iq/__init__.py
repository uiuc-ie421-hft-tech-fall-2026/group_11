"""IQ source (Phase 2): raw radio samples from a file replay, a TCP stream or a live Pluto+.

Everything here produces or moves complex baseband samples ("IQ") for an off-the-shelf
decoder such as readsb. We do not demodulate: that is the decoder's job (and Group 9's
project).

Sources:
    J. Sun, The 1090 Megahertz Riddle, 2nd ed., TU Delft OPEN Publishing, 2021,
    https://mode-s.org/decode/ (ADS-B signal structure);
    readsb (wiedehopf), https://github.com/wiedehopf/readsb, sdr_ifile.c and convert.c
    (accepted sample formats, fixed 2.4 MS/s input). See .planning/research/PIPELINE.md.
"""
