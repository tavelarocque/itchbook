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

A swept level is the exception. It fills everything we have at that price, however small the trade was. The idea behind the rule is that whoever emptied the level would have taken a little more, and M6 tested that on real orders at one-tick spreads. But a small order can empty a level that is almost gone. If a sweep may give us no more shares than the trade had, the errors in m below change by 0.001 or 0.002, while the pessimistic guess fills 7.5% too few shares for the maker that stays instead of 4.3% (a side run on the six days, not in the tables). So the counts of shares lean on this rule and the profits per share do not.

Some details matter for anybody who wants the same numbers. An order that would trade on arrival is rejected. A hidden trade beyond our price fills us. A guess is a fraction: less than half a share ahead counts as nobody, and what gets past the queue is rounded to whole shares.

**Guesses.** With `queue="uniform"`, or any other of M4's eight models, the exchange decides fills from the guess and not from the count. The guess sees only what a price-level feed shows: the size at the price, and the prints. A replace at the same price shows as the difference in size. The real count is kept beside it, so every fill also records how many shares were really still ahead.

**Taking.** An order can also trade at once against what is displayed. It pays each level's price and can take no more than is shown.

**What it cannot do.** The replay does not react. If our order takes a trade, the order behind us still trades as it did that day, and nobody leaves because we are there. For one order of 100 shares among thousands this is a small lie, and for large orders it would be a big one. A maker that is always there is not so small. In the eight stocks of the study the one that stays trades as much as 12% of all shares that traded on NASDAQ in those hours, and 35% on one day in SBUX. In life those shares would have been missing for the orders behind. So "the real place" below means a real queue in a market that did not notice us. A strategy that takes the same shares twice gets them twice. Halts cancel our orders. Auctions, odd-lot rules, fees and other exchanges are left out.

## How it is checked

1. **A slow version** (`m12/ref/exchref.py`) reads the raw messages and keeps every queue as a list with our orders in it. A random strategy joins, improves, crosses, stacks orders, takes and cancels under every guess, every rule and three delays. Every fill, every order and everything the strategy saw has to agree.
2. **M8's orders** (`m12/ref/against_m8.py`). A strategy that joins both sides every five seconds and leaves five seconds later must get exactly the fills in M8's tables, for real days, under all three rules.
3. **Planted bugs.** Each is one wrong line in the exchange, and the checks have to notice.
4. **hftbacktest**, as an outside opinion (`m12/ref/against_hftbacktest.py`).
5. **The makers**, written again on the slow version (`m12/ref/makerref.py`). That one decides at the end of every single moment and works out its results fill by fill.

What came out, on 26 December 2026:

| Check | Result |
|---|---|
| Random strategy, 360 runs on synthetic days, the drawn guess below included | no differences in 227,101 fills |
| Random strategy, ten minutes of SBUX, 11 runs | no differences |
| M8's orders on 30 December 2019 and 30 January 2020, three rules | 1,022,400 orders, no differences |
| hftbacktest 2.4.4, six stock-days, orders of one share | 55,380 orders. 13,988 filled in both at the same nanosecond, 39,466 in neither, 1,926 differ for a known reason |
| The makers written again, synthetic days | 72 runs, 4,075 fills, no differences |
| The makers written again, eight whole real days (added on 27 December 2026) | 560 runs of five stocks a day, 302,401 fills. No differences, apart from one tie |
| An exchange and the makers written from this document alone, by an outside review | 27 runs on 30 December 2019. At first none agreed, because this text left five things open or told them wrongly. With those settled all 27 agree in every number. They are in the text now |
| Planted bugs | 106 of 106 caught. At first four in the makers were missed, because their second version was not yet among the checks. The outside review planted 18 more and found ten that nothing noticed, all in the scripts of the study and none in the exchange. They have tests now and are among the 106 |

The known reason is a rule. When our order is alone at its price and a trade takes place beyond it, we count a fill. hftbacktest waits until the other side arrives. Nearly all of those cases are in TSLA, where the spread is wide.

**What the whole days showed.** Until 27 December 2026 the second version of the makers had only seen synthetic days, and those were over before the maker's own day was. On the first real day it filled one order too many. At 15:55 a maker takes back what still rests, and the second version had forgotten to. The simulator was right, so no number in this document changes. But "no differences" had been said about days on which that line of the code never ran. The synthetic days now go on after the end, and a planted bug makes sure of it (`m12/ref/runsref.py`, `m12/planted_confirm.py`).

The tie is of another kind. A guessed place is a fraction, and once in these runs exactly 77.5 shares got past it. The last digit of a sum decided whether that became 77 or 78, and the two versions add in another order. It moves one share between two prints of the same moment.

**Speed.** One day of AMD, 1.5 million events, takes 0.06 seconds with a simple strategy written in Python, and one to two seconds with a strategy that looks at every change of size. A study of thousands of runs fits into an evening on a laptop.

## The study

**The maker.** From 10:00 to 15:55 it keeps one order of 100 shares at the best bid and one at the best ask. When the best price moves, it cancels and joins the new best at the back. It stops adding on a side at 1,000 shares: an order is sent only if all 100 fit, and taken back when they no longer do. While that cancel is on its way the position can go a little past the limit. That is all it knows. It comes in two versions:

- **stay** does only that.
- **leave** also cancels when imbalance turns against an order (below -0.5, M7's signal), and joins again when the book is back on its side (above 0). The signal also decides every other joining, the first one of the day and those after a fill or a move of the price: no order goes out while imbalance is not above 0.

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

**A third maker was added after these two days.** Two things happen when the maker leaves: it avoids the fills that would have come while it was away, and it comes back at the end of the queue. To tell them apart, **pause** acts on the same signal and keeps its place while it is away. No exchange offers that. It is a what-if that only a simulator can run. Then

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

## Results

The six remaining days ran once on 26 December 2026, with the code of commit `88bfd39`. Intervals are 95% over the six days. Eight one-tick stocks, checked rule. A separate script that shares no code with `analyse.py` gives the same numbers.

**What a guess does to the backtest.**

| Guess | Shares filled, stay | m, stay | Shares filled, leave | m, leave |
|---|---|---|---|---|
| Pessimistic | -4.3% | -0.028 [-0.034, -0.022] | -3.9% | -0.023 [-0.027, -0.018] |
| Calibrated on another day | -3.4% | -0.021 [-0.025, -0.018] | -2.7% | -0.017 [-0.021, -0.013] |
| Front3 | -2.7% | -0.018 [-0.021, -0.014] | -1.1% | -0.007 [-0.013, -0.002] |
| Power3 | +0.2% | 0.001 [-0.001, 0.003] | +3.7% | 0.016 [0.009, 0.024] |
| Power2 | +1.2% | 0.009 [0.005, 0.012] | +5.5% | 0.027 [0.016, 0.039] |
| **Uniform** | +4.0% [2.7, 5.3] | **0.033 [0.020, 0.045]** | +10.4% [6.6, 14.2] | **0.063 [0.036, 0.089]** |
| Log | +6.1% | 0.042 [0.028, 0.057] | +13.8% | 0.083 [0.050, 0.115] |
| Optimistic | +10.4% | 0.066 [0.049, 0.082] | +23.1% | 0.126 [0.086, 0.165] |

With the real place the two makers lose 0.188 and 0.243 ticks a share. The uniform guess says 0.155 and 0.180.

**The error depends on the strategy.** The same guess is twice as wrong about the maker that leaves. Under the uniform guess 23% of the first maker's shares were filled with somebody still ahead of them, and 40% of the second's.

My first explanation was that the second maker keeps coming back to the end of a queue, where a guess has the most to be wrong about. The third maker shows that this is mostly wrong. The one that pauses never loses its place, and the uniform guess flatters it by 0.057 [0.037, 0.077], nearly as much. 37% of its shares are filled too early. So most of it is the signal. A maker that acts on it is away when its own side of the book is thin. At those moments the queue is nearly gone, and the guess and the truth agree that the order is close to the front. What is left are the fills on a side that is still full. There a real order is seldom first, and the guess often says that it is.

Having believed one explanation too early, I tested the second one (`m12/when.py`). These are the fills of the maker that stays, sorted by imbalance on its own side just before each fill:

| Imbalance before the fill | below -0.5 | -0.5 to 0 | 0 to 0.5 | above 0.5 |
|---|---|---|---|---|
| Part of the shares filled, real place | 65% | 25% | 8% | 2% |
| Uniform guess: shares filled too early | 16% | 35% | 45% | 47% |
| Uniform guess: shares too many | -1% | +16% | +28% | +29% |
| Uniform guess: error in m | 0.018 [0.009, 0.026] | 0.050 [0.030, 0.071] | 0.098 [0.055, 0.142] | 0.086 [0.035, 0.136] |

I had written down less than 20% too early and at most 5% too many below -0.5, and more than 40% and 20% above 0. All four hold. Two thirds of all fills come when the own side is nearly gone, and there the guess does little harm. It is five times as wrong when the side is full. A maker that avoids the first kind is left with the second.

A queue model that has been tested with one strategy has not been tested for another.

**Per share, and not per day** (added on 28 December 2026, after a second outside review). All of this is about one filled share. In ticks earned over the day it is the other way round. There the uniform guess adds 5,558 ticks a stock for the maker that stays and 2,501 for the one that leaves, on all six days in this order, because the first one fills several times as many shares. So the guess is worse about a share of the second maker, and worse about the day of the first. Both are true, and which one matters depends on what somebody compares: the quality of the fills, or the money of the day.

**A good average can be two errors.** Power3 is right to a thousandth of a tick for the maker that stays. Yet 15% of its fills come too early. It misses about as many others, and the two cancel. For the maker that leaves they do so only in part.

![Left: error in the profit per share under each guess, for both makers. Right: what leaving on the signal seems to change, with the real place and under each guess. Six days, exploratory.](docs/figures/m12_guess.png)

**Leaving does not pay per share.** With the real place, a maker that cancels when imbalance turns against it, and joins again when the book is back on its side, earns 0.055 ticks less on each share than one that stays [-0.074, -0.036]. It is below zero on all six days and in all eight stocks.

| Part | Ticks a share |
|---|---|
| the signal: pause against stay | -0.022 [-0.043, 0.000] |
| the lost place: leave against pause | -0.033 [-0.046, -0.021] |
| together | -0.055 [-0.074, -0.036] |

The third maker is not as clean as I first wrote, and an outside review found it. Like the one that leaves, it waits for the signal before it joins at a new price, so it joins later than the one that stays. That is a worse place, booked as signal. And a trade that would have used up its paused order passes it by, so that it stands first for the next one. No real order gets that. `m12/parts.py` measures both. The cleanest version of the signal needs no third maker at all: take the fills of the maker that stays, and keep those at moments when the other one would have had an order out. They are the same orders at the same places.

| Part | Ticks a share |
|---|---|
| the signal alone: stay's own fills while the signal says "in" | -0.020 [-0.041, 0.000] |
| trades pass the paused order | +0.009 [0.005, 0.013] |
| the paused maker joins late | -0.010 [-0.012, -0.008] |
| the lost place, as above | -0.033 [-0.046, -0.021] |

The two faults cancel, so the split survives, by luck and not by design. Without them it is 0.020 for the signal and 0.035 [0.020, 0.049] for the place.

This is the number that M7 to M10 did not have. They found that the warning avoids good fills as often as bad ones, and left open what giving the place up costs. It costs 0.033 ticks on every share that still fills, on top of a signal that brings nothing and perhaps costs something: over the 160 stocks below it is -0.017 [-0.026, -0.007]. Which of the two parts is larger depends on how one counts. Without the limit on the position they are equal. The maker that leaves still loses less over the day, because it trades 70% fewer shares and every share loses. Not trading at all would lose nothing.

**The uniform guess hides about half of what leaving costs.** It shows -0.025 where the real place shows -0.055. The difference is 0.030 [0.015, 0.045]. Most of it is in the first part. The guess makes the signal look harmless, 0.003 where it is -0.022, and gets the lost place about right, -0.028 for -0.033. Under the pessimistic and the calibrated guess nearly all of the cost is there: -0.049 and -0.050. The optimistic guess finds nothing at all, 0.005 [-0.027, 0.038].

**Is it large?** Not against the 0.10 ticks that I set as the size that matters. For these two makers only the optimistic guess is further off than that. When two makers are compared, part of the error cancels, because the guess flatters both. What is left is 0.030, against a difference of 0.055. So the uniform guess gets about half of an answer like this one, and still names the right maker. The pessimistic and the calibrated guess are off by only 0.005 there. This is one comparison. Others may do better or worse.

**For the other twelve stocks the answer depends on the fill rule.** I first wrote that the place does not matter where the queue is short. That is what the main rule says, and the outside review showed that the rule says it by itself:

| Error of the uniform guess, twelve stocks | stay | leave |
|---|---|---|
| Checked, the main rule | 0.008 [0.004, 0.012] | 0.012 [0.011, 0.013] |
| Lock | 0.014 [0.003, 0.026] | 0.038 [0.021, 0.055] |
| Strict | 0.019 [0.012, 0.027] | 0.048 [0.022, 0.075] |

Under the main rule 70% of these stocks' shares are filled because a level was swept, and then no guess is asked. In the eight stocks it is about a third. M6 tested that rule on real orders only where the spread is one tick. So for wide spreads I know that the error is smaller for the maker that stays, and not how small it is for the other one. Part of the larger numbers is AMZN. Without it leave has 0.014, 0.022 and 0.034.

**In the eight stocks the rules for fills and the limit do not change much.** Under the strict rule, under the lock rule and without a limit on the position, the uniform guess is too high by 0.030 to 0.034 for stay and by 0.063 to 0.067 for leave, and leaving costs 0.058 to 0.062. The strict rule does change the count of fills. There the guesses fill 37% too few or 21% too many shares, because no swept level puts them right.

**It is not an effect of the clock.** A guess that fills too early is also marked too early, so a mark one second after the fill could flatter it for that reason alone. Then the error would fade with a later mark. It does not (`m12/results/sensitivity.tsv`, run after the results above):

| Mark after | Uniform, stay | Uniform, leave | The lost place | Leaving, in all |
|---|---|---|---|---|
| 1 second | 0.033 [0.020, 0.045] | 0.063 [0.036, 0.089] | -0.033 [-0.046, -0.021] | -0.055 [-0.074, -0.036] |
| 5 seconds | 0.026 [0.015, 0.037] | 0.055 [0.036, 0.075] | -0.031 [-0.041, -0.021] | -0.073 [-0.096, -0.050] |
| 30 seconds | 0.023 [0.009, 0.037] | 0.049 [0.035, 0.064] | -0.028 [-0.039, -0.016] | -0.049 [-0.088, -0.011] |
| 2 minutes | 0.027 [0.017, 0.036] | 0.054 [0.044, 0.065] | -0.027 [-0.036, -0.018] | -0.029 [-0.115, 0.057] |

After two minutes the price has moved so much that leaving can no longer be told from staying. The error of the guess and the cost of the place still can. With a delay of ten microseconds, or of twenty milliseconds, instead of one, the uniform guess is off by 0.020 and 0.035 for stay and by 0.069 and 0.056 for leave, and the lost place costs 0.041 and 0.026.

**Where the maker leaves** is a choice too, and -0.5 is only M7's. With other limits, run last of all:

| Leaves when imbalance is below | -0.1 | -0.3 | **-0.5** | -0.7 | -0.9 |
|---|---|---|---|---|---|
| Uniform guess, leave | 0.053 | 0.063 | **0.063** | 0.056 | 0.044 |
| Leaving, in all | -0.078 [-0.102, -0.054] | -0.070 | **-0.055** | -0.040 | -0.022 [-0.032, -0.012] |
| of it the signal | -0.011 | -0.017 | **-0.022** | -0.024 | -0.018 |
| of it the lost place | -0.067 [-0.089, -0.045] | -0.052 | **-0.033** | -0.016 | -0.003 [-0.005, -0.002] |
| Leaving, as the uniform guess shows it | -0.057 | -0.039 | **-0.025** | -0.016 | -0.010 |

Leaving is worse than staying at every limit, and no limit makes the signal pay. The bill for the place is no constant. It is large for a maker that leaves often and close to nothing for one that leaves only when its queue is almost gone, because then there is no place left to lose. The guess hides between a quarter and 60% of what leaving costs.

**In the made-up markets** the lost place costs between 0 and 0.035 ticks, so such a cost can arise where nobody knows anything. This supports less than it seems to. In the markets where the place costs 0.03 the maker that stays earns money. In the three where it loses, as in real life, the place costs at most 0.0015. The error of the uniform guess is no copy either. For the maker that stays it is below zero in four of these markets, nothing in three, and above zero in three, by 0.016 at most. The signal is another matter. In nine of the ten, acting on it makes the shares that are left better, by 0.03 to 0.25 ticks, because of the way queues empty. In the tenth it does nothing. On the real days it does not. Whatever cancels that gain in real life is not in those markets.

**The predictions.**

| Prediction | Result |
|---|---|
| 1. Uniform fills 10 to 30% more | Wrong for stay (4%), right at the edge for leave (10%) |
| 2. It flatters m by 0.02 to 0.08 | Right |
| 3. Pessimistic fills 5 to 20% less, m lower by 0.01 to 0.05 | The count was a little less wrong than I thought (4%). m was right |
| 4. Calibrated within 5% and 0.02 | Right for leave, just missed for stay (-0.021) |
| 5. No guess changes which maker is better | Right in total. Per share the optimistic one cannot tell them apart |
| 6. Leaving is within 0.05 of staying | Wrong. It is worse, by 0.055 |
| After the design days | All right on average. Leaving came out near the small end of what I expected |

**What this does not show.** The days are old and have been used before. The truth here is the real queue together with assumed fill rules, and no order was ever sent. The makers are simple on purpose. A maker with a better reason to leave than imbalance would get a different answer for the signal. The bill for the place depends on how often it leaves, and from how far back.

## When does it matter?

*Added on 26 December 2026, after the results above and before this part was run. Exploratory like the rest.*

In the eight stocks with long queues the guess mattered, and in the other twelve it mattered less under the main rule. Two groups are not much of a rule. Somebody with price-level data for another market wants to know when to worry. So the same makers run on many more stocks, sorted by how long the queue is that they join.

**Stocks.** All 160 that trade above 5 dollars, print at a one-tick spread at least 90% of the time and trade at least 100,000 shares on every one of the eight days (`data/universe.tsv`, picked by `m12/wide.py --symbols`). The rule looks at all eight days, so also at the six that are measured. Seven of the first eight are among them, so the numbers are also given without those.

**Length of the queue.** The shares ahead of the staying maker when it joins, averaged over its orders and over the two design days. The stocks are cut into five equal groups by it. They stay in their group for the other six days, on which everything else is measured.

**What I expect:**

1. The uniform guess flatters the maker that stays by less than 0.01 ticks in the shortest fifth and by more than 0.03 in the longest.
2. In every fifth the error is larger for the maker that leaves.
3. The error of the pessimistic guess grows with the queue too, and stays smaller than that of the uniform guess in the longest fifth.
4. The lost place costs more where the queue is longer.
5. Over the stocks, the rank correlation between the length of the queue and the error of the uniform guess is above 0.5.

### What came out

Run once on 26 December 2026 with the code of commit `8b0457d`: the design days for the groups, the other six for the numbers (`m12/results/wide.tsv`). 32 stocks in each fifth, checked rule, ticks a share.

| Fifth, by length of the queue | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|
| Shares ahead on joining, middle stock | 461 | 847 | 1,436 | 2,291 | 8,118 |
| Uniform guess, stay | 0.012 [0.008, 0.015] | 0.016 | 0.026 | 0.032 | **0.070 [0.053, 0.087]** |
| Uniform guess, leave | 0.021 [0.016, 0.027] | 0.032 | 0.045 | 0.060 | **0.120 [0.084, 0.156]** |
| Pessimistic guess, stay | -0.024 [-0.028, -0.019] | -0.029 | -0.035 | -0.042 | -0.051 [-0.066, -0.036] |
| Pessimistic guess, leave | -0.024 [-0.028, -0.020] | -0.029 | -0.034 | -0.039 | -0.038 [-0.048, -0.028] |
| The lost place | -0.018 [-0.022, -0.013] | -0.023 | -0.030 | -0.034 | -0.047 [-0.065, -0.030] |
| Leaving, in all | -0.034 [-0.043, -0.025] | -0.039 | -0.052 | -0.052 | -0.059 [-0.086, -0.032] |

![Error of the uniform and the pessimistic guess in the profit per share, by length of the queue, for both makers. Six days, 160 stocks, exploratory.](docs/figures/m12_length.png)

**The first finding holds on stocks it was not made on.** Without the seven stocks that were in the first study too, 153 are left. For them the uniform guess is off by 0.031 [0.023, 0.038] for the maker that stays and by 0.055 [0.040, 0.070] for the one that leaves. Leaving costs 0.047 [0.034, 0.059] and the lost place 0.030 [0.022, 0.038]. Every stock counts the same here. If every share counts the same, the errors over the 160 are 0.022 and 0.036.

**The error grows with the queue.** It rises in every step, for both makers. In the longest fifth, behind some eight thousand shares, the uniform guess is wrong by 0.120 for the maker that leaves. That is more than the 0.10 ticks that I call important, although the interval starts at 0.084. There 60% of that maker's simulated shares are filled with real orders still ahead.

**The truth lies between the two simplest guesses, for the profit per share.** This was seen after the run and not predicted. How often the real place gives a number between the pessimistic and the uniform backtest, 160 stocks, main rule:

| | Stock-days, stay | Stock-days, leave | Averages of a stock, stay | Averages of a stock, leave |
|---|---|---|---|---|
| m, one second after the fill | 97% | 95% | all 160 | all 160 |
| Ticks earned on the day | 96% | 87% | all 160 | all 160 |
| Dollars on the day | 44% | 50% | half | 46% |

Half of this has to be so. An order that is never moved up by a withdrawal cannot stand nearer the front than the real one, so it fills later. That later fills are worse, and that the uniform guess is too far in front, are findings. The second one needs withdrawals to come mostly from behind.

Somebody who only has prices and sizes can use it. Run the backtest with both guesses. If the answer is the same, the place in the queue hardly decides it. If it is not, only order-by-order data can settle it. The limits are as important as the rule. It is for stocks with a one-tick spread: in the twelve others m lies between in 53 and 44 of 72 stock-days. It is for the profit per share. The dollars of a day are mostly a bet on the position, and there it says nothing. Under the strict rule the ticks earned on a day never lie between, in the eight stocks. A difference between two strategies need not lie between either: for m(leave) - m(stay) it does on 43% of the stock-days.

**The predictions.**

| Prediction | Result |
|---|---|
| 1. Uniform, stay: below 0.01 in the shortest fifth, above 0.03 in the longest | The first is just wrong (0.012), the second right (0.070) |
| 2. The error is larger for the maker that leaves, in every fifth | Right for the uniform guess. The pessimistic one is not worse for that maker |
| 3. The pessimistic error grows too, and is the smaller one in the longest fifth | Right for the maker that stays. For the other it stops growing |
| 4. The lost place costs more in longer queues | Right, 0.018 to 0.047 |
| 5. Rank correlation above 0.5 | Right, 0.61 [0.52, 0.70] |

Length is not the only thing that differs between these groups. Stocks with long queues are cheaper (13 dollars against 33 for the middle stock), their price moves less (the staying maker sends 1,305 orders a day there against 6,100), and sweeps fill fewer of its shares (19% against 45%). The groups describe where the error is large. They do not prove that length alone makes it so.

## Can the guess be made better?

*Added on 26 December 2026, after everything above and before this part was run. Exploratory.*

Even the calibrated guess is wrong, and always in the same direction: it fills too little and shows too small a profit. M4 found the reason. When an order is replaced at its own price it goes to the back, and everybody behind it moves up. The size at the price does not show it. That is 6.6% of everything that leaves from ahead, and no guess that only looks at visible withdrawals can credit it.

It can be expected, though. Instead of asking how many of the shares that *visibly* left stood ahead, ask how far the order really moved up for every 100 shares that visibly left, the unseen moves in between included. The curve has the same form and uses the same data as before when it is applied. Only the question it is fitted to is different (`m12/fit.py`). I call this guess **expecting**. It is fitted on the 160 stocks of one design day and used on all other days. The design day itself gets the curve of the other one.

If it works, somebody with order data for a few days can make backtests on price-level data for all the others that get the profit about right.

**What I expect:**

1. For the maker that stays, the error in m is within 0.010 ticks of zero, in the eight stocks and over the 160.
2. For the maker that leaves, within 0.015.
3. It is closer to the real place than the calibrated guess for both makers.
4. In the longest fifth it is still wrong by less than 0.03 for both.
5. It does not fix the single fills. More than 5% of the shares are still filled too early.

**The design days said no.** On 30 December 2019 and 30 January 2020 the expecting guess is hardly better than the calibrated one: -0.022 against -0.026 for the maker that stays in the eight stocks, and -0.023 against -0.027 over the 160. Prediction 1 is wrong, and my explanation of the error is mostly wrong with it. The moves nobody can see are a small part of it. They are smaller than I knew when I wrote this. The outside review counted them for these makers, and so did I afterwards: 0.2% of the way up for the one that stays and 0.3% for the one that leaves. The 6.6% belong to M4's orders, which stood in all sorts of places. So the new curve differs from M4's for another reason: it is fitted on the orders of these makers, who join at the best price, with every stock counting the same.

**A second idea, from what those days showed.** Even in the shortest queues these guesses are too slow. They move an order up by a fraction of every withdrawal, so they are always a little behind somebody. In reality a withdrawal is all or nothing. Either it stood ahead or it did not, and quite often the last order ahead is simply gone. An average place is not the place of an average order. A fill asks whether *nobody* is ahead, and an average never says so.

So the **drawn** guess throws a coin at every withdrawal: with the probability that the curve gives, all of the shares stood ahead, otherwise none did. On average it is nearly the same guess as before. The coin depends only on the order and on how many withdrawals it has seen, so every run can be repeated. It is run with both curves.

| Design days, error in m, 160 stocks | stay | leave |
|---|---|---|
| Calibrated | -0.027 | -0.020 |
| Expecting (the curve of the makers' own orders) | -0.023 | -0.015 |
| Drawn from the visible (the coin) | -0.022 | -0.015 |
| Drawn (both) | -0.017 | -0.007 |

**For the six days I now expect** that drawn is the best of the four for both makers in the eight stocks and over the 160, that it is still too low for the maker that stays (between -0.010 and -0.020), and that it is within 0.012 of zero for the one that leaves. There will be no third idea after this. Every further one would be fitted to the same few days.

### What came out of the better guess

Run once on the six days with the code of commit `15ffa5c`. Error in the profit per share, ticks:

| Guess | Eight stocks, stay | Eight stocks, leave | 160 stocks, stay | 160 stocks, leave |
|---|---|---|---|---|
| Uniform | 0.033 | 0.063 | 0.031 | 0.055 |
| Pessimistic | -0.028 | -0.023 | -0.036 | -0.033 |
| Calibrated | -0.021 [-0.025, -0.018] | -0.017 [-0.021, -0.013] | -0.028 [-0.034, -0.023] | -0.024 [-0.030, -0.019] |
| Expecting | -0.020 | -0.014 | -0.026 | -0.021 |
| Drawn from the visible | -0.018 | -0.012 | -0.024 | -0.019 |
| **Drawn** | **-0.016 [-0.018, -0.013]** | **-0.008 [-0.012, -0.003]** | **-0.021 [-0.025, -0.017]** | **-0.015 [-0.018, -0.011]** |
| Front3 of hftbacktest, no fit | -0.018 [-0.021, -0.014] | -0.007 [-0.013, -0.002] | -0.024 [-0.029, -0.019] | -0.016 [-0.019, -0.012] |
| Power3 of hftbacktest, no fit | 0.001 [-0.001, 0.003] | 0.016 [0.009, 0.024] | -0.004 [-0.006, -0.003] | 0.008 [0.006, 0.011] |

The last two rows were left out at first. The outside review asked for them, and for the 160 stocks they were run after everything else.

**A little better, and not solved.** The drawn guess beats the calibrated one for both makers and in both sets of stocks. It removes a quarter of the error for the maker that stays and 40 to 55% for the one that leaves. What is left is still clearly below zero. The two repairs, a curve from the makers' own orders and the coin, each do a part. The curve is clean by day: it comes from one design day and is used on the six others. It is not clean by stock or by strategy, because it is fitted on the same 160 stocks and the same two makers.

**What is left says something.** I kept the guesses beside the real place of the same orders and looked at each trade at their price (a side run, eight stocks, six days). For the maker that stays, the real order is first in line at 23% of these trades. The curve without the coin says so at 10%, and with it at 14%. For the maker that leaves it is 13% against 8% and 11%. So an average place does hide being first, and the coin repairs about a third to a half of that. The average place is about right all the while: 855 shares ahead in both for the maker that stays. The coin itself moves the order 2% nearer the front, because the curve bends, and part of the gain is that.

The real place still moves up faster when it counts. Curve and coin both assume that a withdrawal says nothing about the next one and nothing about the trade that may follow. In life the front of a queue often empties just before the price goes. A guess would have to know that moment, and not only the place. I have not tested this explanation.

**In practice my guess is not the one to use.** Front3 is as good as the drawn guess and needs no order data. Power3 is better than both over the 160 stocks. I had called that luck, because its fills are wrong one by one: 12% of its shares for the maker that stays, and 27% for the other, come too early, and it misses about as many. But the two errors cancel in most stocks and not only on average. The mean absolute error of a stock is 0.007 and 0.011 for power3, against 0.022 and 0.019 for the drawn guess. So on these days a plain formula gave the best single number, and nothing says that it does in another market or for another strategy. The bracket from the pessimistic and the uniform guess says how much is not known. Run all three.

| Prediction | Result |
|---|---|
| 1. Expecting, stay: within 0.010 | Wrong (-0.020 and -0.026) |
| 2. Expecting, leave: within 0.015 | Right in the eight stocks (-0.014), wrong over the 160 (-0.021) |
| 3. Closer than the calibrated guess | Right, but by very little |
| 4. Longest fifth: within 0.03 | Right, barely (-0.030 and -0.015) |
| 5. More than 5% still filled too early | Wrong for stay (4%), right for leave (10%) |
| After the design days: drawn is the best of the four | Right for both makers and both sets. Power3 was not among the four, and over the 160 it is better |
| Drawn, stay: between -0.010 and -0.020 | Right in the eight stocks, just outside over the 160 |
| Drawn, leave: within 0.012 | Right in the eight stocks, wrong over the 160 (-0.015) |
