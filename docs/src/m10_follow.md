# M10: When somebody leaves quietly, should you follow?

*itchbook design document, milestone 10, 24 December 2026. The question, the comparison and the predictions were written and committed before this comparison was run on any market day. It is a sequel to M9 and uses the same eight days, so everything here is exploratory. The numbers to quote are in "Third correction", which also changes the answer.*

## Where M9 leaves off

M9 found that the places owners give up quietly are worth about 0.016 ticks a share less than the same kind of place at an ordinary moment. Owners see something that the public book does not show. But the withdrawal itself is public. The moment it appears on the feed, everybody still in that queue learns that somebody just left.

So the natural question is whether the news is still worth something to them. A follower has to receive the message, decide, and send a cancel. That takes time.

## What is already known

That cancellations come in clusters and move the price is well documented. One study of the ITCH feed (*Fast and slow cancellations and trader behavior*) finds clusters of extremely high cancellation activity, and Eisler, Bouchaud and Kockelkoren ([arXiv 0904.0900](https://arxiv.org/abs/0904.0900)) show that cancellations push the price in their direction. Dahlström, Hagströmer and Nordén show that owners react to changes in the depth behind them. I found no study of what the remaining places in the queue are worth after somebody else leaves. The search was short, and these papers were read only as extracts.

## The question

**After a quiet, light withdrawal, is a place in the same queue still worse than it looks, for an owner whose cancel needs a millisecond?**

## The comparison

**The neighbour.** When an owner withdraws, one of the *other* real orders at the same price is picked at random, each with the same chance, and a ghost stands in its place from that instant for five seconds. It is M9's ghost in every other respect.

**The delay.** A cancel sent on the news works L later. Fills up to then cannot be avoided, and leaving saves only what comes after. So the value that counts is

```
V(L) = share filled later than L  x  m of those fills
```

and it is computed in the same way for ordinary moments. **W(L)** is V(L) for the neighbour, minus V(L) at matched ordinary moments. L is 0, 10 and 100 microseconds, 1, 10 and 100 milliseconds, and 1 second. With L = 0 every fill after the withdrawal counts, also one in the same nanosecond. One millisecond is primary, as in M6 to M8.

**Matched on the book after.** The follower can see that the queue is shorter. So the neighbour is matched on the book as it stands *after* the withdrawal: the imbalance, the size of the queue and the share of it ahead. What the shorter queue already says is then not counted as news. The pace and the time since the last change are those just before the withdrawal. The other matching rules are M9's.

**The owner's own place** is shown beside it, matched in the same way. M9's own rebuild gives -0.013 for it at L = 0.

## What is measured

| Name | Definition |
|---|---|
| **W follow, 1 ms** | the primary number: W(L) of the neighbour at one millisecond |
| W follow, other L | how fast the news loses its value |
| W own | the same for the place that was given up |
| V follow | what a follower would really escape, in ticks per share standing |
| placebo | W(L) for a random quarter of the ordinary moments |
| rate | quiet, light withdrawals per second on one side of one stock |

The size that matters stays 0.02 ticks per share standing. Counts and averages are M9's.

## What I expect, written before any result

1. **With no delay the neighbour's W is below zero but closer to zero than the owner's.** They stand in the same queue, so most of the news is shared.
2. **At one millisecond at least three quarters of it is left.** Fills are spread over seconds, and few come in the first millisecond.
3. **The primary number is between -0.015 and 0**, so below the size that matters.
4. **After one second less than half is left.**
5. **There are so many quiet withdrawals that following each of them means hardly ever standing**: more than one every ten seconds on each side.

If 1 is wrong and the neighbour's W is zero, then what M9 measured belongs to the owner's place and not to the moment. That would be hard to explain, because the two places differ only in order, and it would count against M9.

## The two design days

*30 December 2019 and 30 January 2020. The same two days were used to try the code, so they count for less.*

All of M9's numbers come out the same from the new files, except the placebo, which draws another random quarter.

| Ticks per share standing | 30 December 2019 | 30 January 2020 |
|---|---:|---:|
| **W follow, 1 ms** | **-0.004** | **-0.013** |
| W follow, no delay | -0.004 | -0.015 |
| W follow, 1 s | -0.002 | -0.004 |
| W own, no delay | -0.008 | -0.022 |
| W follow, 1 ms, lock rules | -0.001 | -0.002 |
| placebo, 1 ms | -0.003 | 0.003 |
| V follow, 1 ms | -0.057 | -0.193 |
| V ordinary, 1 ms | -0.053 | -0.181 |
| quiet, light withdrawals per second and side | 0.38 | 0.41 |

The neighbour's place is also worse than it looks, by a little more than half of what the owner's place shows. A millisecond costs about a seventh of it. After a second a third is left.

Two things already speak against following. The first day's number is hardly larger than its placebo. And under the lock rules, which let an order fill earlier, almost nothing is left. An effect that depends on how a fill is defined is not one to act on.

**What I expect from the six other days**, written before they are run:

1. W follow at 1 ms is between -0.014 and -0.003, and its interval lies below zero.
2. It is between 40% and 80% of W own at 1 ms.
3. Under the lock rules it is between -0.006 and 0.001.
4. Between 75% and 95% of W follow is left at 1 ms, and between 15% and 50% after 1 s.
5. The placebo is within 0.004 of zero.

No rule changes after this.

## Results

The six other days were run once on 24 December 2026, with the code of commit `ea50329`. Between 12 and 15 stocks a day meet the counts. 5% of the neighbours had no matching ordinary moments and were left out. Intervals are 95% over the six days, and all numbers are in ticks per share standing.

| | Six days |
|---|---|
| **W follow, 1 ms** (primary) | **-0.008 [-0.011, -0.006]** |
| the same under the lock rules | -0.005 [-0.008, -0.002] |
| W follow, no delay | -0.010 [-0.013, -0.007] |
| W follow, 0.1 s | -0.006 [-0.008, -0.003] |
| W follow, 1 s | -0.004 [-0.006, -0.001] |
| W own, 1 ms | -0.011 [-0.015, -0.008] |
| Placebo, 1 ms | 0.000 [-0.002, 0.001] |
| V follow, 1 ms | -0.096 [-0.121, -0.070] |
| Quiet, light withdrawals per second and side | 0.45 [0.29, 0.61] |

**Most of the news belongs to the queue and not to the place.** After somebody leaves quietly, a random other place in the same queue is worse than it looks too, on each of the six days and on both design days. At one millisecond it shows three quarters of what the owner's own place shows. The owner's place is the worse of the two on every day, by 0.003.

**A millisecond is not the obstacle.** It costs about a sixth of the effect. After a tenth of a second a little more than half is left, and after a full second a third. The bad fills come over seconds. So a follower does not need to win a race for this.

**But it is too small to act on.** A follower who leaves a millisecond later escapes a place that loses 0.096 ticks a share. Somebody who leaves at an ordinary moment, in a queue that looks the same, escapes 0.087. The withdrawal adds 0.008 to that, less than half of the 0.02 set beforehand as the size that matters. Under the lock rules it is 0.005, and on one day nothing.

**And the signal never stops.** There is a quiet, light withdrawal every two seconds or so on each side of each stock. Somebody who leaves after each one hardly ever stands in a queue. Every return starts at the back, and M8 found that a place at the front is worth more than one at the back. This study did not charge for that.

**What this means for M9.** If the neighbour had shown nothing, M9's number would have been hard to explain. It passes this test. The owners' withdrawals carry a little news about the next seconds, and everybody in the queue shares it.

**The predictions.**

| Prediction | Result |
|---|---|
| Before any day: W follow below zero, closer to zero than W own | Right, on every day |
| At least three quarters left at 1 ms | Right: 83% |
| Primary number between -0.015 and 0 | Right |
| Less than half left after 1 s | Right: 35% |
| More than one quiet, light withdrawal every ten seconds | Right: one every 2.2 seconds |
| After the design days: primary between -0.014 and -0.003, interval below zero | Right |
| Between 40% and 80% of W own | Right: 74% |
| Under the lock rules between -0.006 and 0.001 | Right on average. Two days were below -0.006. |
| 75% to 95% left at 1 ms, 15% to 50% after 1 s | Right |
| Placebo within 0.004 of zero | Right |

These are easier to get right than M9's were, because M9 had already seen the same days.

## Correction: every withdrawal instead of one in four

*Added on 25 December 2026. These numbers replace the ones above wherever they are quoted.*

M9's document explains why one withdrawal in four was too few. With every quiet, light withdrawal, the same days and the same rules (`m10/results/every_withdrawal_six.tsv`):

| Six days | One in four | Every one |
|---|---|---|
| **W follow, 1 ms** | -0.008 [-0.011, -0.006] | **-0.006 [-0.011, -0.002]** |
| the same under the lock rules | -0.005 [-0.008, -0.002] | -0.003 [-0.007, 0.002] |
| W follow, no delay | -0.010 [-0.013, -0.007] | -0.008 [-0.012, -0.003] |
| W follow, 0.1 s | -0.006 [-0.008, -0.003] | -0.003 [-0.007, 0.000] |
| W follow, 1 s | -0.004 [-0.006, -0.001] | -0.002 [-0.004, 0.001] |
| W own, 1 ms | -0.011 [-0.015, -0.008] | -0.009 [-0.014, -0.005] |

![What a place is worth after a quiet, light withdrawal, against matched ordinary moments: by the time that a cancel needs, and by fill rule at one millisecond. Six days, every quiet, light withdrawal, exploratory.](docs/figures/m10_follow.png)

**The answer to the question gets firmer: do not follow.** The news is worth 0.006 ticks a share, about a third of the size that matters. Under the lock rules it cannot be told from zero. After a tenth of a second it cannot either, so speed matters more than the text above says.

**The neighbour's number is below zero on all eight days** under the checked rules, and shows about two thirds of what the owner's place shows. That is still what M9 needed.

**The index funds are the exception to watch.** In SPY, QQQ, IWM and TQQQ the neighbour's number is -0.016 [-0.023, -0.010] over the eight days, near the size that matters, and in the other stocks it is -0.001 [-0.006, 0.004]. Under the lock rules the funds show -0.004 [-0.009, 0.001]. This was looked at after the results (`m11/weights.py` as it was at commit 2f01d02).

## Second correction: finer steps

*Added on 25 December 2026. The reason is in M9's document.*

With the steps that M11 uses, W follow after one millisecond is -0.007 [-0.011, -0.002] on the eight old days, and -0.002 [-0.007, 0.003] under the lock rules. With the old steps the eight days gave -0.005 and -0.001. The answer does not change: do not follow. In made-up markets without knowledge the number is between 0.002 and 0.006 and not zero, so the news may be worse than it looks here by a few thousandths of a tick. That is small against the 0.02 that matters.

## Third correction: the answer was too firm

*Added on 25 December 2026. The reason is in M9's document. These numbers replace all earlier ones.*

The neighbour of a withdrawn order was compared with an order picked at random in a book of the same kind. But it stands in a queue that a light order has just left, and such queues are deeper than others that look the same. In made-up markets where nobody knows anything and fills lose money, W follow after a millisecond was therefore between 0.021 and 0.029. It should be zero. That is more than the size this study called important, and it hid a loss.

Now neighbours are compared with neighbours. The recorder also picks a neighbour for each ordinary order (`--pairs`), and it is used if that ordinary order is light. In the same markets W follow is then between -0.007 and 0.002, and between -0.012 and 0.0005 under the lock rules. On the eight old days, with the clocks of M11:

| Eight days | Second correction | Like with like |
|---|---|---|
| **W follow, 1 ms** | -0.006 [-0.011, -0.002] | **-0.016 [-0.023, -0.010]** |
| the same under the lock rules | -0.002 [-0.007, 0.003] | -0.008 [-0.014, -0.002] |
| W follow, no delay | | -0.018 [-0.026, -0.011] |
| W follow, 0.1 s | | -0.014 [-0.019, -0.008] |
| W follow, 1 s | | -0.009 [-0.014, -0.005] |
| W own, no delay | -0.014 [-0.019, -0.008] | -0.018 [-0.022, -0.014] |

**What changes.** The text above says that the news is worth a third of the size that matters, and that the answer is firm. Neither holds. Another place in the same queue is about as much worse as the place that was given up. A millisecond costs a tenth of that, and half of it is still there after a second. The interval reaches past 0.02.

**What stands.** The news belongs to the queue and not to the place. And there is a quiet, light withdrawal every two seconds on each side, so whoever follows each of them hardly ever stands in a queue. What that costs is not measured here.

**What is open.** Under the lock rules the number is half as large, and there the made-up markets are off by up to 0.012 in the same direction. So whether following pays is not answered by this study, in either direction. That is why M11 reports W follow and makes no claim about it.

## Which data

The recorder is run on the eight old days. Two design days first, then the other six once, with committed code. M6's five test days are not touched.

## How the code is checked

- M9's recorder gets a third ghost. M9's own numbers must come out unchanged from the new files.
- M9's slow reference picks the neighbour again and checks every field and fill.
- The analysis is compared with a plain version, and with synthetic days where the news is planted and fades at a known time.
- Planted bugs: 18 deliberate errors in what M10 adds, all caught. M9's own were run again for the lines that changed.

## Limits

All of M9's. And a follower is compared with somebody who stands still. If many people followed, the withdrawals themselves would change.
