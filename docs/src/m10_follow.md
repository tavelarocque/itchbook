# M10: When somebody leaves quietly, should you follow?

*itchbook design document, milestone 10, 24 December 2026. The question, the comparison and the predictions were written and committed before this comparison was run on any market day. It is a sequel to M9 and uses the same eight days, so everything here is exploratory.*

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

and it is computed in the same way for ordinary moments. **W(L)** is V(L) for the neighbour, minus V(L) at matched ordinary moments. L is 0, 10 and 100 microseconds, 1, 10 and 100 milliseconds, and 1 second. One millisecond is primary, as in M6 to M8.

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

## Which data

The recorder is run on the eight old days. Two design days first, then the other six once, with committed code. M6's five test days are not touched.

## How the code is checked

- M9's recorder gets a third ghost. M9's own numbers must come out unchanged from the new files.
- M9's slow reference picks the neighbour again and checks every field and fill.
- The analysis is compared with a plain version, and with synthetic days where the news is planted and fades at a known time.
- Planted bugs.

## Limits

All of M9's. And a follower is compared with somebody who stands still. If many people followed, the withdrawals themselves would change.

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
