# M12: What does guessing your place in the queue cost a backtest?

*itchbook design document, milestone 12, 26 December 2026. The question, the strategies, the measures and the predictions below were written before the first run on a market day, and committed with the code. Two design days come first, then the other six once. Everything here is exploratory, because all eight days have been used before.*

## Why this milestone

M4 measured how wrong the usual queue models are: shares ahead, fills that never happened, fills that were missed. That is an error in a count. Nobody trades a count. What a trader wants to know is whether the backtest gets the profit wrong, and whether it would make him choose the wrong strategy.

M6 to M10 could not answer that, because they followed single orders. An order was placed, watched and marked. A strategy is more than that. It has a position, it stops when the position is too large, and after a cancel it stands at the back again. The last point is a gap that M7 to M10 all name: they measure what a cancel avoids, and never what it costs to lose the place.

So M12 builds the missing tool and uses it once. The tool is a backtester that knows its real place in the queue. The use is one simple market maker, run twice on the same days: with the real place, and with a guess from sizes and prints.

## What exists already

- **Backtesters.** [hftbacktest](https://github.com/nkaz001/hftbacktest) does this for crypto and futures, with a first-in-first-out queue on order-by-order data and a family of guesses on price-level data. Its Level-3 tutorial plots one strategy on one futures contract for six days both ways, and says that the size of the difference depends on the strategy. M4 already uses its guesses. This milestone is not a new idea in backtesting. What it adds is NASDAQ's own messages, fill rules that M6 to M10 have tested one by one, and a check against a second version for every fill.
- **The error of the guess.** *Online Queue-Position Estimation from Level-2 Order Books Using Level-3 Supervision* ([arXiv 2612.36065](https://arxiv.org/abs/2612.36065)) measures it on 71 US stocks and leaves the economic side for later. *Same Book, Different Fills* ([arXiv 2609.13597](https://arxiv.org/abs/2609.13597)) shows on two Tokyo stocks that the assumption moves execution costs by 0.4 to 1.0 basis points, without orders to say which assumption is right.
- **This project.** M6 found that over five seconds a uniform guess flatters a fill by only 0.02 ticks. A maker's orders rest until the price moves, which can be minutes, and M4's errors grow with the queue. So the five-second answer may not carry over.

I looked for a study that puts a running strategy's profit under a guessed place next to its profit under the real one, over many stocks, and did not find one. The search was short.

## The exchange

**Events.** Reading a day of ITCH takes most of a minute, and a study needs thousands of runs. `itch-events` reads the day once and writes one flat file per stock, 24 bytes for each message that matters. Orders are numbered in the order they came. The replay then finds an order in a plain array instead of a hash table.

**Time.** A moment means: after every message with that time stamp or an earlier one. The strategy sees the book at the end of a moment. What it sends arrives after one fixed delay, one millisecond unless said otherwise. A real system has two delays, from the exchange to the strategy and back. A strategy that only reacts to the feed cannot tell them apart, because everything it does arrives late by their sum. So there is one number.

**Place.** NASDAQ puts a new order at the back of its price. Nothing overtakes it. A real order therefore stands before ours exactly when it came earlier, and its number says so. The shares ahead of us are the shares at our price when we arrive, minus whatever orders with a lower number lose after that. A replaced order gets a new number, as it gets a new place on the exchange.

**Fills.** The rules are those of M6. Under all of them a print fills us if nobody is ahead of us and the order that traded stood behind us or at a worse price. *Checked*, the main rule, adds the case in which a trade takes the whole level. *Strict* leaves that out. *Lock* also counts a new order from the other side that reaches our price. A strategy can have several orders in the way of one trade. The trade then fills the one at the best price first, then the older one, and never more shares in total than it had.

**Guesses.** With `queue="uniform"`, or any other of M4's eight models, the exchange decides fills from the guess and not from the count. The guess sees only what a price-level feed shows: the size at the price, and the prints. A replace at the same price shows as the difference in size. The real count is kept beside it, so every fill also records how many shares were really still ahead.

**Taking.** An order can also trade at once against what is displayed. It pays each level's price and can take no more than is shown.

**What it cannot do.** The replay does not react. If our order takes a trade, the order behind us still trades as it did that day, and nobody leaves because we are there. For 100 shares among thousands this is a small lie, and for large orders it would be a big one. A strategy that takes the same shares twice gets them twice. Halts cancel our orders. Auctions, odd-lot rules, fees and other exchanges are left out.

## How it is checked

1. **A slow version** (`m12/ref/exchref.py`) reads the raw messages and keeps every queue as a list with our orders in it. A random strategy joins, improves, crosses, stacks orders, takes and cancels under every guess, every rule and three delays. Every fill, every order and everything the strategy saw has to agree.
2. **M8's orders** (`m12/ref/against_m8.py`). A strategy that joins both sides every five seconds and leaves five seconds later must get exactly the fills in M8's tables, for real days, under all three rules.
3. **Planted bugs.** Each is one wrong line in the exchange, and the checks have to notice.
4. **hftbacktest**, as an outside opinion, on days it can read.

## The study

**The maker.** From 10:00 to 15:55 it keeps one order of 100 shares at the best bid and one at the best ask. When the best price moves, it cancels and joins the new best at the back. It stops adding on a side at 1,000 shares. That is all it knows. It comes in two versions:

- **stay** does only that.
- **leave** also cancels when imbalance turns against an order (below -0.5, M7's signal), and joins again when the book is back on its side (above 0).

Neither is meant to make money. A maker who only follows the best price is the simplest strategy whose result depends on its place, and everybody can check it.

**Stocks.** The twenty of M5 to M10. The main numbers are for the eight whose spread was one tick for at least 80% of the time on both design days: AMD, CRON, EBAY, INTC, MU, SBUX, T and VZ. Queues matter there. In a stock like AMZN there is almost no queue to be wrong about. The other twelve are reported next to them.

**Measures**, per stock and day:

| Name | Meaning |
|---|---|
| **F** | shares filled |
| **m** | profit per share filled, in ticks: the mid one second after the fill, minus the price, in the order's favour, plus the rebate. As in M6 to M10 |
| **T** | F x m, the ticks earned on the day |
| **dollars** | the plain result: cash, plus the position at the last mid, plus rebates. Reported, but a position held for hours makes it mostly noise |

- **Q1. How wrong is the backtest?** For each guess: F under the guess divided by F under the real place, minus one. And m under the guess minus m under the real place.
- **Q2. Does it choose wrongly?** m(leave) minus m(stay), and T(leave) minus T(stay), under the real place and under each guess.
- **Q3. Does leaving pay once the lost place is counted?** The same two numbers under the real place.

The limit on the position holds a maker back, and it holds one with too many fills back more. So the whole comparison is also made without a limit, and under the strict and the lock rule.

Main numbers: the uniform guess, because it is the textbook one, and the pessimistic guess, because it is the cautious default, with the checked rule. Stocks weigh equally within a day, and a day is one observation. The sizes that matter are 0.10 ticks for m, as since M6, and 10% for F.

## What I expect, written before any result

1. **The uniform guess fills 10 to 30% more shares than the real place.** M4: a sixth of its fills in long queues never happened, and it misses few.
2. **It flatters m, by 0.02 to 0.08 ticks.** Its extra fills are trades that did not go through the level. M8 found that those are the harmless ones.
3. **The pessimistic guess fills 5 to 20% fewer shares, and its m is lower by 0.01 to 0.05.** What it misses is again the harmless kind.
4. **The calibrated guess is within 5% on F and 0.02 on m.**
5. **No guess changes which version of the maker is better.**
6. **Leaving does not pay per share.** m(leave) minus m(stay) is within 0.05 of zero. T is better only because fewer shares are traded at a loss.

I have been wrong about signs in M6, M7 and M8, so 2 and 6 are the ones to watch.

## The design days

30 December 2019 and 30 January 2020, run on 26 December 2026. The first run wrote two columns under one name. The tests found that before any number was read, and the days ran again. The numbers are in `m12/results/design.tsv`. Eight one-tick stocks, checked rule, first day / second day:

| | Real place | Pessimistic | Calibrated | Uniform | Optimistic |
|---|---|---|---|---|---|
| m, stay | -0.158 / -0.265 | -0.205 / -0.293 | -0.189 / -0.285 | -0.105 / -0.236 | -0.062 / -0.208 |
| m, leave | -0.261 / -0.341 | -0.304 / -0.364 | -0.285 / -0.356 | -0.133 / -0.263 | -0.046 / -0.202 |
| shares filled against the real place, stay | | -7% / -4% | -5% / -3% | +7% / +4% | +17% / +9% |
| the same, leave | | -5% / -4% | -1% / -3% | +32% / +8% | +59% / +21% |
| fills with somebody still ahead, leave | 0 | 0 | 12% / 6% | 54% / 38% | 68% / 53% |
| **m(leave) - m(stay)** | -0.103 / -0.076 | -0.099 / -0.071 | -0.097 / -0.070 | -0.027 / -0.027 | +0.017 / +0.007 |

**Prediction 6 is wrong.** Leaving on the signal makes a filled share worse, by about 0.1 tick. I expected no difference.

**A third maker was added after these two days.** Two things happen when the maker leaves: it avoids the fills that would have come while it was away, and it comes back at the end of the queue. To tell them apart, **pause** acts on the same signal at the same moments and keeps its place. No exchange offers that. It is a what-if that only a simulator can run. Then

```
m(leave) - m(stay)  =  [m(pause) - m(stay)]  +  [m(leave) - m(pause)]
      leaving                the signal               the lost place
```

On the two days the lost place costs 0.090 / 0.048 ticks and the signal gives nothing: -0.013 / -0.029.

**What the same makers do where nobody knows anything.** M11 showed that differences between fills can come from the way queues empty. So the three makers also trade in the ten made-up markets of M11 (`m12/chance.py`).

**For the six days I now expect,** for the eight stocks and the checked rule:

- the uniform guess: shares +2 to +10% for stay, m too high by 0.02 to 0.06 for stay and by 0.06 to 0.14 for leave;
- the pessimistic guess: shares -2 to -8% for stay, m too low by 0.02 to 0.05;
- leaving: between -0.05 and -0.12, with the whole interval below zero;
- the lost place is the larger part of it, between -0.03 and -0.10, and the signal is within 0.04 of zero;
- the uniform guess shows less than half of what leaving costs;
- the optimistic guess is the only one that prefers leaving.
