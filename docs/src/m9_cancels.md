# M9: What do real traders escape when they cancel?

*itchbook design document, milestone 9, 24 December 2026. The question, the comparison and the predictions below were written before the code, and committed with it before any market day was run. Everything here is exploratory, because all eight days have been used before.*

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

**A withdrawal** is a whole order that its owner takes away from the best price on its side: a delete, a cancel of all that is left, or a replace that moves it to another price. A replace at the same price is not one. The spread must be one tick, and the time between 10:00:00 and 15:55:00. There are hundreds of thousands a day, so one in four is used, chosen by a fixed scramble of the order's number and not by anything about the market.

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

## Which data

The eight old days, as in M7 and M8. The recorder was run on one stock of 30 December 2019 while it was being built, and only the number of withdrawals was read. The code is tried on 30 December 2019 and 30 January 2020, then committed and run once on the other six. M6's five test days are not touched.

## How the code is checked

- **The recorder** is M8's, with places that open at any moment. After that change it still writes M8's tables exactly.
- **A slow reference** finds the withdrawals, the ordinary moments, the state of the book and the fills again, from the raw messages and plain lists.
- **The analysis** is checked against a plain version that handles one place at a time, and on synthetic days where owners know a planted amount, and none. In those days withdrawals happen mostly when the queue is short, so an unmatched comparison finds a large false effect and the matched one must not.
- **Planted bugs.** 58 deliberate errors, all of them caught. Three were missed at first, and each showed a gap in the tests that is now closed.

## Limits

- **Reasons are not observed.** An owner may cancel to trade elsewhere, to change size, or because a parent order is done. W averages over all of them.
- **One place, not one trader.** The ghost shows what the place was worth, not what the trader earned, who may have posted again a tick away.
- **One venue.** Quiet here does not mean quiet elsewhere. That is the point of the primary number, and also why its cause cannot be named.
