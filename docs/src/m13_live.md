# M13: the same book from a live feed

*itchbook design document, milestone 13, 26 December 2026.*

## Why this milestone

Every number in this project so far comes from a file. A file has no holes, never comes too fast and waits for whoever reads it. A real feed does none of that. NASDAQ sends its messages in UDP packets, and UDP may lose them, repeat them or swap them. So the first question to anybody who says that his book is fast is what happens when a packet is missing.

M13 answers it. It plays a recorded day as a live feed, in the packet format that NASDAQ uses, over a network that can be made as bad as one likes. On the other side it builds the book from the packets and asks for what is missing. The test is simple to say: the book has to be the same as the one from the file, at every checksum.

It is engineering and no study of markets. There is no new claim about prices here, and the eight old days serve only as a load. This part of the project also needs no new days.

The second question is how fast a book has to be. M3 made it 3.3 times faster than CppTrader's. Whether that buys anything depends on how messages arrive. If they came evenly, 300 nanoseconds each would be plenty. They come in bursts.

## The packets

[MoldUDP64](https://m.nasdaqtrader.com/content/technicalsupport/specifications/dataproducts/moldudp64.pdf) is a thin layer. A packet starts with 20 bytes: the session, the number of the first message in it, and how many messages follow. Messages are numbered from 1 over the whole day. That number is everything a receiver has to go by. If a packet starts with 501 and the last message was 480, then 20 are missing.

Every packet is sent twice, on two lines called A and B that take different ways. Whoever listens to both loses a message only if it is lost on both. For that case there is a third address where one can ask for a repeat: so many messages, from this number on.

## The arbiter

The heart of it is a small class, `m13/arbiter.hpp`. It gets packets from both lines and hands on every message exactly once and in order.

- **The message we wait for** is handed on at once, straight out of the packet. This is the normal case, and nothing is copied.
- **A message we have had** is dropped. Half of all messages are of this kind, because of the second line.
- **A message that comes too early** means that something is missing. It is kept in a ring of 65,536 places, at the place that its number gives. Nothing is handed on past the hole, because a book is only right if every message is applied in order.

When there is a hole the arbiter first waits half a millisecond, because the other line is probably about to fill it. Then it asks for a repeat, and asks again every five milliseconds. After five times without success it gives up, says which messages are lost and goes on. From that moment the book is wrong, and the program says so in its last line and in its exit code. A book that is wrong and does not know it is worse than no book.

**No clock and no socket.** The class does not know the time and cannot send. The caller hands it packets together with the time, and sends the requests it asks for. That looks like a detail and it is the most useful decision here. Because of it, any story about a bad network can be written down as a list and played again, and it always ends the same way.

**One thread or two.** The simple program has one thread that receives and keeps the book. The other one has a thread that does nothing but empty the sockets into a ring, so that a slow moment of the book does not fill the kernel's buffer. Both are here, because which one is better is a question to measure.

## How it is checked

1. **The arbiter twice.** `m13/ref/moldref.py` has a second one, written with dictionaries and sets. It runs in closed loop with a made-up sender, a network that loses, repeats, delays and damages packets, and a repeat server that is sometimes late or deaf. The fast one then gets the same packets at the same times and has to write the same log, line for line. What the log says is also compared with what was sent.
2. **The whole way.** A real day goes through `itch-send`, real sockets and `itch-live`, with a bad network in between. The checksums of the whole market have to equal those of `itch-book`, which reads the file and was compared with an independent Python book in M2.
3. **Planted bugs**, as always.

## How fast does it have to be?

`itch-burst` takes the nanosecond stamps of a real day. It lets every message arrive at its stamp and gives each the same time C to be handled, one after the other. Then it counts how long messages stand in line. C is the only thing that changes: 92 for this book, 315 for CppTrader's, and others around them.

**What I expect, written before the first run:**

1. The book is idle nearly all the time. At 92 nanoseconds it is busy for less than 1% of the trading day.
2. All the same, more than a quarter of all messages have to wait at 92, and more than half at 315.
3. The 99.9th percentile of the wait is above 10 microseconds at 92 and above 100 at 315. It grows by more than the factor of 3.4 between the two costs.
4. The worst wait of a day is above a millisecond at 92.
