#!/usr/bin/env bash
# Phase 6 soak test: both antennas of the recording, two database writers, for an hour (default).
# Every minute: each writer's memory (RSS) and `adsbt db health --json`. With FAULTS=1 it also
#   at 10 min stops PostgreSQL for 60 s      (globe unaffected, writers spool and catch up),
#   at 20 min kills the rx1 writer (kill -9) and starts it again 10 s later   (gap 'writer'),
#   at 30 min restarts the rx2 pipeline (readsb)                              (gap 'feed'),
# and at the end checks that no reception was stored twice.
#
# Needs: PostgreSQL up and migrated (docker compose up -d; adsbt db migrate), readsb on PATH
# (scripts/build-decoders.sh), the recording at data/iq/rx1_and_rx2.tar.gz (README.md).
#
#   scripts/soak.sh [SECONDS] [OUT_DIR]        e.g. FAULTS=1 scripts/soak.sh 3600 data/soak
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DURATION="${1:-3600}"
OUT="${2:-$ROOT/data/soak/$(date -u +%Y%m%dT%H%M%SZ)}"
FAULTS="${FAULTS:-0}"
ADSBT="$ROOT/backend/.venv/bin/adsbt"   # not `uv run`: the PIDs below must be the programs
export PATH="$ROOT/.tools/bin:$PATH"
mkdir -p "$OUT"
cd "$ROOT"
(cd backend && uv sync -q)

start_pipeline() { "$ADSBT" pipeline up "configs/$1.toml" >>"$OUT/pipeline-$1.log" 2>&1 & echo $!; }
start_writer() {
  local ant="$1" port="$2"
  "$ADSBT" db write --beast "127.0.0.1:$port" --site ohare --receiver pluto1 --antenna "$ant" \
    --surface-ref KORD >>"$OUT/writer-$ant.log" 2>&1 &
  echo $!
}
stop_all() {
  # writers first, so they store what they hold while the decoders still run
  for pid in "${W1:-}" "${W2:-}"; do [[ -n "$pid" ]] && kill -TERM "$pid" 2>/dev/null || true; done
  wait_gone "${W1:-}" "${W2:-}"
  for pid in "${P1:-}" "${P2:-}"; do [[ -n "$pid" ]] && kill -TERM "$pid" 2>/dev/null || true; done
  wait_gone "${P1:-}" "${P2:-}"
}
wait_gone() {  # started in $(...) subshells, so `wait` cannot see them
  for _ in $(seq 60); do
    local alive=0
    for pid in "$@"; do [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null && alive=1; done
    (( alive == 0 )) && return
    sleep 0.5
  done
}
trap stop_all EXIT INT TERM

P1=$(start_pipeline recording)
P2=$(start_pipeline recording-rx2)
sleep 5
W1=$(start_writer rx1 30005)
W2=$(start_writer rx2 31005)
echo "soak: ${DURATION}s, faults=$FAULTS, output in $OUT"
echo "elapsed_s,writer,rss_kb" >"$OUT/memory.csv"

t0=$(date +%s)
next_sample=0
db_down=0; w1_killed=0; p2_restarted=0
while :; do
  el=$(( $(date +%s) - t0 ))
  (( el >= DURATION )) && break
  if (( el >= next_sample )); then
    for w in "rx1:$W1" "rx2:$W2"; do
      rss=$(ps -o rss= -p "${w#*:}" 2>/dev/null | tr -d ' ' || true)
      echo "$el,${w%%:*},${rss:-}" >>"$OUT/memory.csv"
    done
    "$ADSBT" db health --json --json-dir data/live/json >>"$OUT/health.jsonl" 2>>"$OUT/health.err" || true
    next_sample=$(( next_sample + 60 ))
  fi
  if [[ "$FAULTS" == 1 ]]; then
    if (( el >= 600 && db_down == 0 )); then
      echo "fault: PostgreSQL stopped at ${el}s"; docker compose stop postgres >/dev/null; db_down=1
    elif (( el >= 660 && db_down == 1 )); then
      echo "fault: PostgreSQL started at ${el}s"; docker compose start postgres >/dev/null; db_down=2
    elif (( el >= 1200 && w1_killed == 0 )); then
      echo "fault: rx1 writer killed at ${el}s"; kill -KILL "$W1"; w1_killed=1
    elif (( el >= 1210 && w1_killed == 1 )); then
      W1=$(start_writer rx1 30005); echo "fault: rx1 writer restarted at ${el}s"; w1_killed=2
    elif (( el >= 1800 && p2_restarted == 0 )); then
      echo "fault: rx2 pipeline restarted at ${el}s"
      kill -TERM "$P2"; wait "$P2" 2>/dev/null || true; P2=$(start_pipeline recording-rx2)
      p2_restarted=1
    fi
  fi
  sleep 5
done

stop_all
trap - EXIT INT TERM
"$ADSBT" db health >"$OUT/health-final.txt" 2>&1 || true
docker exec adsb-postgres psql -U adsb -d adsb -At -F ' ' -c "
  SELECT 'receptions', count(*),
         'stored_twice', count(*) - count(DISTINCT (r.antenna_id, r.decoder_id, r.t_recv, m.dedup_key))
  FROM receptions r JOIN messages m ON m.message_id = r.message_id AND m.t = r.t;" \
  >"$OUT/duplicates.txt"
docker exec adsb-postgres psql -U adsb -d adsb -c "
  SELECT a.name AS antenna, g.reason, g.gap_start, round(EXTRACT(EPOCH FROM g.gap_end - g.gap_start)::numeric, 2) AS seconds
  FROM feed_gaps g JOIN antennas a USING (antenna_id) ORDER BY g.gap_start;" >"$OUT/gaps.txt"

echo "--- memory (KB): first and last sample per writer"
for w in rx1 rx2; do
  grep ",$w," "$OUT/memory.csv" | sed -n '1p;$p' | tr '\n' ' '; echo
done
echo "--- final health"; cat "$OUT/health-final.txt"
echo "--- duplicates"; cat "$OUT/duplicates.txt"
echo "--- gaps"; cat "$OUT/gaps.txt"
