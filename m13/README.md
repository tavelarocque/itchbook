# m13: the book from a live feed

A recorded day of ITCH goes out as MoldUDP64 packets on two lines, and `itch-live` builds the book from them. The design, the checks and the measurements are in [docs/src/m13_live.md](../docs/src/m13_live.md).

```bash
cmake -S m13 -B build/m13 -G Ninja -DCMAKE_BUILD_TYPE=Release && cmake --build build/m13

build/m13/itch-live &
build/m13/itch-send --rate 2000000 --loss 0.05 --both 0.01 --swap 0.05 12302019.NASDAQ_ITCH50.gz
```

`itch-live` prints the checksums of the whole market in the format of `itch-book`, so `diff` tells whether anything went wrong on the way. `--from 09:30:00 --speed 1` plays the open as fast as it happened.

With `--pictures 127.0.0.1:26403` on both sides the sender also serves a picture of the day over TCP, and `itch-live` can be started at any time. If messages are lost for good, it builds its book again from a new picture. `itch-picture` serves the pictures from a program of its own. It listens to the same lines, so they have to be multicast groups:

```bash
LINES="--a 239.13.13.13:26400 --b 239.13.13.13:26401"
build/m13/itch-picture $LINES &
build/m13/itch-send $LINES --rate 2000000 12302019.NASDAQ_ITCH50.gz &
sleep 20; build/m13/itch-live $LINES --pictures 127.0.0.1:26403
```

| File | What it is |
|---|---|
| `mold.hpp` | the packet format |
| `arbiter.hpp` | from two lines with holes to one stream without: no socket, no clock, no thread |
| `udp.hpp` | sockets, and the time at which the kernel got a packet |
| `day_state.hpp` | the picture of the day: what somebody who comes late has to be told |
| `soup.hpp` | the picture over TCP, server and client |
| `lines.hpp` | the three sockets of a receiver |
| `itch_send.cpp` | the sender, its bad network, its repeats and its pictures |
| `itch_live.cpp` | the receiver and the book, on one thread or two |
| `itch_picture.cpp` | follows the feed and serves pictures of the day |
| `itch_burst.cpp` | how long messages would queue in front of a book that needs so many nanoseconds each |
| `mold_replay.cpp`, `ref/moldref.py` | the arbiter against a slow second one, on random bad networks |
| `itch_state.cpp`, `ref/stateref.py` | the picture against a slow second one, from files and over TCP |
| `ref/whole_way.py` | file, sockets, book: the same as from the file? |
| `fuzz/` | any bytes into everything that reads from a network (needs clang with libFuzzer) |
| `test_feed.py`, `planted_bugs.py` | cases worked out on paper, and wrong lines that the checks must notice |
