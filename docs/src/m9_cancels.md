# M9: What do real traders escape when they cancel?

*itchbook design document, milestone 9, 24 December 2026. The question, the comparison and the predictions below were written and committed before any fill or profit of a market day was looked at. The code was then tried on two design days and run once on the other six. The results are in "Results", and the numbers to quote are in the third correction. Everything here is exploratory, because all eight days have been used before.*

## Where M7 and M8 leave off

M7 and M8 cancelled simulated orders on a public signal. The signal warned that a fill was coming, and it did not pick out the bad ones better than a rule that watches only the order's own queue. That is a statement about one signal. Real traders cancel far more than they trade, and they see more than this one feed: other exchanges, futures, their own positions.

So M9 turns the question around. When a real trader withdraws an order from the best price, what would have happened to that order if it had stayed?

A trades-and-quotes file cannot say, because it does not show whose turn it would have been. An order-by-order feed can. The place that was given up is known exactly, and a simulated order can stand in it.

## What is already known

- **When traders cancel.** Dahlström, Hagströmer and Nordén ([The determinants of limit order cancellations](https://onlinelibrary.wiley.com/doi/10.1111/fire.12363)) explain the timing of real cancellations with changes in the spread, in the depth on the other side and in the depth behind the order. They write that a cancel follows a fall in the order's expected profit. They do not measure what the order would have earned.
- **What the price does afterwards.** A study of limit orders by high-frequency firms (*Limit Order Placement by High-Frequency Traders*) compares price moves after cancelled orders of fast and slow firms, and finds that the fast ones cancel ahead of adverse moves. Eisler, Bouchaud and Kockelkoren ([arXiv 0904.0900](https://arxiv.org/abs/0904.0900)) measure the price impact of cancellations.

**What they leave open.** A price move after a cancel is not a loss avoided. Most orders at the best price would not have been filled in the next seconds, and an order that is not filled loses nothing. The loss avoided depends on the place in the queue. I found no study that keeps the withdrawn order's place and asks what it would have earned. The search was short, and that is not proof that none exists.

*Dahlström and others was read in its 2017 working-paper version, in the parts used here. The other two were read only as extracts.*

## The question

- **Q1.** Of the orders that owners withdraw from the best price, how many would have been filled within five seconds, and at what profit?
- **Q2, the main one.** Is that worse than for the same kind of place in the same kind of book at an ordinary moment? If so, owners know something that the book does not show.
- **Q3.** Does the answer depend on whether the withdrawal followed something visible?

## Withdrawals and ordinary moments

**A withdrawal** is a whole order that its owner takes away from the best price on its side: a delete, a cancel of all that is left, or a replace that moves it to another price. A replace at the same price is not one. The spread must be one tick, and the time between 10:00:00 and 15:55:00. There are two to five million a day over the twenty stocks, so one in four is used, chosen by a fixed scramble of the order's number and not by anything about the market.

**The ghost.** From that instant a simulated order of 100 shares stands exactly where the withdrawn order stood, behind the same orders and ahead of the same orders, for five seconds. M6's fill rules apply.

**An ordinary moment** is every quarter of a second. On each side, one of the real orders then at the best price is picked at random, each with the same chance, and a ghost takes its place in the same way. The order itself stays, right behind the ghost. Some of these orders will be withdrawn a moment later. That makes the two groups a little more alike than they should be, so a difference is understated if anything.

**Matching.** A place after a withdrawal is compared with ordinary places that agree on everything the public book showed just before:

| What | How |
|---|---|
| stock, side, half hour | exact |
| imbalance at the best prices, seen from the order | five equal steps from -1 to 1 |
| share of the queue ahead of the order | none, up to one half, more than one half |
| size of the queue | below or above the median of the stock's ordinary moments that day |
| how busy it was: changes at the best prices in the last second | fifths of the stock's ordinary moments that day |
| time since the last such change | up to 10 milliseconds, 100 milliseconds, one second, or more |

Each group of ordinary moments is weighted by how many withdrawals fall in it. Withdrawals in a group with fewer than five ordinary moments are left out, and the share left out is reported. A stock has about 14,400 groups on a day, and up to 170,000 ordinary moments to fill them.

## What is measured

V is the profit per share of standing there: m for a share that fills, zero for one that does not. m is M7's: the mid one second after the fill minus the fill price, in the order's favour, plus the rebate, in ticks.

| Name | Definition | Question |
|---|---|---|
| **V** | mean profit per share of the withdrawn places, had the order stayed | Q1 |
| **W** | V after a withdrawal, minus V at matched ordinary moments | Q2 |
| **W quiet and light** | W for orders of less than a quarter of their queue, withdrawn after 10 milliseconds or more without a change at the best prices | Q2, **primary** |
| **fill and m** | the same differences for the share that fills, and for m of the fills | Q2 |
| **W across** | W for a second ghost on the other side of the book at the same instant, in the place of an order picked at random there | Q2 |
| **W loose** | W matched on stock, side and half hour only: how much of the difference the book explains | Q2 |
| **placebo** | W with a random quarter of the ordinary moments in the part of the withdrawals; it should be zero | check |

**Why quiet withdrawals are primary.** Many withdrawals follow a trade or another withdrawal within microseconds. After such an event the next seconds are worse for everybody, and matching on the state of the book cannot remove that fully. If nothing visible has happened for ten milliseconds, a fast trader who only watches this feed had no new reason to leave. What is left is what the owner knew from elsewhere, or the owner's own plans.

**The size that matters** is 0.02 ticks per share standing. Standing at the back lost 0.10 in M8 and standing at the front 0.07, so this is about a fifth to a third of the usual loss.

**Why light withdrawals are primary.** A withdrawal is also an event. The queue is shorter afterwards, and others may leave because of that. If the order was the whole queue, the best price itself moves, by the withdrawal and not by any knowledge. Such effects grow with the size of the order. So the primary number uses orders of less than a quarter of their queue. W is also shown for less than a tenth, and for the heavy rest. If W grows steadily with size, much of it is effect and not knowledge.

*This restriction was added on 24 December, after looking at the sizes of withdrawn orders in SBUX on 30 December 2019, and before any fill or profit was looked at. About two thirds of them were light.*

**Why a second ghost across the book.** Withdrawals may simply come before lively moments. Then places on both sides get worse, and nobody needed to know a direction. If owners know which way the price will go, their own side gets worse and the other side does not. So W is split in two: what both sides share, and what only the owner's side has.

*The second ghost was added on 24 December after the first look at the design days, and before the other six.*

**Averages.** Within a stock and day, then across stocks with equal weight, and each day is one observation. For each number, a stock counts on a day with at least 500 matched withdrawals of that kind and 100 of them filled. Places whose life was cut by a halt, or with a fill that has no valid quote one second later, are left out.

## What I expect, written before any result

1. **Most withdrawn orders would not have been filled**: fewer than 30% within five seconds.
2. **The places given up were losing ones**: V below zero.
3. **W is below zero for all withdrawals, by more than 0.02.** Much of that is visible news.
4. **W for quiet, light withdrawals is below zero as well, but smaller than 0.02.** If owners knew much that the book does not show, somebody watching only the book could copy them a moment later, and M7 found little to copy.
5. **W is larger for heavy orders than for light ones.**

If 4 is wrong in size, real traders do carry information that this feed does not show, and a rule built on it can only do so well.

## The design days

30 December 2019 and 30 January 2020, run on 24 December 2026. The first run used the code of commit `9a68540`. Its output is kept in `m9/results/design_first_matching.tsv`.

**Three changes were made after that first run**, and before any other day:

- **Finer matching.** Quiet had meant anything above ten milliseconds, and pace was split in thirds. Withdrawals crowd toward the short and busy end of both, so a difference could have come from the matching. The time since the last change now has four steps and pace has five. The primary number went from -0.009 / -0.028 to -0.010 / -0.027, so the first matching was not the cause.
- **Sizes in the same stocks.** Light and heavy orders come from different stocks, so their numbers could not be compared. W is now also shown for less than a tenth, a tenth to a quarter, and more, over the stocks that count for all three.
- **The second ghost across the book**, described above.

With all three, first day / second day (`m9/results/design.tsv`), in ticks per share standing:

| | 30 Dec 2019 | 30 Jan 2020 |
|---|---|---|
| **W, quiet and light** (primary) | -0.010 | -0.027 |
| W across the book at the same moment | 0.005 | 0.008 |
| W, quiet and light, under the lock rules | -0.005 | -0.009 |
| Share that fills, against ordinary moments, points | +2.3 | +2.0 |
| Mid five seconds later, against ordinary moments: own side / other side | -0.067 / 0.051 | -0.060 / 0.052 |
| W, right after a visible change, light | -0.003 | -0.001 |
| W, same stocks: less than a tenth / up to a quarter / more | -0.010 / -0.013 / -0.036 | -0.010 / -0.024 / -0.051 |
| Placebo | 0.000 | 0.008 |
| V of the places given up, quiet and light | -0.065 | -0.206 |
| Share of them that would have filled | 22% | 37% |

**What it looks like.** After a quiet withdrawal the price moves against the owner's side and in favour of the other side, by nearly the same amount on both days. So these are not just lively moments: the withdrawal points in a direction. Little of that turns into a loss avoided, because most places would not have filled. And W grows with the size of the order, so part of it is what the withdrawal does and not what the owner knew.

**What the steps leave over.** Inside the matched groups, withdrawn orders still stand a little further back than ordinary ones, by 6.5% of the queue. M8 found that places in the back half are worth nearly the same, so this should matter little. The gaps in imbalance, queue size and pace are small as well and are in the output (`gap_`).

**For the six days I now expect:** W for quiet, light withdrawals between -0.035 and 0, and closer to zero under the lock rules. W across the book between 0 and 0.02. The mid 0.04 to 0.09 ticks lower on the owner's side and 0.03 to 0.07 higher on the other. The share that fills 1 to 4 points higher than at ordinary moments. W right after a visible change within 0.01 of zero. In the same stocks, W largest for the heaviest orders and smallest for the lightest. The placebo within 0.01 of zero.

## Results

The six remaining days were run once on 24 December 2026, with the code of commit `db31aa5`. They hold 18 million withdrawals from the best price, of which a quarter was used. Between 12 and 15 stocks a day meet the counts for the primary number. Of the quiet, light withdrawals 5% had no matching ordinary moments and were left out. Of all withdrawals it was 37%, mostly in busy bursts, so the numbers for all of them describe the calmer part. Intervals are 95% over the six days. All numbers are per share standing, in ticks, against matched ordinary moments, unless stated.

| | Six days |
|---|---|
| **W, quiet and light withdrawals** (primary) | **-0.016 [-0.020, -0.011]** |
| the same under the lock rules | -0.012 [-0.017, -0.007] |
| W across the book at the same moment | 0.011 [0.004, 0.018] |
| Placebo | 0.002 [-0.002, 0.005] |
| Mid five seconds later, owner's side | -0.087 [-0.107, -0.067] |
| Mid five seconds later, other side | 0.074 [0.055, 0.094] |
| Share that fills, points | +3.5 [2.8, 4.1] |
| W, light, right after a visible change | -0.009 [-0.019, 0.001] |
| W, all withdrawals | -0.026 [-0.032, -0.019] |

**Owners leave places that are worse than they look.** After a quiet withdrawal the place earns 0.016 ticks a share less than the same kind of place in the same kind of book. It is below zero on each of the six days, and on both design days. An ordinary place of this kind loses 0.090, so the places given up are about a sixth worse.

**It is about direction.** At the same instant a place on the other side of the book is *better* than usual. If withdrawals only came before lively moments, both sides would suffer. The mid moves by almost the same amount against one side and in favour of the other.

**But a cancel is mostly insurance.** Of 100 shares given up quietly, 68 would not have filled within five seconds. Of the 32 that would, 22 would have lost and 10 would not. The owner escapes the losses and also gives up the rest. The price moves 0.087 ticks, and only 0.016 of that reaches the average place.

**Is it knowledge, or the withdrawal itself?** The price moves further after a large order leaves, so part of that move is effect. In the same stocks the mid falls by 0.08, 0.10 and 0.13 for orders of less than a tenth, up to a quarter, and more of the queue. W does not follow that pattern at the small end: it is -0.017, -0.017 and -0.032. An order of less than a tenth of its queue changes the book very little, and its place is still worse by 0.017. So most of the primary number is probably not the effect of the withdrawal. This design cannot prove it, because others may react even to a small one.

**What this says and does not say.** Nothing had changed at the best prices of this stock on this exchange for at least ten milliseconds. So whatever moved the owners was not a fresh change there. It could be another exchange, a future, another stock, deeper prices in the same book, or a slower reading of the same feed that these groups do not capture. "Knowledge" here means only that the place was worse than the matched book made it look.

**The predictions.**

| Prediction | Result |
|---|---|
| Fewer than 30% of the withdrawn orders would have filled | Wrong: 37% of all, and 32% of the quiet, light ones |
| The places given up lose money | Right: V is -0.14 for all, and -0.11 for quiet, light ones |
| W for all withdrawals is below zero by more than 0.02 | Right: -0.026 |
| W for quiet, light withdrawals is below zero but smaller than 0.02 | Right on average. On one day it was -0.021. |
| W is larger for heavy orders than for light ones | Right: -0.032 against -0.017, in the same stocks |
| After the design days: W between -0.035 and 0, closer to zero under the lock rules | Right |
| W across the book between 0 and 0.02 | Right on average. On one day it was 0.021. |
| The mid 0.04 to 0.09 lower on the owner's side, 0.03 to 0.07 higher on the other | Right for the owner's side. The other side moved a little more, 0.074. |
| The share that fills 1 to 4 points higher | Right on average |
| W right after a visible change within 0.01 of zero | Right on average, but the days run from -0.021 to 0.004 |
| W smallest for the lightest orders | Wrong: the two light groups are equal |
| Placebo within 0.01 of zero | Right |

**What this means for M7 and M8.** The public signals there could not tell which fills to avoid better than a look at the order's own queue. Real owners do a little better than the matched book. The difference is real in these days and small: 0.016 ticks a share is less than the 0.02 set beforehand as the size that matters.

## Correction: every withdrawal instead of one in four

*Added on 25 December 2026, after M10. These numbers replace the ones above wherever they are quoted.*

The recorder used one withdrawal in four, picked by a fixed scramble of the order's number, to keep the files small. When the run for new days was rehearsed, the orders had other numbers, so another quarter was drawn. On 30 January 2020 W, matched on the book after, went from -0.022 to -0.002. So the draw mattered, and a study should not hang on one.

The recorder can now keep only quiet, light withdrawals, and then all of them fit. The rules, the days and the analysis are the same (`m9/results/every_withdrawal_six.tsv`):

| Six days | One in four | Every one |
|---|---|---|
| **W, quiet and light** | -0.016 [-0.020, -0.011] | **-0.013 [-0.018, -0.008]** |
| the same under the lock rules | -0.012 [-0.017, -0.007] | -0.009 [-0.015, -0.004] |
| W, matched on the book after | -0.013 [-0.017, -0.009] | -0.011 [-0.015, -0.007] |
| W across the book | 0.011 [0.004, 0.018] | 0.007 [-0.0005, 0.015] |
| Difference between the two sides | -0.027 [-0.037, -0.016] | -0.022 [-0.033, -0.010] |
| Mid five seconds later, owner's side | -0.087 | -0.079 [-0.103, -0.054] |
| Mid five seconds later, other side | 0.074 | 0.062 [0.038, 0.087] |
| Share that fills, points | +3.5 | +3.2 [2.6, 3.8] |

![Quiet, light withdrawals: the mid five seconds later and the profit per share standing, for the place given up, a place on the other side, and a placebo. Six days, every quiet, light withdrawal, exploratory.](docs/figures/m9_cancels.png)

**What stands.** The places that owners give up quietly are worse than they look, on all eight days, and by less than the size that matters. The mid still moves against the side they left and toward the other.

**What is weaker.** Every effect is smaller. The profit of the place across the book can no longer be told from zero by itself. The difference between the sides can.

**Why it changed.** Using every withdrawal also lets one or two more stocks a day meet the counts, and they pull the average toward zero. On the same stocks the first quarter was still larger than the whole on six of the eight days. Random quarters drawn from the full files scatter by 0.002 to 0.004 on a day, and the first draw was at the lucky end, more than chance would usually give. I looked for a flaw in the scramble and found none: other quarters come out on both sides of the whole.

**Does it hang on every stock counting the same?** (`m11/weights.py` as it was at commit 2f01d02, eight days, matched on the book after, old steps.) No. W is -0.010 with every stock equal, -0.006 for the median stock, and -0.011 when stocks count by their withdrawals. It is below zero on 98 of 119 stock-days. It is much larger in the four index funds (SPY, QQQ, IWM, TQQQ), -0.022 [-0.031, -0.014], than in the other stocks, -0.006 [-0.010, -0.002]. That would fit owners who watch the futures market. But under the lock rules the two are close, -0.008 and -0.006, so the gap depends on the disputed fills. And I looked at it after the results, so it is an idea for another study and not a finding.

## Second correction: what W shows when nobody knows anything

*Added on 25 December 2026, after a review of the plan that M11 makes from this study.*

W should be zero in a market without knowledge. The placebo above checks that ordinary places compared with ordinary places give zero. It does not check withdrawn places, because withdrawn orders are not ordinary ones. So the recorder and the analysis were run on made-up markets in which every order, trade and withdrawal is drawn without a look at what comes next (`m11/random_markets.py`). W, matched on the book after, was about -0.004 there in the plainest one, below zero on all 16 days, and between -0.005 and 0.004 in the five that were tried.

**Why.** Two things about the matching. Place in the queue had three steps, and inside the last one withdrawn orders stood well behind the ordinary ones. On the real days that gap was 14% of the queue. And a withdrawn order can be the last in its queue, so that nobody is behind the ghost. An ordinary ghost always has at least the order whose place it took behind it.

**The repair.** Place gets five steps, the size of the queue four, and withdrawals with nobody behind them are left out. In the made-up markets W is then between -0.0003 and 0.006, and no longer below zero where it had been. Which steps to use was decided on made-up markets, before the chosen ones were run on real days. It was not fully blind: while I searched for the cause, one still finer version had been run on a quarter of the old withdrawals, and gave -0.010 where the old steps gave -0.009. On the eight old days:

| Eight days, matched on the book after | Old steps | New steps |
|---|---|---|
| **W, quiet and light** | -0.010 [-0.014, -0.007] | **-0.015 [-0.020, -0.009]** |
| the same under the lock rules | -0.006 [-0.011, -0.002] | -0.008 [-0.014, -0.003] |
| Withdrawals used | 94% | 40% |

**So the finding stands, and it was partly hidden.** The flaw did not make the effect here. In the real days it worked against it. But the first design could not have told, and that was a mistake: a comparison has to be tried where the answer is known to be nothing before it is used where the answer is wanted.

**It does not hang on the average either.** With the new steps and the clocks of M11 W is -0.014 with every stock equal, -0.008 for the median stock and -0.012 when stocks count by their withdrawals, and below zero on 101 of 114 stock-days (`m11/results/old_days_weights.tsv`).

**What it still does not say.** The new steps are five coarse facts about the book. Owners may have used finer facts that everybody can see, and others may leave because the owner left. W says that the place is worse than places that look the same, and not that the owner knew it.

## Third correction: the pattern is there, and chance can make one like it

*Added on 25 December 2026, after two more reviews of M11's plan. These numbers replace all earlier ones.*

**The comparison was still unfair.** A withdrawn order had to be light, less than a quarter of its queue, and to have somebody behind it. The ordinary order it was compared with did not have to be either. Now it does. A first version of this repair also described the ordinary order's book as if that order had left. It had not, and its shares still held the price, so W came out too low by 0.01 in a market of pure chance. That version is in the history (commit 38d53fc) and its numbers are not to be used. Now every book is described as it stands.

| Eight days, with the clocks of M11 | Second correction | Now |
|---|---|---|
| **W, quiet and light** | -0.014 [-0.019, -0.008] | **-0.016 [-0.020, -0.012]** |
| the same under the lock rules | -0.008 [-0.013, -0.002] | -0.008 [-0.012, -0.004] |

W is below zero on all eight days under both rules. Six versions of the comparison were run on these days, and W was between -0.018 and -0.014 in all of them.

**But W is not zero in every market without knowledge.** Ten made-up markets were tried in the end, and in eight of them W is within about 0.005 of zero (`m11/results/random_markets.tsv`). In one where young orders leave more often it is -0.006. And in one where owners leave completely at random, but trades come in runs on one side, it is **-0.013**. Trades do come in runs in real markets. So a number of this size can arise without any owner looking at anything.

**What has to be taken back.** The text above says that owners see something that the public book does not show, or that they do a little better than the book. This study cannot say that. It shows a pattern: after a quiet withdrawal the place is worse than places that look the same in five coarse facts. The pattern may come from what owners know, from public facts that the five leave out, or from the way trades cluster.

**Where the number comes from.** Places that owners give up fill more often, by 5 shares in 100 [4.0, 5.3], and a fill loses money. That is most of W. A filled share by itself does worse by 0.004 ticks under the checked rules, with an interval that includes zero, and better by 0.015 under the lock rules.

In the four index funds W is -0.035, and in the other stocks -0.008. Under the lock rules it is -0.011 and -0.006.

## Three questions asked afterwards

These were asked once the results were known, so they can suggest and not confirm. They use the same six days and light withdrawals.

**Is it only the missing shares?** Once an order has left, its queue is shorter, and a shorter queue is cleared more easily. The ordinary places keep their order, so part of W could be that and nothing else. The harder comparison matches each withdrawal on the book as it stood *after* the order was gone (`m9/ref/rebuild.py`). W for quiet, light withdrawals is then -0.013 [-0.017, -0.009] instead of -0.016, below zero on every day. For orders of less than a tenth of their queue it is -0.015 [-0.024, -0.007]. So a small part was the missing shares, and most of it was not.

**Are the owners only slow?** (`m9/after.py`, like the next.) Somebody who reads this feed with a delay could react to a change that these groups call old. Then W should shrink when the best prices have been still for longer. It does not: it is -0.015 [-0.021, -0.009] after 10 to 100 milliseconds of quiet, and -0.018 [-0.025, -0.011] after 100 milliseconds to one second. Longer quiet had too few withdrawals to count.

**Do they see more than imbalance?** W is -0.010 [-0.013, -0.007] when imbalance was against the order, and -0.020 [-0.027, -0.013] when it was in its favour. So owners add most exactly where the book looked good. The places they give up lose about 0.103 ticks a share in all three groups, whatever imbalance showed. The groups hold partly different stocks, so the comparison between them is rough.

## Which data

The eight old days, as in M7 and M8. The recorder was run on one stock of 30 December 2019 while it was being built, and only the number of withdrawals was read. The code is tried on 30 December 2019 and 30 January 2020, then committed and run once on the other six. M6's five test days are not touched.

## How the code is checked

- **The recorder** is M8's, with places that open at any moment. After that change it still writes M8's tables exactly.
- **A slow reference** finds the withdrawals, the ordinary moments, the state of the book and the fills again, from the raw messages and plain lists. It agrees on the synthetic days, and on all 182,182 ghosts of SBUX on 30 December 2019, a run made before the second ghost was added.
- **The analysis** is checked against a plain version that handles one place at a time, and on synthetic days where owners know a planted amount, and none. In those days withdrawals happen mostly when the queue is short, so an unmatched comparison finds a large false effect and the matched one must not.
- **A rebuild of the main numbers**, written from this document with data frames instead of the analysis code. It agrees on every day to six decimals.
- **Planted bugs.** 66 deliberate errors, four of them for the neighbours of ordinary orders, all of them caught. Three were missed at first, and each showed a gap in the tests that is now closed.

## Limits

- **Reasons are not observed.** An owner may cancel to trade elsewhere, to change size, or because a parent order is done. W averages over all of them.
- **One place, not one trader.** The ghost shows what the place was worth, not what the trader earned, who may have posted again a tick away.
- **One venue.** Quiet here does not mean quiet elsewhere. That is the point of the primary number, and also why its cause cannot be named.
