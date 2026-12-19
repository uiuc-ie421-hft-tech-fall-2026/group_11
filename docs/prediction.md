# Position Prediction (Phase 15)

Where will each aircraft be 10 s to 2 minutes from now? Before trying clever answers, we built a
fair way to score any answer against what the aircraft actually did, using the tracks stored in
the database.

```bash
uv run --project backend adsbt predict eval                      # last 15 minutes of stored data
uv run --project backend adsbt predict eval --until 2026-12-18T01:25:20 --minutes 15 --out data/predict/intent
```

## How a method is scored

1. The stored tracks are read from the database: positions and velocities in separate queries,
   because ADS-B sends them in separate messages. A track is split where the next position is more
   than 60 s later or further than 1200 kt allows (the replayed recording starting again, a bad
   position).
2. Every 10 s along each track (an "anchor"), each method gets **only the messages up to that
   moment** and predicts the position 10, 30, 60 and 120 s later. A test cuts every track off at
   the anchor and checks that no answer changes, so a method cannot peek.
3. The truth is the stored position at that later time, interpolated between the two positions
   around it if they are at most 10 s apart; otherwise that case is not scored.
4. Methods are compared on the same cases: those where the truth is known and every method
   answered (a method needs a position at most 5 s old and a velocity at most 10 s old).
5. The error is measured in metres: horizontal, **along** the aircraft's track (wrong speed) and
   **across** it (missed turn), and vertical in feet. The table is split by flight phase, decided
   from the past only: ground, turning (over 1 deg/s), climb or descent (over 500 ft/min), level.
6. Only data times are used, so the same data always gives the same report.

## Methods

| Method | Idea |
|--------|------|
| `last_position` | The aircraft does not move. The floor. |
| `dead_reckoning` | Straight line at the last speed, track and climb rate. What Group 5's collision cones assume. |
| `turn_rate` | Along a circle, the turn rate from the last 20 s of tracks. |
| `turn_decay` | The turn rate fades out (time constant 5 s); turn rates under 0.5 deg/s count as straight. |
| `intent` | `turn_decay`, plus what the autopilot is set to (below) and the speed trend. |
| `kalman` | Constant-velocity Kalman filter over positions and velocities; also says how sure it is (95 % ellipse). |

Sources and formulas are in `backend/src/adsb_trust/predict/methods.py`. To add a method, write a
class with `name` and `predict` and list it in `METHODS`.

## What the autopilot is set to

Every airborne aircraft in the recording sends target state messages (type code 29) every second
or so: the altitude set on the autopilot panel, and for about two thirds of them the selected
heading. `intent` uses them like this:

- **Altitude.** A climb or descent stops at the selected altitude. Below 18,000 ft (the US
  transition altitude) pilots set it against the local pressure (QNH), while ADS-B altitude is
  against the standard 1013.25 hPa; the same message carries the altimeter setting, so the level is
  converted: 6,000 ft set at 1020 hPa is 5,816 ft in ADS-B. The database does not store the
  setting yet, so it is decoded from the stored raw message. Selected altitudes are sent in 32 ft
  steps (11,008 for 11,000) and are rounded to 100 ft.
- **Heading.** A turn that is already going on stops at the selected heading, if that lies ahead
  in the direction of the turn. A selected heading alone never starts a turn: these aircraft do not
  send whether the autopilot is following it or the flight plan. A selected heading of exactly 0
  is ignored: several aircraft send 0 for "not set" while flying east, south or west.
- **Speed.** The ground speed follows its trend over the last 20 s, fading out over 10 s.

Where it goes wrong (seen on the real data, left as is): departures are often cleared higher
before they level off, so they climb through the altitude that was set; aircraft on an instrument
approach descend below it once they follow the glide slope. Both happen near the airport, often
while turning, where `intent`'s altitude error is larger than dead reckoning's.

## Results on the O'Hare recording

15 minutes of the two-antenna recording (2026-12-18 01:10:20 to 01:25:20 UTC as replayed), 203
aircraft, 12,256 cases. Median / 95th percentile of the horizontal error in metres:

| Ahead | last_position | dead_reckoning | turn_rate | turn_decay | intent | kalman |
|------:|---:|---:|---:|---:|---:|---:|
| 10 s | 1749 / 2907 | 9 / 69 | 9 / 68 | 9 / 67 | **8 / 63** | 10 / 97 |
| 30 s | 5102 / 8419 | 38 / 485 | 46 / 550 | 39 / 417 | **34 / 397** | 41 / 498 |
| 60 s | 10210 / 16758 | 118 / 1542 | 148 / 1962 | 118 / 1425 | **103 / 1375** | 125 / 1591 |
| 120 s | 19590 / 33407 | 341 / 5414 | 457 / 6876 | 345 / 5285 | **329 / 5154** | 349 / 5493 |

Median altitude error, dead reckoning / `intent`: 11 / 10 ft at 10 s, 33 / 25 ft at 30 s, 89 / 64 ft
at 60 s, 297 / 130 ft at 120 s. In turns (39 cases at 60 s): dead reckoning 1370 m median,
`turn_rate` 3284 m, `turn_decay` 1029 m, `intent` 878 m.

What this says:

- Dead reckoning is already good in straight flight. Most of what is left is **along** the track:
  aircraft speed up after take-off and slow down on approach. The speed trend takes some of it
  (85 to 74 m of along-track error at 60 s).
- Assuming a turn goes on (`turn_rate`) is worse than ignoring it: real turns end within seconds
  to half a minute. Letting the turn rate fade out helps, and stopping it at the selected heading
  helps more.
- The selected altitude more than halves the altitude error two minutes ahead.
- The Kalman filter's 95 % ellipse holds the truth only 82-91 % of the time, and about 20 % in
  turns: a constant-velocity model is too sure of itself when aircraft manoeuvre.
- Turns are rare in this window (about 2 % of cases), so their numbers are rough.

Settings chosen from this data, each on the aircraft with an odd address and checked on those with
an even one: `turn_decay`'s time constant (5 s) and dead band (0.5 deg/s), and `intent`'s speed
fade (10 s). Details in `.planning/phases/15-position-prediction/15-02-SUMMARY.md` and
`15-03-SUMMARY.md`. The window contains a moment where the replay starts again, so some flights
are scored twice.

## On the globe

`GET /api/predict/{icao}` ([docs/api.md](api.md)) gives the `intent` path from the newest stored
data. While the click panel is open, the globe draws it as an orange dashed line with points at
+30, +60 and +120 s, and the panel's "Prediction" section shows those positions with the typical
error from the table above and the autopilot's selected altitude and heading. Group 5's collision
cones still draw straight lines.

## Next

- Store the altimeter setting in `target_states`, so it need not be decoded again.
- Let Group 5's collision cones use `intent` instead of straight lines.
