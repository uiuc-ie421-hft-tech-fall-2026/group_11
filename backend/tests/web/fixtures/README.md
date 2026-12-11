# Globe test fixture

`aircraft.json` is in readsb's `--write-json` format. `de0001` and `de0002` were written by
readsb 3.16.22 (5a43f40) from synthetic IQ (`adsbt iq synth --traffic`, made-up aircraft) on
2026-12-11. The other records were written by hand to cover the edge cases: `4840d6` is on the
ground and has a type from the aircraft database (the textbook identification frame's address,
J. Sun, *The 1090 Megahertz Riddle*), `ffff01` has no callsign, speed or track, `ffff02` has no
position, and `ffff03`'s position is 75 s old. The page should show 4 aircraft.
