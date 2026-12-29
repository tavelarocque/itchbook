#!/bin/sh
# Keep the recorder running until TIME, also after a crash: sh m16/record.sh DIR TIME PAIR...
# On a Mac it also keeps the machine awake. A closed lid still puts a laptop to sleep, and that is a gap.
dir=$1; until=$2; shift 2
cd "$(dirname "$0")" || exit 1
mkdir -p "$dir"
stop=$(node -p "Math.floor(Date.parse('$until') / 1000)")
command -v caffeinate >/dev/null && caffeinate -i -w $$ &
trap 'kill $child; wait $child; exit 0' INT TERM
while [ "$(date +%s)" -lt "$stop" ]; do
  node record.mjs --out "$dir" --until "$until" "$@" >>"$dir/record.log" 2>&1 & child=$!
  wait $child
  sleep 5
done
