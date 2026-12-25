# M8: Does the warning work at the front of the queue?

*itchbook design document, milestone 8, 24 December 2026. The question, the controls and the predictions below were written before the code, and committed with it before any market day was run. The code was then tried on two design days and run once on the other six. The results are in "Results". Everything here is exploratory, because all eight days have been used before.*

## Where M7 leaves off

M7 cancelled resting orders when the imbalance at the best prices turned against them. That avoided three quarters of the losing fills, and three quarters of the others. The signal said that a fill was coming and not whether it would be a bad one.

Every one of those orders joined at the back of its queue. An order at the back can fill only once nearly everything ahead of it has gone. By then its own queue is short, so imbalance has turned whether the fill is good or bad. If that is the reason, the result is about the back of the queue and not about the signal. An order at the front can fill while the queue behind it is still long, and there the signal has something left to say.

M8 tests that. The moments, the signal, the delay and the controls are M7's. Only the order's place changes.

## What is already known

- **The front is better.** Moallemi and Yuan (*A Model for Queue Position Valuation in a Limit Order Book*, 2016) model the value of a place in the queue. An order at the back fills only against large trades, which carry more information, so it does worse after a fill. They find that a place can be worth as much as the spread. Kwan and Philip (*Reinforcement learning in a dynamic limit order market*, 2025 working paper) also find that an order is worth more nearer the front.
- **The likely answer is visible in one table.** *The Market Maker's Dilemma* ([arXiv 2502.18625](https://arxiv.org/abs/2502.18625), Table 1) sorts real fills on Binance by place and by the two queues at the time of the fill. In the front tenth, a fill averages -0.06 basis points when the book favours the order and -0.54 when it does not. In the last quarter it is -0.78 and -0.76. The book separates fills at the front, and not at the back.
- **Cancelling depends on place too.** Dahlström, Hagströmer and Nordén ([2024](https://onlinelibrary.wiley.com/doi/10.1111/fire.12363)) find that real cancellations respond to the depth behind an order and not to the depth ahead of it.

**What they leave open.** That table compares different fills at different moments, and it is not a cancel rule: it has no delay and no control. A fill with the book against it also tends to come late in an order's life with its own queue short, so part of the difference may need no signal. I found no test of a cancel signal by place, with the moment held fixed. The search was short, and that is not proof that none exists.

*Read for this: the sections of The Market Maker's Dilemma used here. Dahlström and others, Moallemi and Yuan, and Kwan and Philip were read only as extracts.*

## The question

- **Q1, the known part.** At the same moment, in the same book, how much better is a place nearer the front, and where does the difference come from?
- **Q2, the new part.** Does cancelling on the signal avoid worse fills than simpler ways of cancelling, once the order is not at the back?

## The orders

At every decision time of M6 and M7 (every five seconds from 10:00:00 to before 15:55:00, both sides, twenty stocks) one order of 100 shares is placed at each of five places in the queue: at the **front**, behind **one quarter**, **one half** and **three quarters** of the displayed shares, and at the **back**. The queue is made of whole orders, so a place is the first gap between two real orders with at least that share of the queue ahead of it. In a short queue two places can be the same gap. The average share actually ahead is reported.

The five orders see the same book, so the signal turns at the same nanosecond for all of them. They differ in one thing only, which is how much has to leave before they trade. That makes every comparison between places a paired one.

**This is not a strategy.** Nobody can join at the front of an existing queue. The question is what a place is worth to somebody who already holds it, and what that person should do when the signal turns. How they got there is left out.

Nothing else changes: the order counts only if the spread was one tick and imbalance was on its side when it joined, it rests until five seconds after the decision, and the strict, checked and lock fill rules are M6's. An order at the front fills when the next trade reaches its price, for at most the size of that trade.

## What is measured

All of M7's numbers, for each place. m is the profit of a share in ticks: the mid one second after the fill, minus the fill price, in the order's favour, plus the rebate.

| Name | Definition | Question |
|---|---|---|
| **A** | mean m of the fills the signal avoids, minus the same for a rule that watches only the order's own queue, at equal shares avoided | Q2, primary, at the front |
| **S** | the same difference against a cancel at a shuffled age | Q2 |
| **H and F** | share of losing fills and of the others avoided | Q2 |
| **K** | mean m of the fills that are left, minus mean m of all fills | Q2 |
| **V** | profit per share posted: a share that does not fill counts as zero | Q1 |
| **D** | V at a place, minus V at the back | Q1 |
| **m of the avoided fills** | whether the holder of a place should cancel at all: only if this is below zero | Q2 |

**Primary: A at the front, with a delay of one millisecond, under the checked rules.** If it is below zero, the signal picks out worse fills than a short queue alone does. The size that matters is 0.10 ticks, as before.

**Where the value of a place comes from (Q1).** Whatever fills at the back also fills at the front, at the same time or earlier, and at the same price. So at any mark that does not depend on the time of the fill, those shares earn exactly the same at both places. The mark for this is five seconds after posting. The whole difference between two places is then the extra shares that only the nearer one fills:

```
D = (extra shares filled, per share posted) x (mean m of those extra shares)
```

If the front is better, its extra shares must be good ones. That is a direct look at the reason Moallemi and Yuan give: small trades reach only the front.

**Counting.** As in M7: at least 500 orders, 100 filled and 30 with avoided fills at one millisecond, for a stock to count at a place. A difference between two places uses only stocks that count at both. Stocks weigh equally, and a day is one observation.

## What I expect, written before any result

1. **m rises steadily toward the front**, by at least 0.20 ticks from back to front. This is known, so it is a check on the code more than a finding.
2. **The extra shares that only the front fills make money** at the mid, rebate included. The shares both places fill still lose.
3. **S at the front is below -0.10.** Binance points that way.
4. **A at the front is below zero, but smaller than 0.10.** A short queue already tells most of the story, as it did at the back.
5. **H is at least five points above F at the front.** At the back the two were equal.
6. **The fills left at the front make money at the mid but not after crossing the spread to leave.** Leaving costs about a tick and the removal fee.

I got the sign of S wrong in M7 and of D in M6. If 3 or 5 is wrong here, my explanation of M7 is wrong as well, and the write-up will say so.

## The design days

30 December 2019 and 30 January 2020, run on 24 December 2026 with commit `0a761cf`. The tables for the back of the queue were identical to M7's, and no order nearer the front ever filled later or less than one behind it. The output is in `m8/results/design.tsv`. At one millisecond, checked rules, first day / second day:

| | Front | Behind 1/4 | Behind 1/2 | Back |
|---|---|---|---|---|
| Share of the queue really ahead | 0 / 0 | 0.56 / 0.62 | 0.73 / 0.77 | 1 / 1 |
| mean m of all fills | -0.17 / -0.35 | -0.34 / -0.49 | -0.39 / -0.51 | -0.41 / -0.53 |
| **A**, against the own-queue rule | -0.010 / -0.004 | -0.004 / -0.001 | 0.006 / 0.002 | 0.004 / 0.003 |
| **S**, against the blind control | -0.014 / -0.002 | 0.009 / 0.013 | 0.021 / 0.017 | 0.021 / 0.017 |
| **H minus F**, points | 10.5 / 9.3 | 1.2 / 2.8 | -1.1 / 1.5 | -1.9 / 1.4 |
| **K**, fills left against all | 0.14 / 0.18 | 0.02 / 0.08 | 0.00 / 0.06 | -0.01 / 0.04 |
| Extra shares filled, per 100 posted | 2.9 / 2.6 | 0.8 / 0.7 | 0.4 / 0.4 | |
| mean m of the extra shares | 0.73 / 1.08 | 0.67 / 0.81 | 0.79 / 0.80 | |

**Queues are short lists.** "Behind one quarter" really means behind more than half, because the first order is often a large one. The places between front and back therefore say less than planned.

**Prediction 3 already looks wrong.** The signal does begin to separate at the front: H minus F is ten points instead of zero, and the fills that are left are better. But neither control is beaten by anything near 0.10. A rule that watches only its own queue separates just as well.

**One measure added.** A compares the fills that are avoided. When a rule avoids 70% of all fills, their average cannot be far from the average of everything, so A is small by construction. The fills that are *left* show a difference better. **B** is the mean m of the fills the signal leaves, minus the mean m of those the own-queue rule leaves, at equal shares avoided. It holds the same information as A (B = -A x a / (1 - a), with a the share avoided), and A stays primary. It was added after these two days and before the other six. No rule of the simulation was changed.

**For the six days I now expect:** at the front, A and S within 0.05 of zero, B within 0.10 of zero, H minus F between 5 and 15 points, and K between 0.05 and 0.25. The extra shares earn more than 0.30 ticks, and number fewer than 5 per 100 posted.

## Results

The six remaining days were run once on 24 December 2026, with the code of commit `5b53185`. On all eight days the back of the queue is identical to M7's tables. Intervals are 95% over the six days, at one millisecond, checked rules.

| | Front | Behind 1/4 | Behind 1/2 | Back |
|---|---|---|---|---|
| Share of the queue really ahead | 0 | 0.56 | 0.73 | 1 |
| mean m of all fills | -0.19 | -0.31 | -0.34 | -0.36 |
| **A**, against the own-queue rule | 0.001 [-0.006, 0.007] | 0.001 | 0.004 | 0.004 |
| **B**, the same for the fills left | 0.004 [-0.017, 0.026] | -0.002 | -0.008 | -0.008 |
| **S**, against the blind control | -0.015 [-0.027, -0.003] | 0.012 | 0.014 | 0.014 |
| **H minus F**, points | 8.8 [5.9, 11.8] | 0.9 | -0.2 | -0.8 |
| **K**, fills left against all | 0.13 [0.07, 0.18] | 0.02 | 0.00 | -0.01 |
| Extra shares filled, per 100 posted | 2.9 [2.3, 3.5] | 0.8 | 0.4 | |
| mean m of the extra shares | 0.89 [0.79, 1.00] | 0.82 | 0.87 | |

**At the front the warning starts to separate.** Cancelling when imbalance turns avoids 70% of losing fills there and 61% of the others. At the back it was 74% and 75%. The fills that are left improve by 0.13 ticks a share, against nothing at the back. So part of M7's result was about the place, as suspected.

**But the other side of the book adds nothing.** A rule that watches only its own queue, and avoids as many shares, leaves fills that are just as good. The difference is 0.004 ticks, with an interval far inside 0.10. Whatever the signal knows at the front, a shrinking queue already says. The interval around B also excludes any gain larger than about 0.03.

![Left: share of losing and other fills avoided, by place. Right: improvement in the fills that are left, for three ways of cancelling. Six days, exploratory.](docs/figures/m8_place.png)

**What the front is worth.** Over five seconds the front fills 2.9 more shares per 100 posted than the back, and those shares earn 0.89 ticks each at the mid, rebate included. The shares both places fill lose 0.36. That is the reason Moallemi and Yuan give, seen directly: the trades that reach only the front are the harmless ones.

**There are few of them.** In 100 shares posted at the front 27 fill, and 24 of those would have filled at the back as well. When the book favours an order, few trades arrive at its price within five seconds, and most of those that do take the whole level. A separate count of trades from the raw messages gives the same share of front fills, 3.6% for AT&T on 18 October 2019. So the front adds only 0.027 ticks per share posted over these five seconds. That is not the full value of a place, which also lies in what happens after them.

**Should the holder of the front cancel?** The fills the signal avoids there average -0.22 ticks, so cancelling helps. But so does cancelling on the own queue. The fills the signal leaves still lose 0.95 ticks after crossing the spread to leave.

**The predictions.**

| Prediction | Result |
|---|---|
| m rises toward the front, by at least 0.20 | The direction was right. The rise is 0.17 [0.15, 0.20], a little less. |
| The front's extra shares make money, the shared ones lose | Right: 0.89 and -0.36 |
| S at the front is below -0.10 | Wrong: -0.015 |
| A at the front is below zero, but smaller than 0.10 | The size was right. The sign was not shown. |
| H is at least five points above F at the front | Right on average. On one day the gap was 4.8 points. |
| The fills left at the front make money at the mid, but not after crossing | Wrong at the mid: -0.06 [-0.13, 0.00]. Right after crossing: -0.95. |
| After the design days: A and S within 0.05, B within 0.10, H minus F 5 to 15 points, K 0.05 to 0.25, extra shares above 0.30 ticks and fewer than 5 per 100 | All right on average |

**The gap at the front is not a sign of knowledge.** *Added on 25 December 2026.* H minus F at the front is also above zero in made-up markets in which every order, trade and withdrawal is drawn without a look at what comes next, on every one of 80 days (`m11/results/random_markets.tsv`). A fill that comes after the queue has thinned is more often a losing one, whoever trades. So the gap describes how queues empty. The comparison with the own-queue rule, A, is the number that says something about the signal.

**What this means for M7.** M7 offered one reason why the warning failed: an order at the back fills only after its queue has gone. M8 supports half of it. Place decides whether *any* warning can separate good fills from bad ones. It does not rescue imbalance, because the order's own queue carries the same warning.

## Which data

The eight old days. The code is tried on 30 December 2019 and 30 January 2020, then committed and run once on the other six, which give the main numbers. M6's five test days are not touched. The ridge forecast is left out: M7 already reported it, and it is not needed for this question.

## How the code is checked

- **Back of the queue.** The recorder is written new, with its own order book. At the back it must return M7's two tables exactly, byte for byte, on synthetic days and on every market day.
- **Other places.** A slow Python version keeps every queue as a plain list of orders with the simulated one standing in it, and must agree on every fill.
- **Order between places.** An order nearer the front must never fill later, or less, than one behind it. This is checked for every order on every day.
- **Analysis.** M7's tested functions are reused unchanged for each place. The split in Q1 is new, and is checked against a plain version and against its own sum.
- **Planted bugs.** 38 deliberate errors in the new code. The tests catch all of them. Two were missed at first, because the synthetic days never have a trade below a price where real orders still stand, or a locking order that is replaced at its own price. A ten-second day made by hand now has both.

All of it lives in `m8/` with its own build file, and M7's code is unchanged.

## Limits

- **Holding a place is not free.** Whoever is at the front waited for it, through moments this study does not see.
- **The order is not in the real queue.** At the front it would take shares that real orders took, and somebody might have reacted. 100 shares is small, but the front is where it matters most.
- **One venue, no reposting, a fixed delay**, all as in M7.
