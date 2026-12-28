# Pre-registration: when should a resting order leave the queue?

_Tave La Rocque. SIXTH DRAFT of 28 December 2026, not frozen and not registered. It will be frozen at the tag `m11-prereg-freeze-v1` of https://github.com/tavelarocque/itchbook. Commit: COMMIT_HASH. A commit cannot contain its own hash, so the hash is filled in only in the PDF that is registered. The designs behind the claims are in `docs/src/m7_cancel.md`, `m8_place.md`, `m9_cancels.md` and `m10_follow.md`. Where they differ from this document, this document decides. Where the text leaves room, the appendix decides._

## 1. The question

Four exploratory studies (M7 to M10) asked when a small resting limit order should leave the queue. They used eight NASDAQ days of 2019 and 2020 that had all been used before. This study takes two claims from them, fixed here in full, and tests them on thirteen days that nobody in this project has looked at:

- a warning in the order book is worth next to nothing more than watching the order's own queue, and
- the places that real owners give up quietly are worse than places that look the same. (That they are is the claim, and not why.)

It asks no new question. It can only confirm the two or fail to. A few more numbers are reported beside them and not tested.

## 2. What is already known to the author

**The old results.** The numbers on the eight old days, in ticks of one cent, with the rules of this document (`m11/results/old_days.tsv`; `m11/old_days.py` makes the table from the raw files):

| | Claim | Checked rules: mean, range of the days | Lock rules: mean, range of the days | Stocks a day |
|---|---|---|---|---|
| 1 | A back above -0.02 | 0.003, -0.008 to 0.016 | 0.001, -0.007 to 0.011 | 13 to 17 |
| 2 | W own below 0 | -0.016, -0.023 to -0.008 | -0.008, -0.013 to 0.000 | 11 to 14 |
| reported | A front | -0.006, -0.024 to 0.001 | -0.007, -0.026 to 0.000 | 14 to 17 |
| reported | W follow | -0.011, -0.021 to -0.003 | -0.005, -0.015 to 0.004 | 12 to 15 |

Both claims hold on each of the eight days under both rules, claim 2 once by only 0.0002, and both pass the test of section 7 on the eight days together. That is how they were chosen, so it is not evidence.

**How the claims came about.** Each study was designed with the last one's results in mind, and all eight days had served earlier studies. Claim 1 says "less than 0.02" because the first idea, that a warning in the book helps, came to little.

**What changed since the first draft.** The first five drafts are of 25 December 2026, the sixth is of 28 December, and all are in the repository's history (the first four are commits 2f01d02, cede241, 4359e29, 38d53fc). The first, the third and the fourth were reviewed by three language models that had no part in writing them: each time one wrote a second program from the text alone, one attacked the design, and one compared the code with the text. All of this came before the registration and before any test file was opened. Six of the files had been downloaded and hashed in October, as described below.

- *Three claims were dropped.* The first draft had five. (a) It said that at the front of the queue the warning avoids more of the losing fills than of the others. That holds in random markets where nobody knows anything (`m11/random_markets.py`), so confirming it would have said nothing. (b) "A front above -0.02" is reported now and not tested. One of its eight old values lies far below the others. If the new days are like that, a t test with five runs would confirm the claim wrongly about one time in five and not one in twenty. (c) "W follow above -0.02" said that when somebody leaves quietly, the news is worth little to the others in the queue. It rested on an unfair comparison, described next. With the present one it is -0.011 on the old days and not -0.006, and in a made-up market it is -0.012 although nobody knows anything. So it can carry no claim in either direction.
- *W got a fairer comparison, in three steps.* It should be zero where nobody knows anything, and in random markets it was not. (a) In the second draft place got five steps and size four, and withdrawals with nobody behind them were left out. Which steps to use was decided on random markets, among nine finer versions of which only the share of matched withdrawals had been seen on real days. The decision was not fully blind: while the cause was being searched for, one still finer version had been run on a quarter of the old withdrawals, and gave -0.010 where the old steps gave -0.009. (b) The third draft still compared unlike things. A withdrawn order had to be light and to have somebody behind it, and the ordinary order it was compared with did not. A review pointed this out, and that fills in the random markets earned money, while real ones lose it. In markets made in answer, where fills lose, that gave W too high by up to 0.02 (they are not in the repository any more, because the next review found them too simple). So the ordinary orders now have to pass the same conditions. (c) The fourth draft went one step too far. It also described the book of an ordinary order as if that order had left. But it is still there, and it still holds the price. The review built a market in which a queue that runs out moves the price, and withdrew orders at random: W own was -0.010 there. Now every book is described as it stands: without the order that left, and with the order that stayed. In that market W own is then 0.0004, with an error of 0.0007. A second reviewer found the same in a market of its own, which is now `m11/queue_market.py`.

  The last step was chosen after the old days had been seen with it. Six comparisons were run on them on 25 December 2026, with four and eight steps of size, five and eight steps of pace, and with and without the conditions. W own was between -0.018 and -0.014 in all six, and between -0.011 and -0.007 under the lock rules. The one used here gives -0.016 and -0.008.
- *The clocks were moved.* The simulated orders of M7 to M10 were posted on round seconds, when computers like to act. Here they are posted 2.137 seconds later, and the ordinary moments of claim 2 fall 0.137 seconds after the quarters. With the round clocks the four means above are 0.004, -0.016, -0.001 and -0.013 (`old_days_round.tsv`).
- *The test got stricter*, because neighbouring days are not independent (section 7).
- *Eight days were added.* The first two drafts used only M6's five days. Those are two runs of neighbouring days, too few for an honest test. The eight were set aside for a replication of another study by the author, on order flow and volatility. He decided on 25 December 2026 to share them, before anything from them had been looked at.
- *Mistakes in the code were repaired.* The two programs cut queue sizes into quarters in different ways, one on logarithms and one on shares. And a run that broke off before its first results could not have been repaired.
- *The sixth draft changed no claim, bound or test.* It put into words how often claim 2 would be confirmed where nobody knows anything (section 6). It put the middle stock, the companies without the funds and the part of the stocks on the claimed side beside each claim. It checks the recorder behind claim 2 on real stocks of every day (section 8). And it closed ways in which the script of the run could be used wrongly, which a review of the plan for M12 had found in a copy of it.

**Earlier sizes of W own.** It was -0.016 in the first version of M9 on six days with one withdrawal in four, -0.013 with every withdrawal, -0.010 on eight days when matched on the book after the withdrawal, -0.015 with finer steps, -0.014 with the moved clocks, -0.018 in the fourth draft and -0.016 now. On 30 January 2020 another quarter of the withdrawals had once moved it by 0.02. The reason was never found beyond chance, and it is why every withdrawal is used now.

**What was left out.** M9 also looked at a place on the other side of the book, and M8 at the fills that a warning leaves behind. The first can no longer be told from zero by itself. Neither is a claim here.

**Funds and other stocks.** Every stock counts the same. In the four index funds (SPY, QQQ, IWM, TQQQ) W own is -0.035 on the old days, and in the other stocks it is -0.008. Under the lock rules most of the gap is gone: -0.011 and -0.006 (`m11/results/old_days_weights.tsv`). This was seen after the results. The middle stock of a day tells the same story: it is nearer to zero than the average. So for the new days three more numbers stand beside each claim. They are not tested, and any other split is exploratory. On the old days, mean and range of the days:

| | Checked rules | Lock rules |
|---|---|---|
| A back, the middle stock | 0.001, -0.004 to 0.011 | 0.000, -0.007 to 0.012 |
| A back, without the funds | 0.004, -0.010 to 0.020 | 0.001, -0.007 to 0.015 |
| A back, stocks above -0.02 | 84%, 73% to 94% | 87%, 77% to 100% |
| W own, the middle stock | -0.009, -0.013 to -0.005 | -0.006, -0.011 to 0.005 |
| W own, without the funds | -0.008, -0.012 to 0.000 | -0.006, -0.011 to 0.002 |
| W own, stocks below 0 | 87%, 62% to 100% | 76%, 38% to 100% |

If claim 2 is confirmed and the middle stock is not below zero, the claim is about the average of these stocks and not about a typical one, and it is quoted that way.

**The test days.** No price, trade or outcome from them has been read by this project. The author lived through these dates and knows in general terms how markets moved. Three things have to be said.

- *Some files were downloaded before.* The files of 13 July and 13 August 2021, 8, 9 and 12 December 2025 and 12 June 2026 were downloaded on 29 and 30 October 2026 for the other study, and with them 28 November 2025, which is not used here. Their size, compression and hash were checked, and the hashes were committed (`data/manifest.tsv`, commits 29d5983 and b99e062). The rest of this paragraph is the author's word, which no history can prove: nothing was computed from their contents, the files are no longer on his computer, and the other seven were never downloaded.
- *None of the thirteen days belongs to this study alone.* Five are M6's. The other eight are promised to the replication of the study registered at https://osf.io/z4t7x, which asks how the size of price moves depends on order flow. M6's registration says of them that they are promised to a separate study and not used there. No study reads another's results before its own run.
- *Someone else has published on some of the days.* *Adverse Selection and Fill Timing in Limit Orders* (arXiv 2612.12087) was read before this plan. It is about the cancelling of limit orders that would lose money. Its data are NASDAQ orders from October to December 2025, so they include the eight December days, two of them (17 and 18 December) in its test period, and four of its stocks are used here (AAPL, MSFT, INTC, SBUX). All its results cover many days together, and none is one of the numbers here. Nothing in this plan was chosen from them.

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

The recorders read the file that the check cuts out. It holds the registered stocks with their orders numbered afresh. The numbering decides which other order becomes the neighbour in W follow.

## 4. The simulated orders

A **ghost** is a buy or sell order of 100 shares that stands at an exact place in the real queue. It never changes the real book. It fills when the queue ahead of it is gone and one of these happens:

| Rules | The ghost is filled when | Role |
|---|---|---|
| **Checked** | an order behind it is executed, a trade prints at a worse price than its own, or a trade empties the level while it stands there | **primary** |
| Lock | an order behind it is executed, a trade prints at a worse price than its own, or an order that would have met it arrives on the other side | can overturn a verdict |

**m** of a filled share is the mid one second after the fill, compared with the price paid, in the order's favour and in ticks, plus the rebate. The rebate is that of NASDAQ's lowest tier: 0.13 for stocks listed on NASDAQ (market category Q, G or S in the feed) and 0.18 for others, and on the two days of 2021, before NASDAQ lowered it in June 2022, 0.15 and 0.20. A fill without a valid quote one second later cannot be scored. In A that fill is left out, and in W its whole ghost is. An order or ghost that a trading halt ends early is left out as well.

The rebate drops out of A. It makes W look smaller, because places that owners give up fill more often: without any rebate the old mean of W own is -0.023 instead of -0.016. That number is reported too.

A cancel takes one millisecond to work.

## 5. Claim 1: a warning in the book

Every five seconds, from 10:00:02.137 to before 15:55:00, a buy at the best bid and a sell at the best ask are posted in every stock, and rest until five seconds after the decision. They count if the spread is one tick, the price they were sent to is still the best one when they arrive, and **imbalance** is on their side: (shares on their side - shares on the other) / (both), at the best prices, is above zero. The **warning** is the first moment when it is below zero.

The order stands at the **back** of the queue it finds. For a number that is reported and not tested, another one stands at the **front**.

**A** is the mean m of the shares that leaving on the warning avoids, minus the mean m of as many shares avoided by a rule that watches only the order's own queue. That rule leaves when the queue at the order's price falls below a fraction of its size at posting: 8/8, 7/8, and so on to 1/8, and then empty. Between two fractions the sum of m is taken from the straight line that joins them. If A is negative, the warning avoids worse fills than the simpler rule, so looking at the other side of the book was worth something.

A stock counts on a day if it has at least 500 orders that count, 100 that fill, and 30 with a fill that the warning avoids.

**1.** At the back, A is above -0.02. The warning is worth less than 0.02 ticks a share more than the own-queue rule.

The claim says that something is small. A would fall below the bound if the other side of the book told much that the order's own queue does not. In the made-up markets of section 6 that have enough orders at the back, A is between -0.006 and 0.008. So "confirmed" would mean that the real market is like them in this.

## 6. Claim 2: orders that real owners withdraw

A **withdrawal** is a whole order that its owner takes away from the best price on its side, from 10:00:00.137 to before 15:55:00 and at a spread of one tick: a delete, a cancel of all that is left, or a replace that moves it to another price, better or worse. A ghost takes its place for five seconds.

Every withdrawal is used that is **quiet** (nothing had changed at the two best prices for at least ten milliseconds), of a **light** order (less than a quarter of the queue at its price), and with **somebody left behind it**.

**Ordinary moments.** Four times a second from 10:00:00.137, also at a spread of one tick, a ghost takes the place of a random order at the best price on each side of each stock. It is used if that order is light too and has somebody behind it.

**V** is the share of the ghost that fills times the m of those shares, so it is a profit per share standing. Every fill after the withdrawal counts, also one in the same nanosecond.

**W** is the mean V of the withdrawals minus the mean V of ordinary moments in the same cell, each cell weighted by its withdrawals. A cell is one stock, side and half hour, with:

| | Steps |
|---|---|
| Share of the shares at the two best prices that stand on the ghost's side | five equal steps |
| Place in the queue | first; up to a quarter of the queue ahead; up to half; up to three quarters; more |
| Size of the queue | quarters of the stock's ordinary moments that day |
| Changes at the best prices in the last second | fifths of the stock's ordinary moments |
| Time since the last change | under 10 ms; under 100 ms; under 1 s; more |

The first three describe the book as it stands once the ghost is there: after a withdrawal without the order that left, and at an ordinary moment with the order that was picked, because it stays. The last two describe it just before. A cell needs five ordinary moments. A stock counts on a day with 500 withdrawals in such cells, 100 of them with a fill, and 100 ordinary moments with a fill in the cells used.

**2.** W for the owner's place is below 0. The places that owners give up quietly are worse than places that look the same in this table.

**What zero means.** W compares, so it should be zero if owners leave at random. That was tried on ten made-up markets, in which every order, trade and withdrawal is drawn without a look at what comes next (`m11/results/random_markets.tsv`). Five are quick variants of M6's synthetic days (48 days each, with a W own on only 22 of them where the last of the queue leaves). In the other five the price moves when a queue is used up (12 long days each).

| Who leaves, and what else | A place earns | W own, checked | W own, lock | W follow, checked | W follow, lock |
|---|---:|---:|---:|---:|---:|
| young orders leave most | 0.02 | 0.0009 (0.0002) | 0.0009 (0.0002) | -0.0007 (0.0002) | -0.0006 (0.0002) |
| the same, and trades sometimes move the price | 0.02 | 0.0007 (0.0002) | 0.0007 (0.0002) | 0.0001 (0.0003) | 0.0000 (0.0003) |
| anybody at the best price | 0.06 | -0.0006 (0.0002) | -0.0006 (0.0002) | -0.0011 (0.0002) | -0.0011 (0.0002) |
| the last of the queue | 0.04 | 0.0049 (0.0013) | 0.0053 (0.0013) | -0.0014 (0.0002) | -0.0015 (0.0002) |
| those on the thin side | 0.09 | 0.0006 (0.0003) | 0.0004 (0.0003) | -0.0017 (0.0003) | -0.0018 (0.0003) |
| anybody; a used-up queue moves the price | 0.42 | -0.0022 (0.0004) | -0.0021 (0.0004) | -0.0005 (0.0003) | -0.0005 (0.0003) |
| the same, and trades come in runs on one side | 0.21 | -0.0129 (0.0003) | -0.0128 (0.0003) | -0.0123 (0.0002) | -0.0123 (0.0002) |
| anybody; large trades, fills lose | -0.03 | -0.0006 (0.0003) | -0.0006 (0.0003) | -0.0001 (0.0002) | -0.0001 (0.0002) |
| the same, and young orders leave more | -0.07 | -0.0059 (0.0011) | -0.0059 (0.0010) | -0.0024 (0.0006) | -0.0024 (0.0007) |
| anybody; large trades, and lively spells | -0.03 | -0.0020 (0.0005) | -0.0019 (0.0005) | -0.0016 (0.0004) | -0.0016 (0.0004) |

(In ticks a share. Standard errors are in brackets. The numbers for the neighbour are explained below.)

In eight of the ten W own is within about 0.005 of zero. In two it is not, although nobody knows anything: -0.006 where young orders leave more often, and -0.013 where trades come in runs on one side. The reviewers' own programs gave up to -0.014 for young orders and for lively spells, and -0.08 where one withdrawal sets off the next.

**So claim 2 is a claim about a pattern, and not about knowledge.** The old result is -0.016, and -0.008 under the lock rules. Runs of trades on one side are common in real markets, and such a market alone can give a number of that size, without any owner looking at anything. "Confirmed" would mean one thing: on new days, too, the places that owners give up quietly are worse than places that look the same in these five facts. It would not say that owners saw it coming. No version of this comparison that was tried, also with only the lightest orders, is free of this.

How often would such a market be confirmed? With the test of section 7 and the spread of the eight old days (`m11/no_knowledge.py`):

| W own is, on average, | Checked | Lock | Claim 2 is confirmed |
|---|---:|---:|---:|
| as on the old days | -0.016 | -0.008 | 93% |
| as in the made-up market with trades in runs on one side | -0.013 | -0.013 | 99.9% |
| as in the made-up market with large trades, where young orders leave more | -0.006 | -0.006 | 68% |
| zero | 0 | 0 | 2.4% |

So a market in which nobody knows anything can pass this test even more surely than the real one. Whoever quotes a confirmed claim 2 has to quote this table with it.

**Where W comes from** can be read from two numbers beside it: how much more often such places fill, and how much better or worse a filled share does. On the old days most of it is the first. Places that owners give up fill more often, by 5 shares in 100 under the checked rules and by 6 under the lock rules, in a market where a fill loses money. The filled shares themselves do about as badly as elsewhere under the checked rules (-0.004, and the interval includes zero), and better by 0.015 under the lock rules. So claim 2 says that the *place* is worse, and it does not say that each fill is.

**The neighbour.** One more number is reported and not tested: W follow. When an owner leaves, another ghost takes the place of another order in the same queue, picked by a fixed scramble of the number of the order that left. Only its fills more than a millisecond later count, because a follower cannot act sooner. It is compared with the neighbours of ordinary orders, picked in the same way. It says what the news is worth to somebody else. A claim about it would need a fairer zero: in the made-up markets it is between -0.012 and 0.000.

## 7. The tests

A stock counts for a claim on a day if it meets the counts under both fill rules, so both describe the same stocks. A day needs five such stocks. Otherwise it has no number for that claim. Within a day, stocks count equally.

**Each run of days counts once.** Eight of the thirteen days lie within two weeks of December 2025. If neighbouring days are alike, they say less than eight separate ones, and an ordinary t test over days confirms too easily: with a correlation of 0.5 inside each run, a test at 5% is wrong about 20% of the time. How alike the days are cannot be learned from the old ones, because no two of those are neighbours. So the days of a run are averaged first, and the test is made on the five means. How alike the days of a run are then no longer matters. The price is that eight December days count no more than one day of 2021. What is tested is therefore a mean that gives 40% of its weight to 2021, 20% to December 2025 and 40% to 2026.

For each claim, t is the distance of the mean of the runs from the bound, in the claimed direction, divided by the standard error over the runs. p is the one-sided probability of a larger t with one degree of freedom less than there are runs. Each claim has a p for each fill rule. The larger of the two goes through **Holm's procedure at 5%** over the two claims.

**The 5% is nominal.** It holds, whatever the claims have to do with each other, if the means of the runs are roughly normal and different runs are independent. Five runs are too few to check either. The two days of 2021 are a month apart, and so are the runs of 2026. If half of the variance is common to a year, a test at 5% is wrong about 9% of the time. If the new days are spread like the eight old values, a test at 5% is wrong 3 to 4% of the time for claim 1 and 7 to 10% for claim 2.

| Verdict | When |
|---|---|
| **Confirmed** | Holm passes the larger p |
| **Depends on the disputed fills** | it does not, but Holm on the checked rules alone passes the claim |
| **Not shown** | neither |
| **No test** | fewer than four runs have a day with a number. It still counts as one of the two for Holm. |

"Not shown" does not mean that the claim is false. The values of all days and a 95% interval over the runs are printed for every claim and for every number that is only reported, so that a reader can see the difference between a clear no and a noisy one.

**Is it large?** M9 set 0.02 ticks per share standing as the size that matters, before its results. M7 and M8 had set 0.10 ticks per avoided share for A. The bound of claim 1 is the stricter 0.02, because the old results leave room for it. The two units differ: about a third of the places fill, so 0.02 per share standing is about 0.06 per share filled. Claim 2 only says "below zero". Its interval says how far.

**Power.** If the run means are normal, with the means and covariances of the eight old days and a correlation of 0.5 between the days of a run, the chances of each verdict are:

| | Confirmed, five runs | Depends on the disputed fills | Confirmed, four runs | Confirmed, five runs, days that vary twice as much |
|---|---:|---:|---:|---:|
| 1. A back | over 99% | under 1% | 99% | 78% |
| 2. W own | 93% | 7% | 84% | 44% |
| Both | 93% | | 84% | 40% |

(Four runs: without one of the days of 2021.) So if markets have not changed much since 2020, both should come out, and a claim that is not confirmed would be news. If the new days vary twice as much, claim 2 will often stay open even if it is true.

## 8. Procedure

1. The code and this document are committed and tagged `m11-prereg-freeze-v1`, and this document is registered with the commit's hash, **before any of the thirteen files is downloaded** (for six of them, downloaded again).
2. M6's `fetch` and `check` run as M6's registration says, and `m6/manifest.tsv` is committed. `m11/registered_run.py fetch` and `check` do the same for the other eight days, and `m11/manifest.tsv` is committed. Both commits stand on top of the registered one, and the script refuses anything else.
3. `m11/registered_run.py start` checks that the tag is at the registered commit, that this commit is older than both manifests, and that checks and manifests agree. It writes down the commit, the tools, and the hash of every file that will be read. That record is committed and **pushed** before the run, and the run refuses without the push, so that its time stands on a server that is not the author's.
4. `m11/registered_run.py run` takes the code out of the registered commit into a new folder and builds it there. On every day the orders at the back of the queue, with the round clocks, must equal those of a separate recorder byte for byte, or the run stops.
5. The numbers of claim 2 come from a second recorder, `itch-cancels`. `m11/ref/cancelsref.py` checks it on every day with its slow version, which reads the raw messages: of the stocks with at least 100 orders in the first five minutes, the one with the fewest messages for the whole day, against the rows of the registered table, and the first of the others by the SHA-256 of day and name for those five minutes. One wrong field stops the run.
6. `m11/ref/confirmref.py` recomputes all numbers, the stocks, the intervals, the p values and the verdicts from the recorders' tables. No result is shown or stored in the repository until both agree. A disagreement is a bug. Then only its kind is shown. What the second version says could give the results away, so it is written to a file, and the hash of that file is shown.
7. The output is committed unedited. Every attempt is counted in the repository, and after one that broke off a reason is committed before the next.

No script can stop somebody who deletes files, swaps one of M6's cuts before the start, reads the working folder of a run that broke off, or uses a second copy of the repository. The pushed record of step 3 is there so that others could see it, and with the hashes in it anybody can cut the public files again and compare.

The order in which this study, M6 and the study of volatility run does not matter: none reads the others' results, and nothing here changes after any of them is seen.

**If a bug is found after the run,** the first results stay. The reason is written into `again.txt` and committed, the bug is fixed in a new commit, `start --repair 1` and `run --repair 1` use that commit, and the new results are written beside the first. Both are reported, with the difference in the code. **If there are no first results,** because the two programs disagree, a file cannot be read, or the compiler or a list of days has changed since the start, the same path is used, with the registered code if nothing is wrong with it. It is also used if M6 has to repair the parser after the download. Every repair needs the record of the first start on the server, made with the registered commit. It says in its own record and above its results that it is a second start, and whether it uses the registered code. **If the registered code cannot even start,** the reason and the new code are committed and pushed before anything is run, and nothing that comes out is called registered.

**Changes.** No parameter, rule or claim changes after a test file is opened. Every other number from M7 to M10 on these days is exploratory, also the split by year.

## 9. What this study cannot show

- **How others would have reacted.** The ghost never changes the book. An extra 100 shares could have changed what others did.
- **That owners know something.** Claim 2 compares places that look the same in five coarse facts about one stock on one exchange. Owners may have used finer facts that everybody can see, such as the age of the order, the direction of the last trades or how lively the last minute was. They may have watched another exchange, or a future. And if others follow a withdrawal, the place becomes worse because of it. Claim 2 says that the place is worse, and not why.
- **Anything about withdrawals with nobody behind them.** They are about half of the quiet, light ones, and they have no fair comparison here.
- **That leaving pays.** The cost of losing a place in the queue is not counted anywhere here.
- **Anything about other stocks, sizes or venues.** Twenty very active names, 100 shares, thirteen days in five short runs.

## Appendix: the exact rules

Three times a second program was written from a draft of this document alone, by a language model that had not been shown the code. The third time, from the fourth draft, it agreed with the code on every number on made-up days. Since then only the description of an ordinary order's book has changed. These lines close what the first two had left open. They describe what the code does.

**Messages.** They are read in the order of the file. A replace always goes to the back of the queue at its price. A replace to zero shares is a withdrawal. A crossed or locked book is kept as it is.

**Shares of a fill.** An execution behind the ghost, a trade at a worse price and an arrival on the other side each fill as many shares as they have, up to what is left of the 100. A trade that empties the level fills all that is left, however small it was.

**Which trades count.** Executions of displayed orders at their price (E), if the order that is executed stands on the ghost's own side, and hidden trades (P) at a worse price. Executions with their own price (C) remove shares and never fill a ghost. Crosses are ignored. An out-of-order execution behind the ghost fills it only if nobody is ahead.

**Arrivals (lock).** A new order, or a replace to another price, on the other side at the ghost's price or better.

**Posting (A).** The order joins one millisecond after the decision, at the price that was best at the decision. If that price is no longer the best when it joins, the order does not count. The spread is read at the decision, and the queue and the imbalance when it joins. If it would trade at once, it is rejected. Its five seconds count from the decision.

**The warning.** It is read at the end of every nanosecond in which something changed, and once when the order joins. If the order's price is empty and no better price stands on its side, imbalance is -1. While a better price stands on its side, nothing is read.

**The own-queue rule.** It looks at all shares at the order's price, also those that came later, at the end of every nanosecond in which something changed. It goes on looking while a better price stands on the order's side. "Below" is strict. The line of avoided shares starts at nothing avoided and ends at every fill avoided. A fill is avoided if it comes more than one millisecond after the signal.

**Counts.** Orders that count include those with a fill that cannot be scored. Fills are counted after those are dropped. Shares, not orders, are the weights in the mean of m. Both sides are taken together.

**Halts.** A halt ends an order and drops it, also if it was already full.

**A valid quote.** The stock is trading, and the ask is above the bid.

**Places (W).** The ghost of an owner stands where the order stood, which is gone. The ghost of a neighbour or of an ordinary order stands just before the real order, which stays. In the facts of the table the shares of the order that left are taken out of the queue, also ahead of its neighbour. An ordinary order is still there, so its shares count, in the queue and ahead of its neighbour. "Light" compares the order with the queue that includes it. "Somebody behind" means shares behind it at the same price. W follow uses neighbours of light orders, whether or not somebody stands behind the light order itself. A replace to a better price leaves the ghost at the old one, and the facts are those of the old one. A change at the best prices is any message after which one of the two best prices or their shares differ, and the withdrawal itself does not count.

**Random choices.** scramble(x) is the finalizer of splitmix64: add 0x9E3779B97F4A7C15, then x = (x ^ x>>30) * 0xBF58476D1CE4E5B9, x = (x ^ x>>27) * 0x94D049BB133111EB, x ^ x>>31, on 64 bits. The neighbour of order r is number scramble(r ^ 1) mod k of the k other orders at its price, in the order of the queue. The ordinary order at time t (nanoseconds after midnight) is number scramble(t ^ locate<<48 ^ s) mod k of the k orders at the best price, with s = 0 for buys and 1 for sells. If y is that scramble, the neighbour of the ordinary order is number scramble(y) mod k of the k others.

**Steps.** Quarters and fifths come from the ordinary moments of both sides that are used and can be scored, by linear interpolation between shares or between numbers of changes (rank (n - 1)p of n sorted values, counted from zero), for each fill rule by itself. For W follow they come from the neighbours of ordinary orders. A value equal to a cut belongs to the lower step. An exact fifth of the share of both queues belongs to the upper step. Time steps include their lower end. Half hours start on the clock. A follower whose fill in the first millisecond cannot be scored is left out, although that fill would not count.
