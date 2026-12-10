# data/

Local recordings, IQ files and run outputs. Everything here except this file is gitignored
(real captures and IQ files can be large: the professor's 13-minute IQ recording is about
7.5 GB). Small committed samples live in `fixtures/`.

Suggested layout: `data/recordings/<name>/` (obs.jsonl + manifest.json), `data/iq/<name>/`
(raw IQ plus its manifest, Phase 2), `data/scenarios/` and `data/suites/` (parked spoofing suite).
