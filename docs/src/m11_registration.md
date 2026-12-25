# Pre-registration: when should a resting order leave the queue?

_Tave La Rocque. THIRD DRAFT of 25 December 2026, not frozen and not registered. It will be frozen at the tag `m11-prereg-freeze-v1` of https://github.com/tavelarocque/itchbook. Commit: COMMIT_HASH. A commit cannot contain its own hash, so the hash is filled in only in the PDF that is registered. The designs behind the claims are in `docs/src/m7_cancel.md`, `m8_place.md`, `m9_cancels.md` and `m10_follow.md`. Where they differ from this document, this document decides. Where the text leaves room, the appendix decides._

## 1. The question

Four exploratory studies (M7 to M10) asked when a small resting limit order should leave the queue. They used eight NASDAQ days of 2019 and 2020 that had all been used before. This study takes four claims from them, fixed here in full, and tests them on thirteen days that nobody in this project has looked at.

It asks no new question. It can only confirm the four or fail to.

## 2. What is already known to the author

**The old results.** The four numbers on the eight old days, in ticks of one cent, with the rules of this document (`m11/results/old_days.tsv`; `m11/old_days.py` makes the table from the raw files):

| | Claim | Checked rules: mean, range of the days | Lock rules: mean, range of the days | Stocks a day |
|---|---|---|---|---|
| 1 | A back above -0.02 | 0.003, -0.008 to 0.016 | 0.001, -0.007 to 0.011 | 13 to 17 |
| 2 | A front above -0.02 | -0.006, -0.024 to 0.001 | -0.007, -0.026 to 0.000 | 14 to 17 |
| 3 | W own below 0 | -0.014, -0.024 to -0.005 | -0.008, -0.017 to 0.000 | 13 to 15 |
| 4 | W follow above -0.02 | -0.006, -0.015 to 0.004 | -0.002, -0.012 to 0.008 | 14 to 16 |

Claims 1, 3 and 4 hold on each of the eight days under the checked rules. Claim 2 fails on one of them, and claim 3 fails on one under the lock rules, by 0.0001. All four pass the test of section 7 on the eight days together. That is how they were chosen, so it is not evidence.

**How the claims came about.** Each study was designed with the last one's results in mind, and all eight days had served earlier studies. Claims 1, 2 and 4 say "less than 0.02" because the first ideas, that a warning in the book helps and that others should follow, came to little. Claim 4 was "W follow is below 0" in the first draft and was changed when that no longer held under the lock rules.

**What changed since the first draft.** The first draft was committed on 25 December 2026. Three language models that had no part in writing it reviewed it on the same day: one wrote a second program from the text alone, one attacked the design, and one compared the code with the text. This was before any registration and before any test file was downloaded. The commits show both versions.

- *A claim was dropped.* It said that at the front of the queue the warning avoids more of the losing fills than of the others (G above 0). It holds in random markets where nobody knows anything (`m11/random_markets.py`), so confirming it would have said nothing.
- *Claim 3 got a fairer comparison.* In the same random markets W for the owner's place was not zero but about -0.004. Withdrawn orders stood further back than the ordinary ones they were compared with, because place in the queue had only three steps. And a place with nobody behind it has no ordinary counterpart at all. Place now has five steps and size four, and places with nobody behind them are left out. Which steps to use was decided on random markets, among nine finer versions of which only the share of matched withdrawals had been seen on real days. The decision was not fully blind: while the cause was being searched for, one still finer version had been run on a quarter of the old withdrawals, and gave -0.010 where the old steps gave -0.009. With the chosen steps and the round clocks claim 3 went from -0.010 to -0.015 on the old days. About 40% of the withdrawals are left, against 94% before: half have nobody behind them, and some others find no match.
- *The clocks were moved.* The simulated orders of M7 to M10 were posted on round seconds, when computers like to act. Here they are posted 2.137 seconds later, and the ordinary moments of claims 3 and 4 fall 0.137 seconds after the quarters. With the round clocks the four means are 0.004, -0.001, -0.015 and -0.007 (`old_days_round.tsv`), so claim 2 looked safer than it was.
- *The test got stricter*, because neighbouring days are not independent (section 7).
- *Eight days were added.* The first two drafts used only M6's five days. With an honest test those would have confirmed claim 3 about 28% of the time if it is true. The eight were set aside for a replication of another study by the author, on order flow and volatility. He decided on 25 December 2026 to share them, before anything from them had been looked at.

**Earlier sizes of claim 3.** It was -0.016 in the first version of M9 on six days with one withdrawal in four, -0.013 with every withdrawal, -0.010 on eight days when matched on the book after the withdrawal, and -0.015 with the new steps. On 30 January 2020 another quarter of the withdrawals had once moved it by 0.02. The reason was never found beyond chance, and it is why every withdrawal is used now.

**What was left out.** M9 also looked at a place on the other side of the book, and M8 at the fills that a warning leaves behind. The first can no longer be told from zero by itself. Neither is a claim here, and both will be reported as exploratory.

**Funds and other stocks.** Every stock counts the same. In the four index funds claim 3 is -0.027 and claim 4 is -0.017, and in the other stocks they are -0.008 and -0.002. So for index funds alone claim 4 would be close to its bound. Under the lock rules the gap is gone for claim 3 and small for claim 4. This was seen after the results and will be reported as exploratory.

**The test days.** No price, trade or outcome from them has been read by this project. The author lived through these dates and knows in general terms how markets moved. Three things have to be said.

- *Some files were downloaded before.* The files of 13 July and 13 August 2021, 8, 9 and 12 December 2025 and 12 June 2026 were downloaded on 29 and 30 October 2026 for the other study. Their size, compression and hash were checked, the hashes were committed (`data/manifest.tsv`), and nothing was computed from their contents. The files are no longer on the author's computer. No code or document in his repositories that work with this feed uses these days. The other seven files have never been downloaded.
- *The other study will use eight of the days too.* It asks how the size of price moves depends on order flow. Neither study reads the other's results before its own run.
- *Someone else has published on some of the days.* *Adverse Selection and Fill Timing in Limit Orders* (arXiv 2612.12087) was read before this plan. Its data are NASDAQ orders from October to December 2025, so they include the eight December days, and four of its stocks are used here. All its results cover many days together, and none is one of the numbers here. Nothing in this plan was chosen from them.

**M6 and its label.** Five of the days belong first to another registration by the same author, on whether forecasts survive being filled (M6). Its text says that any other analysis of these days is labelled exploratory. That sentence was written to keep out ideas that come after the data are open. This document is registered before any of M6's files is downloaded, and that is what makes it a confirmation. A reader who prefers the stricter reading can leave those five days out: the values of all days are printed.

## 3. Data

NASDAQ TotalView-ITCH 5.0, full-day files from NASDAQ's public server, in five runs of days:

| Run | Days | Checked by |
|---|---|---|
| July 2021 | Tuesday 13 | `m11/registered_run.py` |
| August 2021 | Friday 13 | `m11/registered_run.py` |
| December 2025 | Monday 8 to Friday 12, and Tuesday 16 to Thursday 18 | the first five by `m11/registered_run.py`, the last three by M6 |
| May 2026 | Friday 15 and Monday 18 | M6 |
| June 2026 | Friday 12 | `m11/registered_run.py` |

These are all the full trading days on the server that no study has used. One more file, 28 November 2025, is left out now: the market closed at 13:00 that day, so half of the hours below are missing, and M6's rules would drop it.

**The check of each file and the rules for dropping a day** are those of section 3 of M6's registration (`docs/src/m6_registration.md` at the tag `m6-prereg-freeze-v3`), run by M6's own code, before any simulated order exists. A hash that is already in the repository must come out again. If fewer than four of the five runs keep a day, there are no verdicts.

**Stocks** are the twenty of M6: SPY, AMD, AAPL, MSFT, NVDA, META, QQQ, BABA, MU, TSLA, AMZN, T, QCOM, INTC, IWM, TQQQ, CRON, EBAY, VZ, SBUX. In 2021 META traded as FB, and that name is read on the two days of 2021.

The recorders read the file that the check cuts out. It holds the registered stocks with their orders numbered afresh. The numbering decides which other order becomes the neighbour in claim 4.

## 4. The simulated orders

A **ghost** is a buy or sell order of 100 shares that stands at an exact place in the real queue. It never changes the real book. It fills when the queue ahead of it is gone and one of these happens:

| Rules | The ghost is filled when | Role |
|---|---|---|
| **Checked** | an order behind it is executed, a trade prints at a worse price than its own, or a trade empties the level while it stands there | **primary** |
| Lock | an order behind it is executed, a trade prints at a worse price than its own, or an order that would have met it arrives on the other side | can overturn a verdict |

**m** of a filled share is the mid one second after the fill, compared with the price paid, in the order's favour and in ticks, plus the rebate. The rebate is that of NASDAQ's lowest tier: 0.13 for stocks listed on NASDAQ and 0.18 for others, and on the two days of 2021, before NASDAQ lowered it in June 2022, 0.15 and 0.20. A fill without a valid quote one second later cannot be scored. In claims 1 and 2 that fill is left out, and in claims 3 and 4 its whole ghost is. An order or ghost that a trading halt ends early is left out as well.

The rebate drops out of claims 1 and 2. It makes claim 3 look smaller, because places that owners give up fill more often: without any rebate the old mean is -0.020 instead of -0.014, and for claim 4 it is -0.009 instead of -0.006. Both will be reported.

A cancel takes one millisecond to work.

## 5. Claims 1 and 2: a warning in the book

Every five seconds, from 10:00:02.137 to before 15:55:00, a buy at the best bid and a sell at the best ask are posted in every stock, and rest until five seconds after the decision. They count if the spread is one tick, they reach the best price, and **imbalance** is on their side: (shares on their side - shares on the other) / (both), at the best prices, is above zero. The **warning** is the first moment when it is below zero.

The order stands in two places: at the **back** of the queue it finds, and at the **front**.

**A** is the mean m of the shares that leaving on the warning avoids, minus the mean m of as many shares avoided by a rule that watches only the order's own queue. That rule leaves when the queue at the order's price falls below a fraction of its size at posting: 8/8, 7/8, and so on to 1/8, and then empty. Between two fractions the sum of m is taken from the straight line that joins them. If A is negative, the warning avoids worse fills than the simpler rule, so looking at the other side of the book was worth something.

A stock counts on a day if it has at least 500 orders that count, 100 that fill, and 30 with a fill that the warning avoids.

> **1.** At the back, A is above -0.02. The warning is worth less than 0.02 ticks a share more than the own-queue rule.
>
> **2.** At the front, A is above -0.02 as well.

These claims are not true by construction. Where the other side of the book tells much about the next price move, A falls below the bound, and it does in some random markets in which orders arrive and leave at fixed rates.

## 6. Claims 3 and 4: orders that real owners withdraw

A **withdrawal** is a whole order that its owner takes away from the best price on its side, between 10:00:00 and 15:55:00 and at a spread of one tick: a delete, a cancel of all that is left, or a replace that moves it to another price. A ghost takes its place for five seconds. A second ghost takes the place of another order in the same queue, **the neighbour**, picked by a fixed scramble of the number of the order that left.

Every withdrawal is used that is **quiet** (nothing had changed at the two best prices for at least ten milliseconds), of a **light** order (less than a quarter of the queue at its price), and with **somebody left behind it**.

**Ordinary moments.** Four times a second, in the same hours and also at a spread of one tick, a ghost takes the place of a random order at the best price on each side of each stock.

**V** is the share of the ghost that fills times the m of those shares, so it is a profit per share standing. For the owner's place every fill after the withdrawal counts, also one in the same nanosecond. For the neighbour only fills more than a millisecond later count, because a follower cannot act sooner. Ordinary moments are treated in the same way as the ghosts they are compared with.

**W** is the mean V of the withdrawals minus the mean V of ordinary moments in the same cell, each cell weighted by its withdrawals. A cell is one stock, side and half hour, with:

| | Steps |
|---|---|
| Share of the shares at the two best prices that stand on the ghost's side | five equal steps |
| Place in the queue | first; up to a quarter of the queue ahead; up to half; up to three quarters; more |
| Size of the queue | quarters of the stock's ordinary moments that day |
| Changes at the best prices in the last second | fifths of the stock's ordinary moments |
| Time since the last change | under 10 ms; under 100 ms; under 1 s; more |

The first three describe the book after the withdrawal, without the order that left. The last two describe it just before. A cell needs five ordinary moments. A stock counts on a day with 500 withdrawals in such cells, 100 of them with a fill, and 100 ordinary moments with a fill in the cells used.

> **3.** W for the owner's place is below 0. The places that owners give up quietly are worse than places that look the same in this table.
>
> **4.** W for the neighbour is above -0.02. To somebody else in the queue whose cancel needs a millisecond, the news is worth less than 0.02 ticks a share.

**What zero means in claim 3.** It is what a market without knowledge should give, so it was tried on five made-up ones, in which every order, trade and withdrawal is drawn without a look at what comes next (`m11/results/random_markets.tsv`). With the steps above W is between -0.0003 and 0.006 in four of them, and the fifth has too few places with somebody behind them. With the steps of the first draft it was between -0.005 and 0.004, and below zero on every single day in three of the five. In a market built for the review of the first draft, where owners leave as soon as the visible book turns against them, finer steps left -0.003, with an error of 0.002. These markets are not copies of the real one. So zero is a fair mark to within a few thousandths of a tick, and a result between -0.003 and 0 should not be read as knowledge even if it is confirmed.

## 7. The tests

A stock counts for a claim on a day if it meets the counts under both fill rules, so both describe the same stocks. A day needs five such stocks. Otherwise it has no number for that claim. Within a day, stocks count equally.

**Each run of days counts once.** Eight of the thirteen days lie within two weeks of December 2025. If neighbouring days are alike, they say less than eight separate ones, and an ordinary t test over days confirms too easily: with a correlation of 0.5 inside each run, a test at 5% is wrong about 20% of the time. How alike the days are cannot be learned from the old ones, because no two of those are neighbours. So the days of a run are averaged first, and the test is made on the five means. It then holds its 5% however alike the days of a run are. The price is that eight December days count no more than one day of 2021.

For each claim, t is the distance of the mean of the runs from the bound, in the claimed direction, divided by the standard error over the runs. p is the one-sided probability of a larger t with one degree of freedom less than there are runs. Each claim has a p for each fill rule. The larger of the two goes through **Holm's procedure at 5%** over the four claims. The chance that any false claim is confirmed is then at most about 5%, whatever the claims have to do with each other, if the means of the runs are roughly normal and different runs are independent.

| Verdict | When |
|---|---|
| **Confirmed** | Holm passes the larger p |
| **Depends on the disputed fills** | it does not, but Holm on the checked rules alone passes the claim |
| **Not shown** | neither |
| **No test** | fewer than four runs have a day with a number. It still counts as one of the four for Holm. |

"Not shown" does not mean that the claim is false. The values of all days and a 95% interval over the runs are printed for every claim, so that a reader can see the difference between a clear no and a noisy one.

**Is it large?** M9 set 0.02 ticks per share standing as the size that matters, before its results. M7 and M8 had set 0.10 ticks per avoided share for A. The bound of claims 1 and 2 is the stricter 0.02, because the old results leave room for it. The two units differ: about a third of the places fill, so 0.02 per share standing is about 0.06 per share filled. For claim 3 one sentence is added, from the checked rules: "smaller than 0.02" if a test like the others puts W above -0.02 at 5%, and "may be 0.02 or more" otherwise. It is outside Holm's procedure.

**Power.** If the new days have the means and the spread of the eight old days, and the days of a run have a correlation of 0.5, the chances of each verdict are:

| | Confirmed, five runs | Depends on the disputed fills | Confirmed, four runs | Confirmed, five runs, days that vary twice as much |
|---|---:|---:|---:|---:|
| 1. A back | over 99% | under 1% | 95% | 61% |
| 2. A front | 86% | 9% | 69% | 26% |
| 3. W own | 73% | 25% | 56% | 17% |
| 4. W follow | 99% | under 1% | 91% | 49% |

(Four runs: without one of the days of 2021.) So if markets have not changed much since 2020, claims 1 and 4 should come out clearly, and claim 3 more likely than not. If the years differ a lot, claims 2 and 3 will often stay open even if they are true.

## 8. Procedure

1. The code and this document are committed and tagged `m11-prereg-freeze-v1`, and this document is registered with the commit's hash, **before any of the thirteen files is downloaded** (for six of them, downloaded again).
2. M6's `fetch` and `check` run as M6's registration says, and `m6/manifest.tsv` is committed. `m11/registered_run.py fetch` and `check` do the same for the other eight days, and `m11/manifest.tsv` is committed.
3. `m11/registered_run.py start` checks that the tag is at the registered commit, that this commit is older than both manifests, and that checks and manifests agree. It writes down the commit, the tools, and the hash of every file that will be read. That record is committed and **pushed** before the run, so that its time stands on a server that is not the author's.
4. `m11/registered_run.py run` takes the code out of the registered commit into a new folder and builds it there. On every day the orders at the back of the queue, with the round clocks, must equal those of a separate recorder byte for byte, or the run stops.
5. `m11/ref/confirmref.py` recomputes the numbers, the stocks, the p values and the verdicts from the recorders' tables. No result is shown or stored in the repository until both agree. A disagreement is a bug.
6. The output is committed unedited. Every attempt is counted, and after one that broke off a reason is committed before the next.

No script can stop somebody who deletes files or uses a second copy of the repository. The pushed record of step 3 is there so that others could see it.

The order in which this study, M6 and the study of volatility run does not matter: none reads the others' results, and nothing here changes after any of them is seen.

**If a bug is found after the run,** the first results stay. The bug is fixed in a new commit, `start --repair 1` and `run --repair 1` use that commit, and the new results are written beside the first. Both are reported, with the difference in the code. The same path is used if M6 has to repair the parser after the download.

**Changes.** No parameter, rule or claim changes after a test file is opened. Every other number from M7 to M10 on these days is exploratory, also the split by year.

## 9. What this study cannot show

- **How others would have reacted.** The ghost never changes the book. An extra 100 shares could have changed what others did.
- **That owners know something.** Claim 3 compares places that look the same in five coarse facts about one stock on one exchange. Owners may have used finer facts that everybody can see, another exchange, or a future. And if others follow a withdrawal, the place becomes worse because of it. Claim 3 says that the place is worse, and not why.
- **Anything about withdrawals with nobody behind them.** They are about half of the quiet, light ones, and they have no fair comparison here.
- **That leaving pays.** The cost of losing a place in the queue is not counted anywhere here.
- **Anything about other stocks, sizes or venues.** Twenty very active names, 100 shares, thirteen days in five short runs.

## Appendix: the exact rules

A second program was written from the first draft of this document alone, by a language model that had not been shown the code. For W it agreed to 0.0004 ticks on made-up days, and its differences showed what the text had left open. These lines close it. They describe what the code does.

**Messages.** They are read in the order of the file. A replace always goes to the back of the queue at its price. A replace to zero shares is a withdrawal. A crossed or locked book is kept as it is.

**Shares of a fill.** An execution behind the ghost, a trade at a worse price and an arrival on the other side each fill as many shares as they have, up to what is left of the 100. A trade that empties the level fills all that is left, however small it was.

**Which trades count.** Executions at the displayed price (E), and hidden trades (P) at a worse price. Executions with their own price (C) remove shares and never fill a ghost. Crosses are ignored. An out-of-order execution behind the ghost fills it only if nobody is ahead.

**Arrivals (lock).** A new order, or a replace to another price, on the other side at the ghost's price or better.

**Posting (claims 1 and 2).** The order joins one millisecond after the decision. The spread is read at the decision, and the best price, the queue and the imbalance when it joins. If it would trade at once, it is rejected. Its five seconds count from the decision.

**The warning.** It is read at the end of every nanosecond in which something changed, and once when the order joins. If the order's price is empty and no better price stands on its side, imbalance is -1. While a better price stands on its side, nothing is read.

**The own-queue rule.** It looks at all shares at the order's price, also those that came later, at the same moments. "Below" is strict. The line of avoided shares starts at nothing avoided and ends at every fill avoided. A fill is avoided if it comes more than one millisecond after the signal.

**Counts.** Orders that count include those with a fill that cannot be scored. Fills are counted after those are dropped. Shares, not orders, are the weights in the mean of m. Both sides are taken together.

**Halts.** A halt ends an order and drops it, also if it was already full.

**A valid quote.** The stock is trading, and the ask is above the bid.

**Places (claims 3 and 4).** The ghost of an owner stands where the order stood, which is gone. The ghost of a neighbour or of an ordinary order stands just before the real order, which stays. "Light" compares the order with the queue that includes it. A change at the best prices is any message after which one of the two best prices or their shares differ, and the withdrawal itself does not count.

**Random choices.** scramble(x) is the finalizer of splitmix64: add 0x9E3779B97F4A7C15, then x = (x ^ x>>30) * 0xBF58476D1CE4E5B9, x = (x ^ x>>27) * 0x94D049BB133111EB, x ^ x>>31, on 64 bits. The neighbour of order r is number scramble(r ^ 1) mod k of the k other orders at its price, in the order of the queue. The ordinary order at time t (nanoseconds after midnight) is number scramble(t ^ locate<<48 ^ s) mod k of the k orders at the best price, with s = 0 for buys and 1 for sells.

**Steps.** Quarters and fifths come from the ordinary moments of both sides that can be scored, by linear interpolation, for each fill rule by itself. A value equal to a cut belongs to the lower step. An exact fifth of the share of both queues belongs to the upper step. Time steps include their lower end. Half hours start on the clock. A follower whose fill in the first millisecond cannot be scored is left out, although that fill would not count.
