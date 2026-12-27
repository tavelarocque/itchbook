# M13: the same book from a live feed

*itchbook design document, milestone 13, 26 December 2026. The picture of the day was added the same evening.*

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
- **A message that comes too early** means that something is missing. It is kept in a ring of 1,048,576 places, at the place that its number gives. Nothing is handed on past the hole, because a book is only right if every message is applied in order.

When there is a hole the arbiter first waits a moment, because the other line is probably about to fill it. Then it asks for a repeat. If nothing comes it asks again after 5 milliseconds, then after 10, 20 and 40, and after another 80 it gives up on the messages that it asked for, says which ones are lost and goes on. At first the patience did not grow and ended after 25 milliseconds. That was enough on a quiet machine. With two feeds at once a request needed 14 milliseconds to reach the server, all five answers came, and the first of them was 6 milliseconds too late. Delay grows with load, so a fixed limit fails just when much is going on. After a loss the book is wrong, and the program says so on its error output and in its exit code, and prints no more checksums. A book that is wrong and does not know it is worse than no book.

**One request, one packet.** A request may name a thousand messages, but MoldUDP64 answers it with a single packet that holds as many as fit, some 36. So when an answer has come and the hole is not closed, the next request goes out at once, without another wait. A large hole is filled one packet at a time, and that is slow on purpose. My first version had this wrong twice. It asked for everything that was missing, and `itch-send` answered with as many packets as that took. The first whole day never ended: the receiver had fallen behind once, the answer came in more than a thousand packets at once, part of it was lost because a socket was full, and it asked again while the rest was still on its way. After five minutes the sender did nothing but repeat. That is an old trap: whoever asks because he is overloaded gets more load. I then let a request name fewer messages, which cured the day, but the sender still did not do what the document of MoldUDP64 says. An outside review found that. With a server that follows the document, a receiver that had stood still for three seconds needed three minutes to get level again, because it waited its five milliseconds after every single packet.

**Not looking at the clock too early.** A program can fall behind for some milliseconds, and then the packets lie in its sockets and wait. If it finds a hole in such a moment and looks at the clock, it thinks that nobody has answered, although the answer may lie there unread. So it asks and gives up only when it is level with the feed, that is when the packet in its hands is less than a millisecond old or there is none.

**What it does not believe.** Packets of another session, damaged ones, and numbers that no day reaches are dropped. The last kind matters more than it seems. One stray packet with the right session and an absurd number used to make the receiver give up everything up to that number, and from then on each real message was old.

**No clock and no socket.** The class does not know the time and cannot send. The caller hands it packets together with the time, and sends the requests it asks for. That looks like a detail and it is the most useful decision here. Because of it, any story about a bad network can be written down as a list and played again, and it always ends the same way.

**One thread or two.** The simple program has one thread that receives and keeps the book. The other one has a thread that does nothing but empty the sockets into a ring, so that a slow moment of the book does not fill the kernel's buffer. Both are here, because which one is better is a question to measure.

## Coming late, and starting again

A receiver that starts ten minutes before the close has missed 399 million messages on 30 January 2020, and no repeat server gives that many again in time. The same is true after a loss that nobody can repeat. In both cases it needs a picture of the day as it is now, and the live messages from there on. NASDAQ has a service of its own for that, called [GLIMPSE](https://www.nasdaqtrader.com/content/technicalsupport/specifications/dataproducts/NQGlimpseSpecification.pdf), and `itch-send --pictures` does it the same way: over a TCP connection, in ITCH's own messages. First come the stocks with their trading states, then every order that is still there as an ordinary new order, and at the end a message 'G' with a number.

**The number is the whole trick.** It says which live message is the first that is not in the picture. The receiver opens the live lines first and asks for the picture second. While the picture is on its way it only puts the packets aside. When it is there, a new arbiter starts at the number and gets everything that waited. It drops what is older than the number, because to it those messages are repeats, and if something is missing after it, it asks. No second kind of logic is needed. Whoever does it the other way round, first the picture and then the lines, has a hole between the two and does not know it.

**The order of the orders matters.** A queue is a line of people, and a picture that lists them by number or by price loses who came first. The server writes the orders in the order in which they joined the book, so adding them one after the other gives every queue in the right order. An order that was replaced went to the back at that moment, so it stands where its last replacement put it. An order that was filled in part has only the shares that are left. NASDAQ's document does not say in which order GLIMPSE lists them, so with the real service this has to be asked first.

**The feed must not stop for it.** Writing out a million orders takes tens of milliseconds, and the picture may not change in between. The server makes a copy of its own process with `fork()`. The copy sees the memory as it was at that moment, and the system copies a page only when one of the two writes to it. So the copy can take its time, and a slow client holds up nobody.

Making the copy still takes some milliseconds, and more late in the day. So there is a second way. `itch-picture` is a program of its own that listens to the live lines like any receiver, keeps the state of the day and serves the pictures. While it copies itself it does not listen, the kernel keeps its packets for that moment, and the feed goes on. Its picture can be a moment behind the feed. That does no harm, because the receiver goes by the number and not by the time, and asks for what it has not heard itself. If a message is lost for good, `itch-picture` closes its door and ends. A wrong picture would spread to everybody who asks for one.

**A picture has no time of its own.** The checksums that this project compares are taken at fixed times of the day. A book that starts with a picture cannot give those from before, and it must not pretend to. So the book is not built when the picture comes. It is built at the first live message after it, whose time says which checksums are still ahead.

**After a loss for good** the receiver throws its book away and asks for a picture, instead of going on with a book that is wrong. The checksums from before the loss were right and stay. In the time between, there is no book. That is on purpose, because somebody who trades on it has to know.

What had come already behind the hole is kept, because the next picture may end just before it.

**Which pictures are refused.** A picture is as good as its number. If it belongs to another session, or its number is ahead of what the lines have sent for a whole second, then every live message would be dropped as old, and the book would look fine for ever. If it is older than the loss, it leads straight to the same hole again. In these cases, and if the server refuses, says nothing for two seconds or hangs up, the receiver asks again after 50 milliseconds, then after 100 and so on. After five times in a row it gives up, says so, and still reports the checksums from before.

**The last guard is the book itself.** On a right day every message fits: nothing is executed, withdrawn or replaced that is not there. The book counts such misfits, and NASDAQ's days have none. If a picture and the lines do not belong together in a way that no rule above has thought of, there are many at once. One of them is enough for exit code 3.

## How it is checked

1. **The arbiter twice.** `m13/ref/moldref.py` has a second one, written with dictionaries and sets. It runs in closed loop with a made-up sender, a network that loses, repeats, delays and damages packets, and a repeat server that is sometimes late or deaf. The fast one then gets the same packets at the same times and has to write the same log, line for line. What the log says is also compared with what was sent.
2. **The whole way.** A real day goes through `itch-send`, real sockets and `itch-live`, with a bad network in between. The checksums of the whole market have to equal those of `itch-book`, which reads the file and was compared with an independent Python book in M2.
3. **The picture twice.** `m13/ref/stateref.py` works it out a second time from Python's dictionaries, which remember the order in which things were put in, and the two have to be the same byte for byte. Then it logs in over TCP while the feed is running, and the picture has to be the one that belongs to its number. After that a receiver starts late with it, and another one loses messages for good and starts again. No checksum may differ from the file's.
4. **Planted bugs**, as always. The checks with real sockets run one at a time here, and a failure has to happen twice. Before a run counts, the program without a bug has to pass all checks three times. In the first version several checks ran side by side, and on a busy machine some of them fail without any bug.
5. **An outside review** by another language model, which read the first version with the task to break it.

## Where this differs from NASDAQ's documents

The packets, the login, the end of the picture and all message lengths are those of the documents ([MoldUDP64](https://m.nasdaqtrader.com/content/technicalsupport/specifications/dataproducts/moldudp64.pdf), SoupBinTCP 3.00, GLIMPSE 5.0). These things are not:

- **The login has no name and no password.** `itch-live` sends blanks, and there is no option for them.
- **The session is that of the first packet**, or of the picture. MoldUDP64 lets a receiver expect a certain session and stop if another one comes. Here packets of other sessions are dropped, and the program ends if nothing else comes for ten seconds.
- **The number at the end of the picture** is the first live message to use. GLIMPSE's document says so in the description of the message, and in its overview it speaks of the most recent order number instead. If it were the last message *in* the picture, a partial execution would count twice. This has to be asked before anybody connects to the real service, like the order of the orders.
- **All system events of the day** come first in the picture, then stocks, trading states, short sale rules, halts of single markets and orders. GLIMPSE does not say where some of these stand.
- **A message may have 62 bytes.** MoldUDP64 allows any length. The longest message of ITCH 5.0 has 50.

## How fast does it have to be?

`itch-burst` takes the nanosecond stamps of a real day. It lets every message arrive at its stamp and gives each the same time C to be handled, one after the other. Then it counts how long messages stand in line. C is the only thing that changes: 92 for this book, 315 for CppTrader's, and others around them.

**What I expect, written before the first run:**

1. The book is idle nearly all the time. At 92 nanoseconds it is busy for less than 1% of the trading day.
2. All the same, more than a quarter of all messages have to wait at 92, and more than half at 315.
3. The 99.9th percentile of the wait is above 10 microseconds at 92 and above 100 at 315. It grows by more than the factor of 3.4 between the two costs.
4. The worst wait of a day is above a millisecond at 92.

## What came out

*26 and 27 December 2026. All times are from one laptop (Apple M5 Pro, macOS) that somebody was using, over its loopback interface.*

**The book is the same.** The whole of 30 January 2020, 423,285,709 messages, went through real sockets at two million a second. On the way 2,006,194 packets were lost on one line and 265,879 on both, 5% were sent twice and 5% in the wrong order. The receiver asked 270,276 times for repeats, one packet for each, and got 5.5 million messages again. At times it was almost a tenth of a second behind, and that was its own fault, see below. In the end all 35 checksums of the whole market equal those from the file, and so does what is left at the close. 30 December 2019, with one thread, 268,744,780 messages and 173,361 packets lost on both lines, gave the same. These are the runs with the final code, on 27 December. The first version had done the same with a sender that answered in its own way.

A receiver that is behind needs room. With one packet for each request a hole fills more slowly than two million messages a second come in, so what comes meanwhile has to be kept. The receiver had room for 65,536 messages at first, and on 30 January that was not enough: it lost its place at message 59,579,140, fell out of what the sender remembers, and said so. Now there is room for a million, which is half a second at this rate and about a minute at the average rate of the trading hours.

| Check | Result |
|---|---|
| The arbiter against the slow one | 3,000 networks, the same log line for line |
| Made-up days over real sockets: five kinds of network, one of them multicast, then packets out of order and a receiver that starts late | the same as the Python book that read the file |
| Two whole days with a bad network | the same as `itch-book` |
| Nobody answers requests | the losses are counted and the program ends with code 3 |
| The same made-up days and the pictures with the address, undefined-behaviour and thread sanitizers | nothing reported. The thread sanitizer has to be told not to look for threads that never ended, because the copy of the sender has no reading thread and the tool takes that for one |
| The picture against the slow one | 48 pictures from six made-up days and 8 over TCP while the feed ran, byte for byte. Also the one after 20 million messages of 30 December 2019, with 1,681,261 orders |
| Receivers that start late with a picture, and receivers that lose messages for good some 17 times in a day | the book at the end and every checksum they give are the file's |
| Pictures that are refused, cut off, without an end or number, from another session, older than the loss, or ahead of the lines, and servers that say nothing | thrown away, and the next one is used. After five failures in a row the program gives up and says so. With two threads it first died there without a word, because the receiving thread was still running. A slow run under the thread sanitizer showed it, and now there is a test for it |
| Everything that reads bytes from the network, fuzzed with the address and undefined-behaviour sanitizers | it found one fault, a copy of nothing from nowhere in an empty message, which is harmless in practice and undefined by the language. Six of seven bugs planted for it were found within 40 seconds each, and the last after a seed was added |
| Planted bugs | 104 of 104 caught, on macOS and on Linux. The first run of the full list missed four. One of them did not compile and said nothing. For the others there are three more tests now: what waits behind a second hole when a loss is declared, a picture asked for just after the end of the day, and a packet that is full before its time is up |

**The first count of planted bugs was right, and its method was not.** It said 67 of 67. The checks ran two at a time, and the outside review showed that two of them side by side can fail without any bug, because a busy machine made the receiver lose patience. A bug can look caught that way when nothing has noticed it. So the review ran all 67 again one at a time, and each is caught for a reason that fits it. Of ten bugs that it planted itself, however, six went unnoticed: the made-up days had no short sale rules and no tracking numbers, nobody sent a message that cannot be read, and nothing looked at the kernel's stamp. The days have these things now, there are tests for the rest, and the patience grows.

**How long a packet takes** from the kernel to the book, three runs of each, middle values, no losses:

| | p50 | p99 | p99.9 | The longest |
|---|---|---|---|---|
| The open of 30 January 2020 at its real speed, one thread | 2.2 us | 6.6 us | 14.3 us | 0.8 ms |
| The same, two threads | 2.2 us | 7.6 us | 24.7 us | 1.0 ms |
| Two million messages a second, one thread | 3.5 us | 13.4 us | 41.0 us | 1.0 ms |
| The same, two threads | 3.8 us | 14.1 us | 39.2 us | 0.9 ms |

Packets that brought nothing new, which is every second one, are not counted. A second thread does not help. It costs the usual packet nothing or a third of a microsecond, and at the real speed the tail is longer with it in every run. It is there for the day on which the book has to do something slow, and one such thing was hidden here.

**I had blamed the operating system for my own checksum.** The first version of this table had 2 to 5 milliseconds in the column of p99.9, and I wrote that the system takes the thread off its core now and then. Tonight it was 46 to 60 milliseconds, in every run nearly the same, and an accident is not that regular. The reason is the checksum of the whole market that `itch-live` works out every half hour to be compared with the file. It goes through more than a million orders, and meanwhile the feed waits. Without it (`--every 2000`) the 60 milliseconds are 41 microseconds. The checksum is there to prove that the book is right, and it would not run in the thread that trades. The same goes for the tenth of a second by which the whole days were behind. Over the bad network the longest delay in the first 60 million messages is 63 milliseconds with the checksums and 1.2 without.

**The longest delay is one message.** It is close to a millisecond in every run, and that is too regular for an accident as well. A small program that times every message (`m13/results/slow_messages.cpp`) finds it: message 15,445,904, an ordinary new order at 09:30:15. It opens price level number 524,289. The book keeps its levels in one array that doubles when it is full, and 524,288 is a power of two. So this one order pays for copying half a million levels, sixteen seconds into the trading day. The same happens on 30 December 2019, at the same number of levels. The cure is to ask for enough room before the day begins, as the book already does for the orders. I tried it on a copy: with room for a million levels none of the first 60 million messages takes longer than 200 microseconds. It is one line in the engine, and the engine is frozen until M6 has run, so it waits. After the close there is one more, a withdrawal that takes 4 milliseconds. It is the last order of its page in the table of order numbers, the book gives the page back, and once in the day the system takes that as the moment to tidy up its memory. At that hour nobody minds.

**Where the 2.2 microseconds go.** The program notes when it asks for a packet, when it has it, and when the book is done:

| One thread, at the real speed of the open | p50 | p99 | p99.9 |
|---|---|---|---|
| The packet lies there before the program asks | 0.0 us | 2.6 us | 8.8 us |
| The call that fetches it | 1.7 us | 2.7 us | 6.9 us |
| The arbiter and the book | 0.4 us | 2.5 us | 6.6 us |

So three quarters of the time is the one call with which a program gets a packet from the operating system. The arbiter and the book together need 0.4 microseconds for a packet, which holds one or two messages at this speed. This is why trading firms let the network card write into the memory of the program and leave the system out. It would save more than any further work on the book. How much, I have not measured, because this laptop has no such card.

**How long to wait for the other line** is a choice between asking too often and standing still. With 1% of the packets lost on each line and 0.05% on both, a million messages a second, three runs of each, middle values:

| Wait before asking | Requests | p99 | p99.9 |
|---|---|---|---|
| none | 3,095 | 9.5 us | 36 us |
| 20 us | 2,572 | 10.0 us | 46 us |
| 100 us | 2,495 | 19.1 us | 131 us |
| 500 us | 2,484 | 430 us | 586 us |

I had set half a millisecond by feeling. It makes one packet in a hundred forty times slower and saves three requests in a hundred. The default is now 20 microseconds. Not waiting at all is even a little faster, and it costs a fifth more requests, for packets that were already on their way on the other line. On this machine the two lines are a few microseconds apart. In a data centre the right number is a little more than the usual distance between them, and that has to be measured there.

**Coming late on a real day.** 30 January 2020 at its real speed, over a good network. The receiver starts in the middle, gets a picture, and gives a checksum of the whole market every minute. All of them are the file's.

| Start | Orders in the picture | Size | The feed stood still for | The picture is there after | It is in the book, with the packets that waited, after |
|---|---|---|---|---|---|
| 09:30:10, one thread | 973,681 | 41.0 MB | 6.7 ms | 85 ms | 155 ms |
| 09:30:10, two threads | 973,681 | 41.0 MB | 8.7 ms | 91 ms | 161 ms |
| 15:50:10, one thread | 1,859,004 | 75.9 MB | 47.0 ms | 262 ms | 575 ms |
| 15:50:10, two threads | 1,859,099 | 75.9 MB | 64.3 ms | 381 ms | 845 ms |

While the book is being built, more packets pile up in the sockets or the ring, and it takes up to another half a second to work them off. Then the receiver is level with the feed. In these four runs it did not need a single repeat.

The other test is five and a half minutes around the open, in which now and then a packet is lost on both lines and the repeat server remembers nothing. With one thread there were 13 losses for good and 13 new books, with two threads 12 and 12. From asking for the picture to having it in the book took 35 to 97 ms before the open and 0.3 to 0.6 seconds after it. All five checksums, one a minute from 09:29 to 09:33, are the file's in both runs.

The first version had only the sender's own pictures, and `fork()` stopped the feed for up to 64 milliseconds late in the day. It copies no orders, but it has to copy the table of all memory pages, and that table grows with the day. `itch-picture` was built for that, and the same two starts were run with it. At 09:30:10 it did not listen for 4 milliseconds, and ten minutes before the close for 100, on a laptop with other work to do. The feed did not stop at all. Neither `itch-picture` nor the receiver lost a packet or needed a repeat, because the kernel kept what came meanwhile, and all checksums are the file's.

What is left is that half a second without a book is long, and nearly all of it goes into a million orders of stocks where nothing was lost.

**How fast does it have to be?** Three of my four statements were wrong for messages that come alone, each at its stamp.

| 30 January 2020, regular hours | 92 ns | 200 ns | 315 ns | 400 ns | 500 ns | 700 ns | 1,000 ns |
|---|---|---|---|---|---|---|---|
| The book is busy | 0.2% | 0.4% | 0.5% | 0.7% | 0.9% | 1.2% | 1.7% |
| Messages that wait at all | 1.1% | 1.7% | 6.6% | 7.9% | 8.7% | 10.1% | 14.2% |
| p99 of the wait | 92 ns | 200 ns | 328 ns | 800 ns | 1.9 us | 8.4 us | 651.3 us |
| p99.9 | 1.5 us | 3.4 us | 5.3 us | 6.8 us | 9.5 us | 25.5 us | 5.0 ms |
| The longest wait | 73.9 us | 160.6 us | 252.9 us | 321.2 us | 401.5 us | 574.1 us | 17.0 ms |

The other seven days look the same (`m13/results/`).

- **1. Idle nearly all the time:** right. At 92 nanoseconds the book works for 0.1 to 0.2% of the day.
- **2. More than a quarter wait at 92, more than half at 315:** wrong by a wide margin. It is 1.0 to 1.4% at 92, and 5.0 to 7.5% at 315.
- **3. The 99.9th percentile above 10 and 100 microseconds:** wrong. It is 1.4 to 2.1 and 4.7 to 7.6. It grows by the factor of 3.4 between the two costs, or a little more, and not by much more.
- **4. The longest wait above a millisecond at 92:** wrong. It is 0.02 to 0.07 milliseconds.

I had thought of a feed as a crowd that all arrives at once. The stamps say something else. About 1% of the messages have the very stamp of the one before. For all others there is hardly ever less than 170 nanoseconds between two of them, and in the busiest millisecond of a day some 2,000 messages come, one every 500 nanoseconds. So if every message came alone and at its stamp, a book faster than 170 nanoseconds would hardly ever have a queue.

From that I first concluded that being faster than this buys nothing, and that was wrong. An outside review took it apart, and it is right on every point.

**Much of the table is only multiplication.** On 30 January 804 messages carry stamps within one microsecond. The longest wait at 92 nanoseconds is 803 times 92, at 200 it is 803 times 200, and so on up to 400. The factor of 3.4 between two rows is the factor that I put in.

**Messages do not come alone.** They travel in packets, and all messages of a packet are there at the same moment. A second version of the experiment does that: the sender collects messages, and a packet leaves when the next one does not fit, or some microseconds after its first. How long NASDAQ really collects is in no public document, so three guesses stand side by side (30 January 2020, `itch-burst --delay`):

| The sender collects for | Messages in a packet | Messages that wait, at 92 ns | p99 of the wait at 20 ns | at 92 ns | at 315 ns | at 1,000 ns |
|---|---|---|---|---|---|---|
| nothing, the table above | 1.0 | 1.1% | 20 ns | 92 ns | 0.3 us | 0.65 ms |
| 5 us | 1.4 | 28.7% | 140 ns | 0.7 us | 2.5 us | 0.66 ms |
| 20 us | 2.0 | 49.8% | 460 ns | 2.1 us | 7.2 us | 0.66 ms |
| 50 us | 2.9 | 65.7% | 700 ns | 3.2 us | 11.0 us | 0.66 ms |

Now between a quarter and two thirds of all messages wait, as I had expected at first, and for another reason. And every nanosecond counts, also far below 92: the last message of a packet waits for all others in it. The other days look the same. At 5 microseconds 23 to 31% wait, at 50 it is 59 to 67%.

**Waiting is not what one pays for.** If two firms react to the same message, the faster one gets the trade, also when neither of them had a queue. A book that needs 223 nanoseconds less is earlier by 223 nanoseconds every time. The queue is what comes on top.

**What stands** is the cliff. A book that needs a microsecond for each message is busy for only 1 to 2% of the day, and still one message in a hundred waits for a tenth of a millisecond or more, on some days for more than a millisecond, whatever the packets look like. The average load says nothing. What counts is the rate in the worst few milliseconds, and a book has to be faster than that.

**What this leaves out.** Every message costs the same here. In life a few cost ten times as much, because the memory they need is far away (M3: 54 nanoseconds in the median, 517 at the 99th percentile), and 92 was measured on a book that never rests. One that is idle for most of the day finds less of its memory close by. NASDAQ also sells this feed in two versions, and the one for the fastest customers is not smoothed, so its bursts are sharper.

**What is still missing for a real feed.** After a loss for good the whole market is built again, although the message that is missing belonged to a single stock. One could go on with all others, but nobody knows which stock it was. And everything here ran on one machine, so nothing is known about a real network card.
