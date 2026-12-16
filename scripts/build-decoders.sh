#!/usr/bin/env bash
# Build the off-the-shelf decoders at pinned commits (no SDR drivers: they read IQ from a file,
# stdin or a FIFO). Used by CI and for local runs.
#
#   scripts/build-decoders.sh [readsb|dump1090-fa|all] [PREFIX]   (default: all .tools)
#
# Binaries land in PREFIX/bin; add it to PATH (CI does). Build dependencies on Debian/Ubuntu:
#   sudo apt-get install -y build-essential git pkg-config libzstd-dev zlib1g-dev libncurses-dev
#
# Sources:
#   readsb, wiedehopf, GPL-3.0, https://github.com/wiedehopf/readsb (v3.16.22, commit 5a43f40);
#   dump1090-fa, FlightAware, GPL-2.0-or-later, https://github.com/flightaware/dump1090
#   (master, commit 465e063). Both checked out and built on 2026-12-11.
set -euo pipefail

READSB_REPO=https://github.com/wiedehopf/readsb
READSB_COMMIT=5a43f40744ebbaf7f79f7ce9878f614a45609270
DUMP1090_REPO=https://github.com/flightaware/dump1090
DUMP1090_COMMIT=465e06330372ab0586a6a5063c66b60a8750f2b6

what=${1:-all}
prefix=$(mkdir -p "${2:-.tools}" && cd "${2:-.tools}" && pwd)
mkdir -p "$prefix/bin" "$prefix/src"
jobs=$(nproc 2>/dev/null || sysctl -n hw.ncpu)   # Linux, macOS

fetch() {  # repo commit dir
  if [ ! -d "$3/.git" ]; then
    git init -q "$3"
    git -C "$3" remote add origin "$1"
  fi
  git -C "$3" fetch -q --depth 1 origin "$2"
  git -C "$3" checkout -q --force FETCH_HEAD
}

if [ "$what" = readsb ] || [ "$what" = all ]; then
  fetch "$READSB_REPO" "$READSB_COMMIT" "$prefix/src/readsb"
  make -C "$prefix/src/readsb" -j"$jobs" RTLSDR=no >/dev/null
  install -m 755 "$prefix/src/readsb/readsb" "$prefix/bin/readsb"
fi
if [ "$what" = dump1090-fa ] || [ "$what" = all ]; then
  fetch "$DUMP1090_REPO" "$DUMP1090_COMMIT" "$prefix/src/dump1090"
  make -C "$prefix/src/dump1090" -j"$jobs" \
    RTLSDR=no BLADERF=no HACKRF=no LIMESDR=no SOAPYSDR=no dump1090 >/dev/null
  install -m 755 "$prefix/src/dump1090/dump1090" "$prefix/bin/dump1090-fa"
fi
echo "built into $prefix/bin"
