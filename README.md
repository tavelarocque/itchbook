# itchbook

[![ci](https://github.com/tavelarocque/itchbook/actions/workflows/ci.yml/badge.svg)](https://github.com/tavelarocque/itchbook/actions/workflows/ci.yml)

A C++20 engine that rebuilds NASDAQ's full order-by-order (L3) book from real TotalView-ITCH 5.0 trading days.
It is then used as ground truth for three microstructure studies:

1. How wrong are standard L2 queue-position models, measured against the true L3 queue?
2. Do deep order-book models beat a simple order-flow-imbalance baseline after costs?
3. Does the order-driven volatility framework of Maitrier and Bouchaud (2026) hold out of sample on NASDAQ data? This one is pre-registered.

Later milestones ask when a resting order should be cancelled (M7 to M10), what it costs a backtest to guess the place in the queue (M12), whether the book stays right when it is built from a live feed that loses packets (M13), and whether the queue results hold on a second exchange (M16: they do not hold as they are).

**At a glance**

- **Engine.** It replays a full NASDAQ day of 423 million messages at 92 ns per message on one core. That is 3.3× faster than CppTrader's equivalent order-by-order book, measured on the same file and machine. Its output is byte-identical to an independent Python implementation, checked at 35 times of day.
- **Queue study.** On NASDAQ, across 7.5 million tracked orders, 85% of cancelled volume came from *behind* the order, not ahead of it. The pro-rata assumption behind common L2 backtest models is far too optimistic. Behind 10–24 orders, one in six of its simulated fills never happened. This is a fact about NASDAQ and not about queues in general: see the second exchange below.
- **Forecasting study.** Seven trading days, 20 symbols, strictly out-of-time test days. DeepLOB beats a ridge regression on multi-level order-flow imbalance (OFI) on macro-F1, 0.47–0.53 against 0.43–0.45. But at a one-tick spread, where most decisions fall, both models' edge is only 0.08 to 0.19 ticks per trade, and a round trip costs 1.6 ticks: one tick of spread plus 0.6 ticks of taker fees. So neither model finds a single profitable trade after costs.
- **Pre-registered volatility study.** An out-of-sample test of Maitrier and Bouchaud (2026) on 8 NASDAQ days, registered on [OSF](https://osf.io/z4t7x) with the code frozen at a tag before the held-out confirmation stocks were used. Of 8 pre-registered tests, Holm rejects one prediction (P-F) in both tick-size bins where it was tested; the other three are not rejected. The confirmatory run is reproduced bit for bit.
- **Resting orders, exploratory.** Cancelling when the queue imbalance turns avoids 74% of the losing fills of an order at the back of the queue, and 75% of its other fills. At the front it is 70% and 61%. In both places it does no better than a rule that watches only its own queue. These are old days, and nothing here is confirmed on new ones yet.
- **Backtester, exploratory.** It knows the real place of every simulated order in the queue. The usual guess, that cancellations are spread evenly over the queue, makes a simple market maker on NASDAQ look 0.033 ticks a share better than it is, and one that leaves on a signal 0.063 better. Both are below the 0.10 ticks set beforehand as the size that matters.
- **Live feed.** The same book from MoldUDP64 packets over real sockets on one machine. A whole day at two million messages a second, with 265,879 packets lost on both lines, ends in the same book as the file at all 35 checksums. A receiver that starts late or loses a message for good gets a picture of the day over TCP and builds its book from that.
- **Second exchange.** Two predictions for Bitstamp were published before the three study days began, and both failed. In the main pair, USDT/USD, 30 to 35% of what was withdrawn stood ahead of an order in the middle of its queue, against 4 to 5% on NASDAQ and a prediction of less than 25%. And the usual guess made the market maker look slightly worse there, not better.

## Try it

The backtester installs on its own and brings a made-up day, so nothing has to be downloaded:

```bash
pip install "git+https://github.com/tavelarocque/itchbook#subdirectory=python"
python -m itchbook
```

It follows one order through the queue and shows how many shares are really ahead of it, next to what a backtest on price-level data would guess. [How to use it](python/README.md), with your own strategy or a real day from NASDAQ. It needs Linux or macOS, Python 3.11+ and a C++20 compiler.

## Walkthroughs

Each milestone has a walkthrough that explains the method and every design choice:

| Walkthrough | Covers |
|---|---|
| [M0 Setup](docs/m0_setup.pdf) | build, CI, sanitizers, test and fuzz tooling, data integrity |
| [M1 Parser](docs/m1_parser.pdf) | zero-copy ITCH 5.0 views, streaming gzip, verification against an independent parser |
| [M2 Book](docs/m2_book.pdf) | the L3 reference book and its whole-market cross-check |
| [M3 Performance](docs/m3_performance.pdf) | `FastBook`, each optimisation step, the CppTrader benchmark |
| [M4 Queue study](docs/m4_queue.pdf) | L2 queue-position models against the true L3 queue |
| [M5 Forecasting](docs/m5_forecasting.pdf) | DeepLOB and an order-flow model against an OFI baseline, after costs |
| [M7 Warning](docs/m7_cancel.pdf) | does the queue imbalance warn a resting order in time, against two controls |
| [M8 Place](docs/m8_place.pdf) | the same warning at five places in one queue, and what the front is worth |
| [M9 Cancels](docs/m9_cancels.pdf) | the places that real owners gave up, against places that look the same, with three corrections |
| [M10 Followers](docs/m10_follow.pdf) | whether the rest of the queue should follow |
| [M12 Simulator](docs/m12_simulator.pdf) | a backtester with the real place in the queue, and what guessing it does to a market maker |
| [M13 Live feed](docs/m13_live.pdf) | MoldUDP64 with losses, the picture of the day over TCP, and how fast a book has to be |
| [M14 Package](docs/m14_package.pdf) | the backtester with one command, one simulator for package and study, a made-up day that is the same everywhere |

## Status

| Milestone | What | State |
|---|---|---|
| M0 | Build, CI, sanitizers, test/bench/fuzz tooling, data scripts | done |
| M1 | ITCH 5.0 parser: zero-copy views of all 23 message types, bounded-memory gzip streaming | done: 423,285,709 messages on 01302020, identical to the independent reference and the published counts |
| M2 | L3 book (`ReferenceBook`, `itch-book`) | done: 0 orphans on 01302020, empty book at close, whole-market checksums identical to the independent Python book at 35 times of day |
| M3 | Optimised engine (`FastBook`), identical output, benchmarked against CppTrader on the same file and machine | done: byte-identical to the M2 book on 01302020; 92 ns/message vs about 315 for CppTrader's L3 book on one pinned Xeon core |
| M4 | Research 1: how wrong are L2 queue-position models against the L3 truth? | done: cancellations come overwhelmingly from behind (15% of cancelled volume ahead; 4–5% at mid-queue vs 50% under the uniform model); same-price replaces move 6.6% of the queue ahead invisibly; behind 10–24 orders the uniform model's fills are 83% real, the pessimistic model's 99% real but it misses 56% of real fills |
| M5 | Research 2: deep LOB models vs an OFI baseline, after costs | done: DeepLOB beats ridge-on-OFI on macro-F1 (0.47–0.53 vs 0.43–0.45) mainly by predicting "no move"; ridge calls direction as well or better; a deep model on OFI does no better than DeepLOB; none of the three has a profitable trade after the spread and the $0.003 taker fee, against up to 7.6 ticks/trade available to perfect foresight. Both deep models were trained until validation performance stopped improving |
| M6 | Passive orders: do the M5 forecasts still pay once an order has to be filled, and how much does the fill rule change the answer? | registered on [OSF](https://osf.io/x4e3f) with plan and code frozen at the tag `m6-prereg-freeze-v3`; the five test days have not been downloaded or run. [Plan](docs/src/m6_registration.md), [design and pilot](docs/src/m6_passive.md) |
| M7 | Does cancelling on a turn of the queue imbalance avoid the bad fills? Exploratory, 8 old days | done: it avoids 74% of losing fills and 75% of the others, and does no better than a rule that watches only its own queue (0.004 ticks [-0.003, 0.012], where positive means the signal did worse). [Study](docs/src/m7_cancel.md) |
| M8 | The same signal for an order at five places in the queue. Exploratory | done: at the front the signal begins to separate (70% of losing fills against 61% of the others), as it also does in made-up markets without information, and the own-queue rule still does as well. The extra shares that only the front gets earn 0.89 ticks, the shared ones lose 0.36. [Study](docs/src/m8_place.md) |
| M9 | What were real owners escaping when they withdrew from the best price? Exploratory | done: a place given up quietly is worth 0.016 ticks a share less than a matched ordinary place [-0.020, -0.012] on eight days, and 0.008 less under stricter fill rules. The size set beforehand as the one that matters is 0.02. This is a pattern and no proof of knowledge: a made-up market in which owners leave at random and trades come in runs gives 0.013. [Study](docs/src/m9_cancels.md) |
| M10 | Should the rest of the queue follow? Exploratory | done: nothing speaks for it. A millisecond later another place in the queue is worth 0.011 ticks less [-0.016, -0.006], about half of the size that matters, and 0.005 less under stricter fill rules, which cannot be told from zero. [Study](docs/src/m10_follow.md) |
| M11 | Do two results of M7 to M10 hold on thirteen new days? | plan and code frozen at the tag `m11-prereg-freeze-v1`; not run. Claim 1: a warning in the book is worth next to nothing more than watching your own queue. Claim 2: places that owners give up quietly are worse than places that look the same. A made-up market in which nobody knows anything would pass claim 2 as well, and the plan shows how often. [Plan](docs/src/m11_registration.md) |
| M12 | A backtester with the real place in the queue, and what guessing it costs. Exploratory | done: a uniform guess makes a simple market maker look 0.033 ticks a share better than it is [0.020, 0.045], and one that leaves and comes back on a signal 0.063 better [0.036, 0.089]. Leaving costs that maker 0.055 ticks a share, and the guess hides about half of that. All of this is below the 0.10 ticks set as the size that matters. Over 160 stocks with a one-tick spread the error grows with the queue, up to 0.12, and each stock's average profit per share lies between the uniform and the pessimistic backtest. Checked against a slow second version, M8's fills and hftbacktest. [Study](docs/src/m12_simulator.md), [how to use it](m12/README.md). Two claims from it wait for the same thirteen new days, frozen at the tag `m12-prereg-freeze-v1` and not run: [plan](docs/src/m12_registration.md) |
| M13 | The same book from a live feed: MoldUDP64 packets on two lines, with losses, repeats and requests for what is missing | done: a whole day, 423,285,709 messages at two million a second with 265,879 packets lost on both lines, ends in the same book as the file at all 35 checksums. A packet takes 2.2 us from the kernel to the book in the median at the real speed of an open, on a laptop. 1.7 of them are the call that fetches it from the operating system. At 1,000 ns a message a book would be busy for only 1 to 2% of a day, and still one message in a hundred would wait for more than 0.1 ms. Whoever comes late or loses a message for good gets a picture of the day over TCP, as from NASDAQ's GLIMPSE: at 09:30:10, with 973,681 orders, the book stands 0.16 s after asking. [Design and results](docs/src/m13_live.md), [how to use it](m13/README.md) |
| M14 | The backtester of M12 as a Python package, with a made-up day to try it on | done: installs with one command on Linux and macOS and changes nothing in the simulator. 720 runs on eight old days give the same fills and orders as the version of the study. [Design](docs/src/m14_package.md), [how to use it](python/README.md) |
| M16 | Do the queue results of M4 and M12 hold on another exchange? Bitstamp, every order of six pairs on three days | done: no, not as they are. Both predictions, public before the first day, failed for USDT/USD. Share of the withdrawn amount that stood ahead of an order in mid-queue: 0.32, 0.30 and 0.35, predicted below 0.25, an even guess says 0.5. Error of the even guess for a market maker: -0.02, -0.05 and -0.10 ticks, predicted above zero. Three days at the end of a year, no error bars. [Plan and results](docs/src/m16_second_exchange.md) |
| Research 3 | Pre-registered out-of-sample test of Maitrier and Bouchaud (2026) on 8 NASDAQ days | done: registered on OSF (osf.io/z4t7x); one 8-test Holm family; P-F rejected in Q-T1 and Q-T3; P-V, P-R and P-M not rejected; the run reproduces bit for bit |

## Performance

Full day 01302020 (423,285,709 messages, 12.95 GB uncompressed). The time is total processing time divided by total messages, with input read on the measured thread. The AWS m7i.2xlarge runs (Xeon Platinum 8488C) were pinned to one core with interleaved rounds. Raw output is in `results/`.

| Engine | Book | Xeon 8488C, ns/msg | MacBook Air M2, ns/msg |
|---|---|---|---|
| CppTrader `market_manager` | L3, time priority | 309–321 | 224–254 |
| CppTrader `market_manager_optimized` | aggregated levels only; 16 GB order array | 75–82 | can't run (8 GB RAM) |
| itchbook `ReferenceBook` (M2 oracle) | L3, time priority | 336–356 (two runs) | |
| **itchbook `FastBook`** | L3, time priority | **91–97** | **89–97** |

Per-update latency on the Xeon (rdtsc, with the 12.5 ns timer cost included): p50 54 ns, p99 517 ns, p99.9 743 ns.
The order index peaks at 1.96 GB.
`docs/m3_performance.pdf` explains each design step, including why software prefetching ended up off by default.

```bash
scripts/bench_cpptrader.sh 01302020 3     # builds CppTrader at a pinned commit and runs both, interleaved
scripts/bench_prefetch_ab.sh 01302020 3   # what each prefetch stage is worth
```

## Research 1: L2 queue models against the L3 truth

`itch-queue` follows 1 in 16 orders that join the best bid or ask behind other orders during regular hours (4.6 million on 01302020).
At every trade print at their price, it compares each L2 model's estimate of the shares ahead with the true count from the L3 book.
The truth was checked against the book's own queue walk at all 1.4 million evaluation points over the two days, with no failures.
The models include hftbacktest's (`RiskAdverseQueueModel` and `ProbQueueModel` with its power, log and `PowerProbQueueFunc3` functions), plus one calibrated on the other trading day.

| Model (01302020) | Mean error / queue at entry | Fill precision, queue 10–24 | Fill recall, queue 10–24 |
|---|---|---|---|
| pessimistic | 0.076 | 98.9% | 43.7% |
| uniform (pro-rata) | 0.118 | 83.4% | 85.7% |
| hftbacktest power2 | 0.105 | 91.9% | 80.8% |
| hftbacktest front3 (r³) | 0.081 | 96.8% | 63.1% |
| calibrated on 12302019 | 0.075 | 97.5% | 57.1% |

```bash
scripts/queue_study.sh 16                                          # both days, both passes (~6 min on an M2 Air)
uv run --group analysis tools/queue/analyze.py --data ~/CODE/itch-data/m4 --days 12302019 01302020
```

`docs/m4_queue.pdf` has the method, the figures and the limits of the study.

## Research 2: deep order-book models against an order-flow baseline

`itch-lob` records a 250 ms grid of book features for 20 symbols over seven NASDAQ days (2019–20): the top 10 levels per side, multi-level OFI accumulated over every book event, and aggressor-signed volume.
The universe was fixed on the first day, before any other day was looked at.
Models are trained on four days, every choice (penalty, thresholds, early stopping) is made on a fifth, and they are scored once on the last two.

| Test days (12302019, 01302020) | Ridge on multi-level OFI | DeepLOB | Deep model on OFI |
|---|---|---|---|
| Macro-F1, 1 s / 5 s / 30 s | 0.43 / 0.45 / 0.43 | 0.47 / 0.53 / 0.51 | 0.43 / 0.53 / 0.49 |
| Direction right when it calls a move, 1 s | 62.7% | 55.7% | 53.6% |
| Edge per trade before costs (ticks), 1 s / 5 s / 30 s | 0.14 / 0.25 / 0.23 | 0.11 / 0.21 / 0.43 | 0.14 / 0.33 / 0.39 |
| Profitable taker trades after spread and fee | none | none | none |

Perfect foresight earns 1.1 / 2.6 / 7.6 ticks per trade after the same costs.

`docs/m5_forecasting.pdf` has the method, the results and the limits.

```bash
scripts/m5_prepare.sh          # rank day 1, fix the universe, extract features, fit the ridge baseline
scripts/m5_train.sh 150        # train DeepLOB and the order-flow model, then score everything
```

## Research 3: a pre-registered test of order-driven volatility

This study is an out-of-sample test of Maitrier and Bouchaud (2026), Quantitative Finance 26(6), 855-877, arXiv:2506.07711, on NASDAQ TotalView-ITCH 5.0 data from 8 study days.

It tests four of the paper's predictions:

- **P-V**: the shape of the flow-variance exponent ζ_V(a) in the size weight a, against shuffled surrogates;
- **P-R**: the weight a* at which the price-flow relation peaks lies within 1/2 ± 0.15 (an equivalence test);
- **P-M**: the propagator's decay exponent falls with order size;
- **P-F**: the slope in a of the price-flow covariance exponent ζ_K(a).

Stocks are split into exploration and confirmation sets within tick-size and liquidity cells. The estimators, tests and inference were built on the exploration stocks and on synthetic days from the paper's own model, then frozen before the confirmation stocks were used. Synthetic studies before the freeze measured each test's power at the horizons one venue's data can reach; it is low for P-V, P-R and P-M even when the model is true.

The plan was registered on OSF at https://osf.io/z4t7x on 2 Nov 2026.
The code is frozen at tag `prereg-freeze-v1` (commit `d126088fba041824950d7ffae4aa75a7a98b2703`).
The registration lists these SHA-256 hashes of the data files:

- `data/manifest.tsv`: `9780239827c00763fd542ad43cd9a474fbfe815a0418847a95a6328804bc5a9d`
- `data/universe.tsv`: `5fb7e1b7061ea8433d1916a3ca54c5f97a290e29b6c367f70881b248a3b42d25`

The confirmatory run is at tag `phase4-confirmatory-v1` (commit `915cbd0`).
It tested one Holm-Bonferroni family of 8 tests at family-wise 0.05: P-V, P-R, P-M and P-F in each of the tick bins Q-T1 and Q-T3.
P-F was rejected in both Q-T1 and Q-T3. P-V, P-R and P-M were not rejected in either tick bin.

| Test | Q-T1: p, Holm | Q-T3: p, Holm |
|---|---|---|
| P-F | 1.43e-04, rejected | 0.0048, rejected |
| P-R | 1.0000, not rejected | 0.4450, not rejected |
| P-V | 1.0000, not rejected | 0.9700, not rejected |
| P-M | 1.0000, not rejected | 1.0000, not rejected |

The pre-registered interpretation, as quoted in `docs/phase4_results.md`, for the P-F rejections:

> A P-F rejection is evidence against the informed-flow regime and nothing more. It does not indicate size-dependent impact, because a plain linear propagator also produces it.

and for the tests that were not rejected:

> No non-rejection is reported as evidence against the paper. The measured power at reachable horizons does not support that reading.

The run is reproduced bit for bit by `tools/est/phase4_repro.py` (see `data/phase4_repro/compare.md`). Bit-identity holds on the platform of the confirmatory run (arm64, Python 3.13.16, numpy 2.5.4); on other platforms the last bits of floating-point results can differ.

To verify:

```bash
git checkout prereg-freeze-v1
shasum -a 256 data/manifest.tsv data/universe.tsv    # the two hashes above
git checkout main                                     # phase4_repro.py was added after the freeze
scripts/fetch_data.sh 01302019 03272019 07302019 08302019 10182019 10302019 12302019 01302020
uv run --group analysis python tools/est/phase4_repro.py    # exit 0 only if every field matches
```

`phase4_repro.py` reads the per-day files `tape/DAY.symbols.tsv` and `runs/DAY.runs.npz` under `$ITCH_DATA`, which are derived from the raw days (the tape with `itch-trades`, the runs with `tools/tape/runs.py`); `fetch_data.sh` downloads only the raw days.

Full results: [docs/phase4_results.md](docs/phase4_results.md). Tables, including each method's p-value and interval: [data/phase4/tables.md](data/phase4/tables.md).

## Build

You need a C++20 compiler (GCC 13+, Clang 17+ or Apple clang 15+), CMake 3.24+, Ninja and zlib.
The test and benchmark dependencies (GoogleTest, RapidCheck and Google Benchmark) are fetched at pinned revisions.

```bash
cmake --preset release && cmake --build --preset release && ctest --preset release
cmake --preset asan    && cmake --build --preset asan    && ctest --preset asan    # ASan + UBSan
cmake --preset native  && cmake --build --preset native                          # -march/-mcpu=native for benchmarks
```

The fuzz preset needs a clang that ships libFuzzer. Apple clang does not, so use Linux or Homebrew LLVM:
`cmake --preset fuzz && cmake --build --preset fuzz && build/fuzz/fuzz/fuzz_stream -max_total_time=60`.

## Data

The sample days come from NASDAQ at `https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/`. They are 3.5–18 GB gzipped, and they never go in git.

```bash
scripts/fetch_data.sh 12302019 01302020     # into ~/CODE/itch-data (override with ITCH_DATA)
```

`data/manifest.tsv` lists each file's size from the server listing. The server's `.md5sum` files return 404, so integrity is checked two ways:

- `gzip -t`, which verifies every gzip member's CRC32;
- a SHA-256 recorded the first time a download verifies.

## Verifying the parser

The parser is verified against things it can't fake:

- **Unit tests.** Every field of all 23 message types is encoded by a sequential test writer and decoded by the offset-based views.
- **Tiling test.** Every byte of every message belongs to exactly one field, so the per-field fingerprint below misses nothing.
- **Property tests (RapidCheck).** Any message sequence, cut into chunks of any size, gzipped or raw, decodes to exactly the encoded messages. Any byte string is fully accounted for.
- **libFuzzer.** Arbitrary input runs through the splitter and every accessor under ASan and UBSan.
- **Independent Python reference** (`tools/itchref`). It is a separate implementation that uses `struct` format strings. It prints the same canonical counts and per-field sums as `itch-stats --fingerprint`, and `crosscheck.py` diffs the two.
- **Mutation tests of the cross-check.** Swapping any two adjacent fields in the Python layout must break the match. Without this, a broken check would pass silently.
- **Published counts.** On 01302020, per-type counts are compared with a published third-party table.

```bash
build/release/itch-book ~/CODE/itch-data/01302020.NASDAQ_ITCH50.gz      # L3 book: counters, checksums, top of book
build/release/itch-book --engine reference ~/CODE/itch-data/01302020.NASDAQ_ITCH50.gz   # same output from the M2 oracle
python3 tools/itchref/crosscheck_book.py --itch-book build/release/itch-book --file ~/CODE/itch-data/01302020.NASDAQ_ITCH50.gz
build/release/itch-stats --fingerprint ~/CODE/itch-data/01302020.NASDAQ_ITCH50.gz
python3 tools/itchref/crosscheck.py --itch-stats build/release/itch-stats \
    --file ~/CODE/itch-data/01302020.NASDAQ_ITCH50.gz --fingerprint --published 01302020
```

## Layout

```
include/itchbook/itch/   endian loads, message views, dispatch, field reflection, frame splitter
include/itchbook/io/     byte sources: file/stdin, streaming gzip, memory
src/                     source implementations
include/itchbook/book/   ReferenceBook (oracle), FastBook, order indexes, BookBuilder
include/itchbook/bench/  cycle-counter clock, latency histogram
include/itchbook/queue/  L2 queue models and the QueueStudy engine
include/itchbook/lob/    250 ms book and order-flow recorder for M5
tools/itch_stats.cpp     counts, fingerprint and throughput for a file
tools/itch_book.cpp      L3 book replay: counters, checksums, snapshots
tools/itch_bench.cpp     book throughput and per-update latency
tools/itch_queue.cpp     M4 queue-position study
tools/itch_lob.cpp       M5 feature extraction (book levels, multi-level OFI, signed volume)
tools/queue/             M4 analysis (pandas, matplotlib)
tools/m5/                M5 ridge baseline, DeepLOB and order-flow models (PyTorch), cost-aware evaluation
tools/itchref/           independent Python reference parser and cross-checks
tools/itch_trades.cpp    per-execution tape of a day (input to Research 3)
tools/tape/              tape reader and run builder (Research 3)
tools/est/               Research 3 estimators, synthetic studies, frozen primary tests, Phase 4 driver
m7/ to m10/              resting-order studies: recorder, slow reference, analysis, planted bugs and results each
m12/                     backtester with the real queue place: exchange, Python interface, references, study
m13/                     live feed: packets, arbiter, picture of the day, sender, receiver, bursts, references
m16/                     a second exchange: recorder for Bitstamp's public order stream, lines of orders, study
python/                  the backtester as a package: reader, made-up day, demonstration, tests
data/                    manifest, universe, synthetic-study tables, Phase 4 results
tests/  bench/  fuzz/    GoogleTest + RapidCheck, Google Benchmark, libFuzzer
docs/                    walkthroughs (one PDF per milestone)
scripts/                 data download, benchmarks, public-repo sync, walkthrough renderer
results/                 raw benchmark and study results
```

## License

MIT, see [LICENSE](LICENSE). The NASDAQ market data is not part of this repository and is not covered by this license.
