# Pre-registration: do short-horizon forecasts survive being filled?

_Tave La Rocque. Frozen on 24 December 2026 at the tag `m6-prereg-freeze-v3` of https://github.com/tavelarocque/itchbook. Commit: COMMIT_HASH. A commit cannot contain its own hash, so the hash is filled in only in the PDF that is registered. The design and the reasons behind each choice are in `docs/src/m6_passive.md`, called "the design" below. Where the two differ, this document decides._

## 1. Questions

A backtest of limit orders has two problems. Orders tend to fill when the price is about to move against them, and someone has to decide when an order that never existed would have traded. This study measures both on NASDAQ order-by-order data.

- **Q1, survival.** A frozen forecast picks a side for a small limit order. Among orders that are filled, do those on the forecast's side do better than orders posted on both sides with no forecast?
- **Q2, the fill rule.** How much does the average filled order change between a rule that counts only fills proved by a later trade, and a rule that was checked against what happened to real orders?

## 2. What is already known to the author

This part exists so that a reader can discount the results properly.

**The pilot.** The full analysis has been run on eight older days (30 January, 27 March, 30 July, 30 August, 18 October, 30 October and 30 December 2019, and 30 January 2020). Its results are known:

| Quantity, ticks per filled share, one-tick spread | Pilot |
|---|---|
| Ridge's edge before filling (4 days) | 0.126 [0.101, 0.150] |
| V (4 days) | -0.004 [-0.027, 0.019] |
| D (8 days) | -0.181 [-0.190, -0.172] |
| D under the lock rules (8 days) | -0.236 [-0.276, -0.195] |
| Fill gap, prediction (a) (8 days) | -10.3 points [-10.7, -9.9] |
| Proof gap, prediction (b) (8 days) | -0.96 [-1.08, -0.83] |

**What follows from that.** The expected answers are "no" for Q1 and "yes" for Q2. The study is a confirmation on new days, six years later, and not a discovery made on them. D was so steady in the pilot that a different verdict would be a surprise. The author first predicted that D would be positive, before the pilot, and was wrong.

**Earlier work.** Adverse selection of fills is established. *The Market Maker's Dilemma* (arXiv 2502.18625) reports the Q1 effect for a simple signal with live orders on Binance. *When to Make, Take, or Wait* (arXiv 2612.21155) proposes the Q2 comparison for Treasury futures without having run it on market data.

**The test days.** No file for them has been downloaded, and no price, trade or outcome from them has been read by this project. Their names, sizes and posting dates were read from the server's listing. The author lived through these dates and knows in general terms how markets moved.

There is one exception, through someone else's work. *Adverse Selection and Fill Timing in Limit Orders* (arXiv 2612.12087), whose fill rule is used in section 4, was read before this plan was frozen. Its data are NASDAQ orders from October to December 2025, so they include the three December test days. By its description, its last nine trading days are its test period, and 17 and 18 December are among them. Four of its twelve stocks are also used here: AAPL, MSFT, INTC and SBUX. All its results cover many days together, none is for a single day, and none is V or D. No day, rule or threshold in this plan was chosen from its results.

## 3. Data

NASDAQ TotalView-ITCH 5.0, full-day files from NASDAQ's public server, `emi.nasdaq.com/ITCH/Nasdaq ITCH/`.

| File | Date |
|---|---|
| `S121625-v50.txt.gz` | Tuesday 16 December 2025 |
| `S121725-v50.txt.gz` | Wednesday 17 December 2025 |
| `S121825-v50.txt.gz` | Thursday 18 December 2025 |
| `itch50_05_15.gz` | Friday 15 May 2026 |
| `itch50_05_18.gz` | Monday 18 May 2026 |

The May files carry no year. It is inferred from their posting date of 9 June 2026 and from 18 May 2025 having been a Sunday. The first check after download compares the day's last SPY trade before 16:00 with the published closing price for that date in 2026, not adjusted for dividends. If they differ by more than 0.5%, the file is taken to be from another year and is dropped.

15 May 2026 is the third Friday of the month, when monthly options expire. It is kept, and this is stated now so that it cannot be used later to explain a result away.

**Stocks.** The twenty names of the earlier forecasting milestone: SPY, AMD, AAPL, MSFT, NVDA, META (then FB), QQQ, BABA, MU, TSLA, AMZN, T, QCOM, INTC, IWM, TQQQ, CRON, EBAY, VZ, SBUX. A name that is not in a day's stock directory is dropped for that day. No name is replaced.

**Dropping a day.** A day is dropped only if one of these is true:

- the file fails `gzip -t` after a second download;
- it is from another year, by the check above;
- `itch-stats` finds the stream truncated, or finds messages of unknown type or wrong length that a disclosed parser fix does not explain;
- `itch-book` counts more than one orphan or anomaly per 100,000 messages (any at all are reported);
- NASDAQ's start and end of market hours events are missing or are not at 9:30 and 16:00, or trading was halted across the whole market between them.

These checks use no simulated order. A day is never dropped for its results. If four days remain, the study goes ahead with the t value for four. If fewer remain, V and D are reported without verdicts.

**Reserved days.** Nine other days, 2021 to 2026, are promised to a separate registered study. They are not used here.

## 4. Simulated orders

- **Decisions:** every 5 seconds from 10:00:00 to before 15:55:00.
- **Orders:** at every decision, a buy of 100 shares at the best bid and a sell of 100 at the best ask, whatever the forecast says. Each joins the back of the true queue 1 millisecond after the decision, rests until 5 seconds after the decision, and is not repriced. If it would trade on arrival it is rejected, and counts as posted and unfilled.
- **Queue:** the shares ahead fall only when an order known to be ahead is executed, cancelled, deleted or replaced.

**Fill rules.** Every rule needs nothing ahead of the simulated order V. The wording is for a buy at price p, and a sell is the mirror image.

| Set | V is filled when | Role |
|---|---|---|
| **Strict** | an order behind V is executed, or a trade prints below p | the proof-only arm of D |
| **Checked** | as strict, or a trade empties the level at p while V rests there | **primary** |
| Lock | as strict, or a sell order is added at p or below | sensitivity, can overturn a verdict |
| Front | the queue ahead is empty when the order ends | descriptive |

Strict is close to the rule of the open-source simulator kaspar-hft, lock to that of hftbacktest, and front to that of arXiv 2612.12087. The checked rule's extra case was tested on real orders on six of the old days. Of orders that had rested at least ten seconds and were left alone at the best price by a trade, 98.1% [97.5, 98.6] traded within five seconds.

## 5. The forecast

The ridge regression on multi-level order-flow imbalance from the earlier milestone, five-second horizon, trained on four days of 2019. Its coefficients (`results/m5_ridge_meta.json`) and intercept (`m6/ridge_intercepts.json`) are frozen. The one input measured on a test day is each stock's depth scale, the median depth at the touch from 9:30 to 10:00 that day, before the first decision. The sign of the forecast picks the side. There is no threshold. No other forecast is part of this study.

## 6. Measures

For an order with side q (+1 buy, -1 sell), all in ticks of one cent:

- **y** = q times the change in the mid from the decision to 5 seconds later.
- **m** = half the spread at the decision, plus y, plus the rebate. The rebate is 0.13 for NASDAQ-listed stocks and 0.18 for others, the lowest tier.

**Averaging.** Over filled shares within a stock and day, then over stocks with equal weight. Each day gives one number.

**Eligible decisions.** The spread is exactly one tick, the stock is trading with a valid quote at the decision and 5 seconds later, and the forecast exists and is not zero. A stock counts on a day if it has at least 500 eligible decisions and at least 100 filled orders in each arm being compared.

**Confirmatory measures:**

    V = mean y of fills on the forecast's side  -  mean y of all fills        (checked rules)
    D = mean m of strict fills  -  mean m of checked fills                    (both sides)

**The gate for V.** The forecast's edge before filling is the mean y over all eligible decisions on its side, filled or not. If its 95% interval over the test days is not entirely above zero, V is uninformative, because a forecast that no longer works cannot survive or fail to survive. D does not depend on the gate.

## 7. Inference and verdicts

The day is the unit. V and D each get a 97.5% t interval over the days, so the chance that either misses its true value is at most 5% if day averages are roughly normal. With five days the multiplier is 3.4954. The size that matters is 0.10 ticks, fixed before any result existed. The five day values are printed beside each interval.

| Measure | Interval | Verdict |
|---|---|---|
| V | the gate fails | Uninformative |
| V | entirely above 0 | Yes, the edge survives filling. "But it is small" is added if the interval is also entirely below 0.10. |
| V | entirely below 0.10, and not entirely above 0 | No, any surviving edge is below 0.10 ticks |
| V | anything else | Uninformative |
| D | entirely above 0.10 or entirely below -0.10 | Yes, the fill rule materially changes the answer |
| D | entirely within -0.10 to 0.10 | No, not materially |
| D | anything else | Uninformative |

**The lock rules can overturn a verdict.** Both measures are recomputed with the lock rules in place of the checked rules. If a "yes" or "no" does not come out the same, the verdict becomes "depends on the disputed fills".

If a measure cannot be computed on one of the days kept, because no stock meets the counts, it gets no interval and no verdict.

**Power.** The rule set before the pilot allowed a day-to-day standard deviation of up to 0.049, at its 80% upper limit. The pilot gave limits of 0.019 for V and 0.012 for D, so both go ahead as confirmatory. At a standard deviation of 0.049, five days find an effect of 0.10 with 80% power. The test days may be noisier than 2019, and the interval will show it if they are.

## 8. Two registered predictions

These came from the pilot. Each has a direction and can fail. They are outside the two confirmatory tests and carry no correction for multiple testing.

- **(a) The forecast's side fills less often.** Fill gap = share of orders filled on the forecast's side minus the share filled on the other side, checked rules.
- **(b) Fills proved later are worse fills.** Among orders whose first checked fill is a sweep (a trade emptying the level), proof gap = mean y of those the strict rules also fill minus mean y of those they do not.

Each **holds** if its 95% interval over the days is entirely below zero, and is **not shown** otherwise.

## 9. Descriptive results, reported whatever they show

All with 95% intervals and no verdict, apart from the profit statement.

- The lock and front rules against the checked rules, in ticks per filled share. Fill rates under all four rules.
- Net ticks per filled share and per posted order, selling at the bid or buying at the ask after 5 seconds and paying 0.30. **Both are always shown together**, because in the pilot a stricter rule looked worse per filled share and better per posted order.
- "Makes money in the replay" may be written only if the 95% interval of net per filled share on the forecast's side is entirely above zero under both the checked and the lock rules. This is not expected.
- V with a random side as a placebo, and with perfect foresight as an upper bound.
- Mark-outs 0.1, 1, 5 and 30 seconds after the fill, mean y of unfilled orders, and results for short and long queues.
- The effect of a level-2 queue model.
- The same tables for spreads wider than one tick. The checked rule was not tested on real orders there.

## 10. Procedure

1. The code and this document are committed and tagged `m6-prereg-freeze-v3`. This document is registered with the commit's hash.
2. The files are downloaded, and their sizes and SHA-256 hashes are written to `m6/manifest.tsv` and committed before any order is simulated.
3. `m6/check_day.py` applies the rules of section 3 to each file. It also cuts out the registered stocks and numbers their orders afresh, which saves memory. On the old days this left every simulated order and every measure unchanged.
4. `m6/run_day.py` runs once for each day, on the file that step 3 cut out, then `m6/analyse.py --rebates 2026` once on all days kept.
5. The independent version, `m6/ref/analyseref.py`, recomputes the measures. A disagreement is a bug.
6. The full output is committed unedited.

**Changes.** No parameter, rule, stock list or threshold changes after a test file is opened. If the parser needs a fix to read a newer file, it is made before step 4 and disclosed. If a bug is found after step 4, it is fixed, the run is repeated, and both versions are reported. Any other analysis of these days is labelled exploratory.

**Timing.** The files are downloaded and the run is made as soon as this document is publicly registered, and not before.

**Earlier versions.** The tag `m6-prereg-freeze-v2` planned the run for after 18 January 2027 and did not mention what arXiv 2612.12087 covers. The tag `m6-prereg-freeze-v1` lacked the day check of step 3. Neither was registered. No question, measure, threshold or line of the analysis differs between v2 and this version.

## 11. What this study cannot show

- **How others would have reacted.** The replay runs as if the simulated order had not been there. An extra 100 shares could have changed what others did, in an unknown direction.
- **Whether the disputed fills are real.** After a cancellation leaves V alone, the feed cannot say if V would have traded.
- **Other sizes, horizons, venues or stocks.** The results are for 100 shares, five seconds, NASDAQ's own book and twenty very active names. The days are five, in two short clusters, and not a random sample of days.
- **That a strategy is profitable.** At most it can say what the fills would have been worth if nobody had reacted.
