# Position Prediction (Phase 15)

Where will each aircraft be 10 s to 2 minutes from now? Before trying clever answers, we built a
fair way to score any answer against what the aircraft actually did, using the tracks stored in
the database.

```bash
uv run --project backend adsbt predict eval                      # last 15 minutes of stored data
uv run --project backend adsbt predict eval --until 2026-12-18T01:25:20 --minutes 15 --out data/predict/run1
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
| `kalman` | Constant-velocity Kalman filter over positions and velocities; also says how sure it is (95 % ellipse). |

Sources and formulas are in `backend/src/adsb_trust/predict/methods.py`. To add a method, write a
class with `name` and `predict` and list it in `METHODS`.

## Results on the O'Hare recording

15 minutes of the two-antenna recording (2026-12-18 01:10:20 to 01:25:20 UTC as replayed), 203
aircraft, 12,360 cases. Median and 95th percentile of the horizontal error:

| Ahead | last_position | dead_reckoning | turn_rate | turn_decay | kalman |
|------:|---:|---:|---:|---:|---:|
| 10 s | 1746 / 2907 m | 9 / 70 m | 9 / 68 m | **9 / 67 m** | 10 / 98 m |
| 30 s | 5081 / 8418 m | 38 / 484 m | 46 / 551 m | 39 / **423 m** | 41 / 498 m |
| 60 s | 10189 / 16758 m | 118 / 1549 m | 148 / 1984 m | 118 / **1425 m** | 125 / 1594 m |
| 120 s | 19589 / 33404 m | 341 / 5410 m | 451 / 6875 m | 345 / **5282 m** | 348 / 5492 m |

In turns (41 cases at 60 s): dead reckoning 1370 m median, `turn_rate` 3487 m, `turn_decay` 1029 m.

What this says:

- Dead reckoning is already good in straight flight. Most of what is left is **along** the track
  (85 m of the 118 m at 60 s): aircraft speed up after take-off and slow down on approach.
- Assuming a turn goes on (`turn_rate`) is worse than ignoring it: real turns end within seconds
  to half a minute. Letting the turn rate fade out helps in turns and costs nothing elsewhere.
- The Kalman filter's 95 % ellipse holds the truth only 82-91 % of the time, and about 20 % in
  turns: a constant-velocity model is too sure of itself when aircraft manoeuvre.
- Turns are rare in this window (about 2 % of cases), so their numbers are rough.

`turn_decay`'s time constant was the only value chosen from this data, on the aircraft with an odd
address, and checked on those with an even one (details in
`.planning/phases/15-position-prediction/15-02-SUMMARY.md`). The window contains a moment where
the replay starts again, so some flights are scored twice.

## Next

- Autopilot intent: the selected altitude and heading many aircraft broadcast (stored in
  `target_states`) say where a climb levels off and where a turn will stop.
- Speed changes along the track.
- `GET /api/predict/{icao}` and the predicted path on the globe for the clicked aircraft.
