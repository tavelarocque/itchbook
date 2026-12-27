#!/bin/zsh
# latency.sh FILE [BUILD]: how long a packet takes from the kernel to the book, three runs of each. latency.txt has the
# output for 30 January 2020. latency_with_checksums.txt is the same without --every 2000, see docs/src/m13_live.md.
F=$1; B=${2:-build/m13}
one() { # name, threads, send options, live options
  w=(--a 127.0.0.1:27400 --b 127.0.0.1:27401 --repeats 127.0.0.1:27402)
  $B/itch-live $w --threads $2 ${=4} > /tmp/lat.out 2> /tmp/lat.err & l=$!
  sleep 0.5
  $B/itch-send $w --linger 1 ${=3} $F 2> /tmp/lat.send; wait $l; e=$?
  echo "== $1, threads $2, exit $e, $(uptime | sed 's/.*load/load/')"; grep -A4 "million\|lost on" /tmp/lat.send; grep -v listening /tmp/lat.err
}
# The checksum of the whole market every half hour is ours, not the feed's. --every 2000 = none.
N="--every 2000"
for k in 1 2 3; do for t in 1 2; do
  one "two million a second, no checksums" $t "--rate 2000000 --max-messages 60000000" "$N"
  one "open at real speed, no checksums" $t "--from 09:30:00 --speed 1 --until 09:32:00" "$N --measure-from 09:30:00"
done; done
for k in 1 2 3; do for w in 0 20 100 500; do
  one "wait $w us" 1 "--rate 1000000 --max-messages 40000000 --loss 0.01 --both 0.0005" "$N --wait $w"
done; done
echo done
