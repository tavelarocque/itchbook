# M14: The backtester as a package

*itchbook design document, milestone 14, 29 December 2026*

## Why this milestone

M12 built a backtester that knows its real place in the queue. To use it, somebody had to clone this repository, build C++ with CMake, download several gigabytes from NASDAQ, turn them into another format and point Python at the right folder. Nobody does that to find out whether a tool is any good.

M14 makes it one command to install and one to see it work. It adds no result about markets. It also changes nothing in the simulator, and that was the hard condition: M12's files are frozen, because a registered test on new days will run on them.

## One simulator and not two

The obvious way to make a package is to copy the code into a folder with the layout that Python likes. Then there are two simulators. Someone repairs a bug in one of them, and from that day on the package and the study no longer say the same.

So `python/` contains no simulator, only a thin layer in front of it. Its `CMakeLists.txt` adds the folder `m12/` as it is, builds two of the programs named there, and installs three files: the library, the reader and `itchsim.py`. M12's Python file looks for its library two folders up, in `build/m12`. The package installs the files in the same places relative to each other, so that line works without a change. A test compares the installed Python file with the one of the study, byte for byte.

There is one place where this does not work. PyPI wants a source archive, and an archive holds only what lies under `python/`. `scripts/gather.py` therefore copies the package and the frozen files into an empty folder and makes the archive there. The copy lives inside the archive and never in the repository.

## Questions asked first

M12's Python file was written for the person who wrote it. Someone new makes other mistakes, and many of them were taken without a word. I found some by trying things. The better list came from two outside reviews, made by a language model in the role of a stranger: it got the README and nothing else, wrote some strategies, and only then read the code. The second one saw the repaired package and did not know the first.

- **Half a cent.** `sim.bid + 1` looks like "one better" and is a hundredth of a cent. An order there stood alone at a price that nobody can use, in front of the whole queue. On the made-up day this turned the loss of a simple maker, 168 dollars, into a profit of 648. A tool that exists to stop backtests from inventing a better place must not hand one out itself.
- **Unsigned numbers.** NASDAQ's prices and sizes are unsigned, and the tables kept them so. In unsigned numbers 100 - 200 is 4,294,967,196. The obvious line that adds up a position from the fills gave four trillion shares instead of 147.
- **Time in seconds.** `run(until=36_000)` lay in the past, so nothing happened, and a loop around it never ended.
- **Time since 1970.** That is what pandas gives. It lay after the end of the day, so the whole day ran at once and nobody complained.
- **The place of an order on its way.** `order.ahead` was 0 until the order had arrived, which reads like the front of the queue.

The frozen file cannot change, so `_sim.py` puts a thin class in front of it. It refuses what cannot be meant, with a sentence that says what is wrong, and gives tables with signed numbers. Every fill is still decided by the frozen code, and a test compares all fills and orders of both. A price between two cents is refused only if the stock was not quoted in such prices that day, because half cents are coming.

Such a layer has faults of its own, and the second review found them. It stopped a program that sent 1,500 orders at one moment, because it took that for a loop that is stuck. And `worth()`, which it adds, went through all quotes since the morning each time. On one day of QQQ, asked at every change of price, that took 88 seconds instead of 0.6.

It paid at once. My own demonstration asked for a time that had passed whenever an order had rested for longer than a minute. So it said one order a minute, and in a quiet stock it sent hundreds in a row.

## One file for every Python

Compiled packages usually need one build for each version of Python, because they use Python's own C interface. M12 uses `ctypes` instead: the library has plain C functions and does not know that Python exists. That was chosen for M12 because it is short. Here it pays a second time. One file per system serves every Python from 3.11 on.

The price of `ctypes` is that the two sides have to agree on the layout of the data by hand. If a field moves in C++, Python reads nonsense and nobody complains. M12 checks this with a slow second version, and that check runs against the installed library too.

## Reading a file, and what goes wrong

`read(file, "AMD")` starts M12's reader as a program of its own, in a temporary folder, and loads what it wrote. A program of its own is less elegant than a function in the library. But the reader is frozen as a program, and a damaged file can only bring down that program and not the notebook of the person who opened it.

Most of the new code is about mistakes, because a stranger makes them first. A download that broke off, a table in CSV, a name in small letters, a stock that had another name that day: each gives one sentence that says what is wrong. With `out=` the days are kept, and they are written in a temporary folder beside their final place and moved at the end. A file that exists is therefore whole. It does not know its date, so a second day does not replace the first unless one says so.

One case has no certain answer. If an unpacked file was cut exactly between two messages, nothing in it is damaged. Only the message that closes a day is missing, so `read` looks for it and gives a warning.

One mistake was mine. On a Mac `T.ev` and `t.ev` are the same file, so asking for both ended in an error about a file that cannot be renamed. The two old days that I looked at have 8,915 and 8,713 names, none with a small letter. So small letters are now refused.

## A made-up day

The package cannot contain NASDAQ's data, not even a little of it. So it makes up a day: one stock at 20 dollars, a spread of mostly one cent, 195,544 messages. They are written in NASDAQ's format and then read by the same reader as a real file.

Three decisions deserve a word.

**What it copies from real days.** In the made-up day most cancellations come from the back of the queue. The chance that a cancelled order stood in the first part r of the queue is r to the fifth power, which is close to what M4 measured. This is put in by hand, and it is what makes the guess wrong. The demonstration therefore proves nothing about markets, and it says so in its first line. What it shows is the mechanism.

**Prices jump.** In my first version a simple strategy that bids at the best price and offers at the best price made money. On the real days it loses. The reason was that nothing ever happened to the price except by chance, so resting orders earned the spread for nothing. A demonstration that shows an easy profit teaches the wrong thing. Now the price jumps now and then, through one to three prices at once. That was changed once, and nothing was tuned afterwards.

**The same day everywhere.** A seed gives the same bytes on every machine, so the numbers in the README can be tested. That is less natural than it sounds. Logarithms and powers may differ in the last digit between two systems, and one digit would shift every message after it. The generator only adds, multiplies and compares, and it uses only `random()`, the one function whose sequence Python promises to keep. The power of five is the largest of five random numbers.

## How it is checked

| Check | Result |
|---|---|
| The package against the repository, AMD, T and QQQ on eight old days, 10 queues and 3 rules each | 720 runs, every fill and every order the same |
| M12's tests of the simulator, on the installed library | 27 of 27 |
| M12's slow second version, on the installed library | 360 runs, no differences |
| Reading T and AMD of 30 January 2020 | the same bytes as the files of the study |
| The made-up day on an ARM Mac and on an Intel-type Linux machine | the same bytes for four seeds |
| `tools/itchref`, the independent parser, on a made-up day | no unknown and no bad message |
| 119 tests of the package on the Mac, Python 3.11 to 3.15, from the ready-made file and from the archive | all pass |
| The same on Linux, Python 3.11 to 3.14, from the ready-made file | all pass |
| The README | its code runs, and the output it shows is compared with the real one |
| A stranger with nothing but the README, twice | 19 findings and then 11, all settled here except two about how M12 words things |
| Wrong lines planted in the package | 107 of 107 noticed. At first 7 of 59 were missed, later 2 of 82, and of 17 that the second review planted 14. Tests were added for them |

The first comparison failed at first, on every run. The table of orders has a few unused bytes that C++ never sets, and I had compared those too. Every number was the same.

## Limits

There is no version for Windows, because M12 names its library as Linux and the Mac do. The ready-made file for the Mac was built for macOS 11 and later, and has only run on one Mac with a newer system. Everything that M12 cannot do, the package cannot do either: the market does not notice the orders, there is one exchange, and there are no auctions and no fees.
