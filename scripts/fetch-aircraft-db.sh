#!/usr/bin/env bash
# Fetch the aircraft database readsb uses for registration and type (the `r` and `t` fields
# of aircraft.json, which the globe uses to pick a 3D model). Not committed: it is large and
# its README states no license. Saved as data/aircraft-db/aircraft.csv.gz (data/ is ignored).
#
#   scripts/fetch-aircraft-db.sh [DEST_DIR]
#
# Sources:
#   tar1090-db, wiedehopf, "csv" branch, https://github.com/wiedehopf/tar1090-db/tree/csv
#   (built from the Mictronics aircraft database, https://www.mictronics.de/aircraft-database/);
#   format: icao;registration;type;flags;description;year;owner (readsb --db-file help).
set -euo pipefail
dest=${1:-data/aircraft-db}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
git clone -q --depth 1 -b csv https://github.com/wiedehopf/tar1090-db "$tmp/db"
mkdir -p "$dest"
cp "$tmp/db/aircraft.csv.gz" "$dest/aircraft.csv.gz"
git -C "$tmp/db" log -1 --format='tar1090-db csv %H %cs' > "$dest/VERSION"
echo "$(cat "$dest/VERSION") -> $dest/aircraft.csv.gz"
