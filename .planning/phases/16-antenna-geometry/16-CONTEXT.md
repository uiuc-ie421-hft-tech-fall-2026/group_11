# Phases 16-18: context and the physics they rest on

Goal of the three phases: tell from the radio waves themselves whether an aircraft is where it says
it is, and use that to catch spoofed aircraft live on the globe. Suggested by Professor Lariviere
(2026-12-16: calibrate from stationary aircraft with weighted least squares; use aircraft as
references like multiple-view geometry; sync receivers by message arrival time; AoA/TDOA) and
Matthew (tests for several receivers; arrival-time clock sync).

## What a pair of antennas can and cannot tell

- At 1090 MHz the wavelength is 0.275 m. rx1 and rx2 are about 10 ft (3.05 m) apart: about 11
  wavelengths.
- A wave from unit direction u reaches the two antennas with a path difference b.u (b: the
  baseline vector from rx1 to rx2). The measured phase difference is
  phi = 2 pi (b.u) / lambda + phi0, wrapped to one turn (phi0: cables and electronics).
- With b about 11 wavelengths long, phi wraps about 22 times from one end of the baseline to the
  other: one measurement does not give one direction, but a set of cones around the baseline.
  So a single pair cannot draw "the" bearing line.
- It can check a claim: from the claimed position we know u, so we know which phi to expect. A
  transmitter elsewhere matches by luck only within the tolerance (about tolerance / 360 deg of
  the time per message); a fake aircraft that moves while the transmitter stands still drifts out
  of step over many messages.
- The time difference is at most 10 ns over 3 m; at 2.4 MS/s (417 ns per sample) it is noise for
  direction, but it is what syncs separate receivers.
- A third antenna not on the same line, or one higher up (as the professor wants), removes most of
  the ambiguity: the code takes any number of antennas.

## Unknowns to ask the professor

1. The exact position (lat, lon, height) of at least one antenna, and a photo or drawing of both
   (he offered one). Our config only has O'Hare to two decimals, which is enough for readsb but not
   here: 1 km off moves the direction of an aircraft 50 km away by about 1 deg, about 70 deg of phase.
2. Whether rx1 and rx2 share one oscillator (same Pluto+ unit: expected yes).
3. Access to the helicopter recording (a near, loud test case) and to the "god box" compute.

## Constraints

- Receive only: spoofed signals are made in software and added to recorded IQ, never sent.
- Group 9 owns the decoder, latency and FPGA; faster sampling for decoding is theirs. We stay on
  direction and calibration.
- Cite everything (Sources: sections, CREDITS.md); unit tests; event time only.
