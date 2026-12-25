# Pre-registration: when should a resting order leave the queue?

_Tave La Rocque. DRAFT of 25 December 2026, not frozen and not registered. It will be frozen at the tag `m11-prereg-freeze-v1` of https://github.com/tavelarocque/itchbook. Commit: COMMIT_HASH. A commit cannot contain its own hash, so the hash is filled in only in the PDF that is registered. The designs behind the five claims are in `docs/src/m7_cancel.md`, `m8_place.md`, `m9_cancels.md` and `m10_follow.md`. Where they differ from this document, this document decides._

## 1. The question

Four exploratory studies (M7 to M10) asked when a small resting limit order should leave the queue. They used eight NASDAQ days of 2019 and 2020 that had all been used before. This study takes five claims from them, fixed here in full, and tests them on five days that nobody in this project has seen.

It asks no new question. It can only confirm the five or fail to.

## 2. What is already known to the author

**The old results.** The five numbers on the eight old days, in ticks of one cent unless stated:

| | Claim | Mean over eight days | Range of the days |
|---|---|---:|---|
| 1 | A back above -0.02 | 0.004 | -0.005 to 0.014 |
| 2 | G front above 0 | 9.1 points | 4.8 to 12.3 points |
| 3 | A front above -0.02 | -0.001 | -0.010 to 0.008 |
| 4 | W own below 0 | -0.010 | -0.015 to -0.005 |
| 5 | W follow above -0.02 | -0.005 | -0.011 to -0.001 |

With the round clocks of the old studies all five hold on every one of the eight days (`m11/results/old_days.tsv`). They are expected to hold again. Three are claims of "less than 0.02", because the first ideas, that a warning in the book helps and that others should follow, came to little.

**Why that is weak evidence today.** The rules of each study were fixed before six of the eight days were run. But every one of those days had served earlier studies, and each study was designed with the last one's results in mind. The markets have also changed in six years.

**A correction made while this was written.** M9 and M10 first used one withdrawal in four. A rehearsal of this study drew another quarter, and the numbers for claims 4 and 5 moved by up to 0.02 on one day. Both studies were then repeated with every withdrawal. Claim 4 became smaller. Claim 5 was "W follow is below 0" in the first draft. With every withdrawal that no longer held under the lock rules, and the claim was changed to the one that matters in practice: following is worth less than 0.02. This happened before any registration and before any test file was downloaded.

**Another clock.** The simulated orders are posted on round seconds and the ordinary moments fall on round quarters of a second, and those are moments when computers like to act. So both clocks were moved, by 2.137 and 0.137 seconds, and the eight old days were run again (`m11/results/old_days_shifted.tsv`; `m11/old_days.py` makes both tables again from the raw files). All five claims still hold over the days. The means are 0.003, 9.0 points, -0.006, -0.009 and -0.005. On one day A at the front was -0.024, beyond its bound. The registered run uses the round clocks, as the old studies did.

**Other averages.** Every stock counts the same in all five claims. On the old days the signs of claims 4 and 5 do not depend on that (`m11/results/old_days_weights.tsv`). Claim 4 is larger in the four index funds, -0.022, than in the other stocks, -0.006, and under the lock rules the two are close. That was seen after the results. It is not one of the claims, and on the new days it will be reported as exploratory.

**The test days.** No file for them has been downloaded, and no price, trade or outcome from them has been read by this project. The same is true of M6, whose days these are.

**M6 and its label.** The five days belong first to another registration by the same author, on whether forecasts survive being filled (M6). Its text says that any other analysis of these days is labelled exploratory. That sentence was written to keep out ideas that come after the data are open. This document is registered before any file is downloaded, and that is what makes it a confirmation. A reader who prefers the stricter reading should treat these results as exploratory.

## 3. Data

The five files, the twenty stocks, the check of each file and the rules for dropping a day are those of sections 3 and 10 of M6's registration (`docs/src/m6_registration.md` at the tag `m6-prereg-freeze-v3`): 16, 17 and 18 December 2025, and 15 and 18 May 2026. M6's check decides which days are kept, before any simulated order exists. With four days the study goes ahead. With fewer there are no verdicts.

The recorders read the file that M6's check cuts out. It holds the registered stocks with their orders numbered afresh. The numbering decides which other order becomes the neighbour in claim 5. Nothing else depends on it.

## 4. The simulated orders

A **ghost** is a buy or sell order of 100 shares that stands at an exact place in the real queue. It never changes the real book. It fills when the queue ahead of it is gone and one of these happens:

| Rules | The ghost is filled when | Role |
|---|---|---|
| **Checked** | an order behind it is executed, a trade prints at a worse price than its own, or a trade empties the level while it stands there | **primary** |
| Lock | as checked, or an order that would have met it arrives on the other side | can overturn a verdict |

**m** of a filled share is the mid one second after the fill, compared with the price paid, in the order's favour and in ticks, plus the rebate (0.13 for stocks listed on NASDAQ, 0.18 for others). A **losing** share is one whose mid is on the wrong side of its price, before the rebate. A fill without a valid quote one second later cannot be scored. In claims 1 to 3 that fill is left out, and in claims 4 and 5 its whole ghost is. An order or ghost that a trading halt ends early is left out as well.

A cancel takes one millisecond to work.

## 5. Claims 1 to 3: a warning in the book

Every five seconds from 10:00:00 to before 15:55:00, a buy at the best bid and a sell at the best ask are posted in every stock, and rest until five seconds after the decision. They count if the spread is one tick, they reach the best price, and **imbalance** is on their side: (shares on their side - shares on the other) / (both), at the best prices, is above zero. The **warning** is the first moment when it is below zero.

The order stands in two places: at the **back** of the queue it finds, and at the **front**.

- **G** = the share of losing fills that come more than a millisecond after the warning, minus the same share for the other fills. Leaving on the warning would avoid them.
- **A** = mean m of the shares that leaving on the warning avoids, minus mean m of as many shares avoided by a rule that watches only the order's own queue. That rule leaves when the queue at the order's price falls below a fraction of its size at posting: 8/8, 7/8, and so on to 1/8, and then empty. Between two fractions the sum of m is taken from the straight line that joins them. If A is negative, the warning avoids worse fills than the simpler rule, so looking at the other side of the book was worth something.

A stock counts on a day if it has at least 500 orders that count, 100 that fill, and 30 with a fill that the warning avoids.

> **1.** At the back, A is above -0.02. The warning is worth less than 0.02 ticks a share more than the own-queue rule.
>
> **2.** At the front, G is above 0. There the warning avoids more of the losing fills than of the others.
>
> **3.** At the front, A is above -0.02 as well.

## 6. Claims 4 and 5: orders that real owners withdraw

A **withdrawal** is a whole order that its owner takes away from the best price on its side, between 10:00:00 and 15:55:00 and at a spread of one tick: a delete, a cancel of all that is left, or a replace that moves it to another price. A ghost takes its place for five seconds. A second ghost takes the place of another order in the same queue, **the neighbour**, picked by a fixed scramble of the number of the order that left.

Every withdrawal is used that is **quiet** (nothing had changed at the two best prices for at least ten milliseconds) and of a **light** order (less than a quarter of the queue at its price).

**Ordinary moments.** Four times a second, in the same hours and also at a spread of one tick, a ghost takes the place of a random order at the best price on each side of each stock.

**V** is the share of the ghost that fills times the m of those shares, so it is a profit per share standing. For the owner's place every fill after the withdrawal counts, also one in the same nanosecond. For the neighbour only fills more than a millisecond later count, because a follower cannot act sooner. Ordinary moments are treated in the same way as the ghosts they are compared with.

**W** is the mean V of the withdrawals minus the mean V of ordinary moments in the same cell, each cell weighted by its withdrawals. A cell is one stock, side and half hour, with:

| | Steps |
|---|---|
| Share of the shares at the two best prices that stand on the ghost's side | five equal steps |
| Place in the queue | first; up to half of the queue ahead; more |
| Size of the queue | up to the median of the stock's ordinary moments that day; more |
| Changes at the best prices in the last second | fifths of the stock's ordinary moments |
| Time since the last change | under 10 ms; under 100 ms; under 1 s; more |

The first three describe the book after the withdrawal, without the order that left. The last two describe it just before. A cell needs five ordinary moments. A stock counts on a day with 500 withdrawals in such cells, 100 of them with a fill, and 100 ordinary moments with a fill in the cells used.

> **4.** W for the owner's place is below 0. The places that owners give up quietly are worse than they look.
>
> **5.** W for the neighbour is above -0.02. To somebody else in the queue whose cancel needs a millisecond, the news is worth less than 0.02 ticks a share.

## 7. The tests

Within a day, stocks count equally. Each day gives one number per claim. For each claim, t is the distance of the mean of the days from the bound, in the claimed direction, divided by the standard error over the days. p is the one-sided probability of a larger t with one degree of freedom less than there are days.

The five p values go through **Holm's procedure at 5%**. The chance that any false claim is confirmed is then at most 5%, whatever the claims have to do with each other, if day averages are roughly normal.

| Verdict | When |
|---|---|
| **Confirmed** | Holm passes it with the checked rules, and with the lock rules its own p is at most 0.05 |
| **Depends on the disputed fills** | Holm passes it, but the lock rules do not |
| **Not shown** | Holm does not pass it |
| **No test** | on some day no stock meets the counts. It still counts as one of the five for Holm. |

"Not shown" does not mean that the claim is false. The day values and a 95% interval are printed for every claim, so that a reader can see the difference between a clear no and a noisy one.

**Is it large?** M9 set 0.02 ticks per share standing as the size that matters, before its results. M7 and M8 had set 0.10 ticks per avoided share for A. The bound of claims 1 and 3 is the stricter 0.02, because the old results leave room for it. For claim 4 one sentence is added: "smaller than 0.02" if a one-sided test at 5% puts W above -0.02, and "may be 0.02 or more" otherwise. It is outside Holm's procedure. Confirmed and smaller than 0.02 means real and not worth acting on.

**Power.** With the means and the day-to-day spread of the eight old days, five days pass each claim at the strictest step of Holm (p at most 0.01) with a probability of at least 90%. Claim 4 must also hold under the lock rules, where its old mean was -0.006, and that happens with about 73%. If the new days vary twice as much, the claims pass that strictest step with 35% to 70%, and claim 4 passes the lock rules with about 30%. So claim 4 is the one most likely to end without a confirmation even if it is true.

## 8. Procedure

1. The code and this document are committed and tagged `m11-prereg-freeze-v1`, and this document is registered with the commit's hash, **before M6's files are downloaded**.
2. M6's `fetch` and `check` run as M6's registration says, and `m6/manifest.tsv` is committed.
3. `m11/registered_run.py` runs once. It refuses if the code differs from the tag, if the manifest is not committed, or if results exist. The order in which M6 and this study run does not matter: neither reads the other's results, and nothing here changes after either is seen.
4. On every day the orders at the back of the queue must equal those of a separate recorder byte for byte, or the run stops.
5. `m11/ref/confirmref.py`, written from this document, recomputes the five numbers, the p values and the verdicts from the recorders' tables. A disagreement is a bug.
6. The output is committed unedited.

**Changes.** No parameter, rule or claim changes after a test file is opened. If a bug is found after the run, it is fixed, the run is repeated, and both versions are reported. Every other number from M7 to M10 on these days is exploratory.

## 9. What this study cannot show

- **How others would have reacted.** The ghost never changes the book. An extra 100 shares could have changed what others did.
- **Why the owners left.** Claim 4 compares places that looked alike in one stock on one exchange. The owners may have seen another exchange, a future or a deeper price.
- **That leaving pays.** The cost of losing a place in the queue is not counted anywhere here.
- **Anything about other stocks, sizes or venues.** Twenty very active names, 100 shares, five days in two short clusters.
