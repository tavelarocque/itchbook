# m13: the book from a live feed

A recorded day of ITCH goes out as MoldUDP64 packets on two lines, and `itch-live` builds the book from them. The design, the checks and the measurements are in [docs/src/m13_live.md](../docs/src/m13_live.md).

```bash
cmake -S m13 -B build/m13 -G Ninja -DCMAKE_BUILD_TYPE=Release && cmake --build build/m13

build/m13/itch-live &
build/m13/itch-send --rate 2000000 --loss 0.05 --both 0.01 --swap 0.05 12302019.NASDAQ_ITCH50.gz
```

`itch-live` prints the checksums of the whole market in the format of `itch-book`, so `diff` tells whether anything went wrong on the way. `--from 09:30:00 --speed 1` plays the open as fast as it happened.

| File | What it is |
|---|---|
| `mold.hpp` | the packet format |
| `arbiter.hpp` | from two lines with holes to one stream without: no socket, no clock, no thread |
| `udp.hpp` | sockets, and the time at which the kernel got a packet |
| `itch_send.cpp` | the sender, its bad network and its repeats |
| `itch_live.cpp` | the receiver and the book, on one thread or two |
| `itch_burst.cpp` | how long messages would queue in front of a book that needs so many nanoseconds each |
| `mold_replay.cpp`, `ref/moldref.py` | the arbiter against a slow second one, on random bad networks |
| `ref/whole_way.py` | file, sockets, book: the same as from the file? |
| `test_feed.py`, `planted_bugs.py` | cases worked out on paper, and wrong lines that the checks must notice |
