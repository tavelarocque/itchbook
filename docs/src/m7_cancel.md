# M7: How much warning does a resting order get?

_itchbook design document, milestone 7, second version, 24 December 2026. The code was built and tested on synthetic days, then tried on two design days, then run once on the other six. The question, the cancel rule, the controls and the predictions below were fixed before any market day was run. The results are in "Results", and all of them are exploratory. The section "What the review changed" lists the differences from the first version._

## Where M6 leaves off

M6's orders wait five seconds whatever happens. In its pilot, on days earlier studies had used, the average filled order lost about one tick of mid move, and the forecast could not tell good fills from bad ones. The obvious reply is that no market maker behaves like that. A real one watches the book and pulls the order when things turn. M7 tests that reply.

## What is already known

I had planned to ask whether cancelling on a signal reduces bad fills. That question is taken.

- *The Market Maker's Dilemma* ([arXiv 2502.18625](https://arxiv.org/abs/2502.18625)) evaluates, on orders from a live Binance experiment, a rule that cancels when book imbalance turns against the order. The total loss shrinks slightly. The average loss per kept trade does not: it is -0.47 basis points without cancelling and -0.49 with it, a gap too small to read much into. The authors explain that cancelling catches the cases where imbalance shifts slowly and misses the sudden ones caused by large orders. They set latency aside.
- *Adverse Selection and Fill Timing in Limit Orders* ([arXiv 2612.12087](https://arxiv.org/abs/2612.12087), December 2026) uses NASDAQ order data on twelve stocks, cancels when a neural network predicts a bad fill, and adds delay. Its best model lowers the cost of bad fills by 0.21 basis points on average, against a baseline that never cancels.
- Lehalle and Mounjid ([arXiv 1610.00261](https://arxiv.org/abs/1610.00261)) solve for the best time to cancel in a model, and show delay eating the gain.
- Dahlström, Hagströmer and Nordén ([2024](https://onlinelibrary.wiley.com/doi/10.1111/fire.12363)) study real cancellations order by order, and find that depth at the best prices and queue position influence them.
- Two public C++ projects on the same feed test related strategies. [itch-lob](https://github.com/lozlrc/itch-lob) reports that a 20 microsecond delay adds fills, and that the added ones are bad. [tickforge](https://github.com/ishaanseth/tickforge) cancels on imbalance at two latencies, against a maker that keeps every order.

**What they leave open.** None of the sources found compares the signal with cancels that ignore it. That matters because the average fill loses money, so any rule that trades less loses less, including a random one. And none measures the warning itself: how long before the fill did the public book turn against the order? That is a property of the market and not of a model.

**How these were read.** The first three papers were read as long extracts covering the cancel rule, the delay and the results. Dahlström and others was read as an abstract. The code of both projects was read by a separate reviewer and its main claims checked by a second. Two searches, made independently, found no closer work. That is not proof that none exists.

## The questions

- **Q1, selection.** Do cancels made on the signal avoid worse fills than two simpler ways of cancelling?
- **Q2, warning.** How long before a losing fill does the signal turn, and what share of losing fills can still be avoided after a delay of L?
- **Q3, real traders.** When the signal turns, how quickly are real orders at that price withdrawn, compared with calm moments?

Q3 needs order-level data, and it keeps the study honest. If real owners react within 50 microseconds, then a gain that needs 10 microseconds describes a race and not an opportunity.

## The orders and the signal

The orders are M6's: both sides, 100 shares, at the best price, every five seconds, on the same twenty stocks. They join after one millisecond and rest for up to five seconds. As in M6, only decisions with a one-tick spread count. The checked fill rule is primary, and every verdict must also hold under the lock rule.

The signal is queue imbalance at the best prices, seen from the order's side:

```
I = (shares on our side - shares on the other side) / (sum of the two)
```

If I is positive, our queue is longer and the price is more likely to move our way. It is read at the end of every nanosecond in which the book changed. It is never read between two messages with the same time, because one large order can send several, and nobody can react in the middle of it. M5's ridge forecast is sampled every 250 milliseconds, which is too coarse to study microseconds. It is reported as a second, slower signal.

**Which orders count.** Only those with I above zero when they join. An order that starts with the signal against it should not have been posted, and cancelling it at once would be a posting rule in disguise.

**When to cancel.** The first time I falls below zero, as in *The Market Maker's Dilemma*. I am therefore not choosing the threshold by looking at my own results. The thresholds -0.25, -0.50 and -0.75 are reported beside it, whatever they show. The signal is followed for the full five seconds even if the order is filled earlier, because the public book does not know about our order.

**If our price stops being the best.** If a better price appears on our side, the order is behind the market, and I is frozen until that price goes. If our level is empty and no better price stands there, I is -1.

**The delay.** The cancel takes effect L after the signal turned, and a fill at or before that moment stands. L is 0, 10 microseconds, 100 microseconds, 1, 10 or 100 milliseconds. Zero is not achievable and is there as a ceiling. One millisecond is primary, to match M6's delay for posting.

## The two controls

**Blind.** The moment the signal turns can be worked out for every order, filled or not. So the ages at which it turned can be shuffled among orders: this order's signal turned after 0.8 seconds, that one's after 3.1, another's never did. After the shuffle every order has a cancel time drawn from the same ages, and nobody looked at the book to choose it. The shuffle only exchanges ages between orders that began alike: same stock, side and half hour, same third by imbalance and same half by queue length when they joined. The average over all shuffles can be worked out exactly, so no random numbers are needed.

**Own queue.** Beating the blind control is not enough. A thinning queue on our side causes three things at once: our order fills, the price then moves against us, and I falls. In a simulated market with no informed traders at all, the signal still beats a blind control. So the second control watches only our own queue. It cancels when the shares at our price fall below some fraction of what was there when we joined, and it ignores the other side of the book completely. Its fraction is set so that it avoids exactly as many shares as the signal does.

Beating blind says the signal carries information about bad fills. Beating the own-queue rule says that looking at both sides of the book adds something. That is the interesting result, and it may well fail.

## What is measured

A fill is *avoided* if it came after the cancel took effect. Let m be the profit per share: the mid one second after the fill, minus the fill price, in the order's favour, plus the rebate. A *losing* fill is one where the mid ends on the wrong side of the fill price.

| Name | Definition | Question |
|---|---|---|
| **A** | mean m of the fills the signal avoids, minus the same for the own-queue rule, at equal shares avoided | Q1, primary |
| **S** | the same difference against the blind control | Q1 |
| **K** | mean m of the fills that are left, minus mean m of all fills | what it is worth |
| **H(L)** | share of losing fills avoided at delay L | Q2 |
| **F(L)** | share of all other fills avoided at delay L | Q2 |

If the signal has skill, A and S are negative: what it avoids is worse. K is what a market maker would care about: are the fills I keep any better? H and F should be read together. A rule that avoids 70% of losing fills and 70% of the others is only a rule that trades less. A losing fill that came without warning counts as not avoided, so H also gives the full distribution of warning times.

**The mark.** One second after the fill is primary. In M6's pilot the average move was -0.94 ticks a tenth of a second after the fill, -0.95 after one second and -0.96 after five, so the choice hardly moves the average, and a shorter wait adds less noise. Five seconds after the fill, and M6's own mark of five seconds after posting, are reported beside it.

**Slow or sudden.** Each losing fill is also described without the signal. How long before the fill had our level been below half of the shares it held when we joined? If a second, the queue drained. If no time at all, one large order took it. This measures the split that *The Market Maker's Dilemma* describes in words.

**Q3.** At each turn of the signal, the real orders then at our price are followed for up to 100 milliseconds. Some are withdrawn by their owners, some trade, and the rest stay. All three are reported, because an order that trades can no longer be withdrawn. The comparison is with calm moments in the life of similar orders, when the signal had not turned, matched on the age of our order. The turns are also split by their cause: a trade at our price, a withdrawal there, or a change elsewhere. Withdrawals come in bursts, so a turn that was itself caused by a withdrawal says less about reaction.

**Averages.** Within a stock and day, then across stocks with equal weight, and each day is one observation. A stock counts on a day if it has at least 500 orders, 100 filled ones and 30 whose fills the signal avoids at one millisecond. That set is then used for every delay. A at one millisecond is the primary number, with 0.10 ticks as the size that matters. All eight daily values are shown.

## What I expect, written before any result

These predictions were fixed on 24 December 2026, before the code met a market day.

- **S is below zero.** Part of this is automatic, so it is a check more than a finding.
- **A is below zero but smaller than 0.10.** The other side of the book should add something, and not much.
- **Most losing fills have a millisecond of warning,** because five seconds is a long time to rest and imbalance is a sensitive signal. But F will be high as well.
- **The fills that are left still lose money** once the exit crosses the spread. Cancelling reduces the damage and does not make a strategy.

M6's lesson applies here: I got the sign of D wrong. If one of these is wrong, that is the interesting part.

## The design days

30 December 2019 and 30 January 2020 were run on 24 December 2026, with the code of commit `da66c1e`. The recorder returned all 340,800 of M6's orders with every fill unchanged. The plain version of the analysis agreed on two stocks for each day. The output is in `m7/results/design_imbalance.tsv` and `design_ridge.tsv`. Two days cannot support an interval worth quoting, so only the two values are given.

| At one millisecond, checked rules | 30 Dec 2019 | 30 Jan 2020 |
|---|---|---|
| A, against the own-queue rule | 0.004 | 0.003 |
| S, against the blind control | 0.021 | 0.017 |
| H, losing fills avoided | 75.8% | 78.6% |
| F, other fills avoided | 77.7% | 77.2% |
| K, fills left against all fills | -0.013 | 0.040 |

My first prediction already looks wrong. S is not below zero. The signal turns before most losing fills, and before the other fills just as often. It says that a fill is coming and not whether the fill is bad.

Real orders do react. Within 100 microseconds of a turn, 5% of the real orders at that price are withdrawn, and within a millisecond 11%. In calm moments the same shares are 0.003% and 0.04%.

**No rule, threshold or line of code was changed after seeing this.** The six remaining days are run with the code as committed. For them I now expect A and S between -0.05 and 0.05, and H within five points of F.

## Results

The six remaining days were run once on 24 December 2026, with the code unchanged since commit `da66c1e`. All 1,363,200 orders of the eight days carry the same fills as in M6. Between 15 and 17 stocks a day meet the counts. Intervals are 95% over the six days.

| At one millisecond, checked rules | Six days | All eight days |
|---|---|---|
| **A**, against the own-queue rule | 0.004 [-0.003, 0.012] | 0.004 [-0.001, 0.009] |
| **S**, against the blind control | 0.014 [0.004, 0.025] | 0.016 [0.008, 0.023] |
| **H**, losing fills avoided | 73.8% [66.7, 80.8] | 74.6% [69.7, 79.6] |
| **F**, other fills avoided | 74.6% [68.5, 80.7] | 75.3% [71.0, 79.6] |
| **K**, fills left against all fills | -0.010 [-0.057, 0.037] | -0.004 [-0.039, 0.031] |

**The signal warns, and the warning does not help to choose.** Cancelling when imbalance turns avoids three quarters of losing fills, and three quarters of the others. The fills it avoids are no worse than those avoided blind, and no worse than those a rule watching only its own queue avoids. The fills that are left are no better than before. Both differences lie far inside the 0.10 ticks set as the size that matters. The rule loses less in total only because it trades less.

![Share of fills avoided at each delay, for losing fills and for all others. Six days, exploratory.](docs/figures/m7_warning.png)

**Speed does not change that.** From no delay to 100 milliseconds, the share of losing fills avoided falls from 87% to 62%. The share of the others falls from 88% to 61%. A faster cancel avoids more of both.

**It is not the threshold, the mark or the fill rule.** At -0.25, -0.50 and -0.75, A is between -0.001 and 0.009. With marks five seconds after the fill and five seconds after posting it is -0.001 and 0.003. Under the lock rule it is 0.006. The ridge forecast, on the four days it was not trained on, gives A = -0.024 [-0.072, 0.023] and S = -0.003 [-0.035, 0.028].

**Slow or sudden.** For 36% of losing fills, one burst of trades took the level from at least half its starting size to our order within one nanosecond of exchange time. For 43% the level had been thin for more than a millisecond, and for 30% for more than 100 milliseconds. So the sudden cases of *The Market Maker's Dilemma* are about a third.

**Real orders react fast.** After a turn, 0.5% of the real orders at that price are withdrawn within 10 microseconds, 5% within 100 microseconds, 10% within a millisecond and 18% within 100 milliseconds. At calm moments it is 0.003% within 100 microseconds and 0.03% within a millisecond. Turns caused by something other than our own level give nearly the same numbers, so this is not only one withdrawal setting off another. It still doesn't prove that they react to imbalance: a price move elsewhere could cause both.

**A likely reason, not tested.** Our orders join at the back. An order at the back can only fill once nearly everything ahead of it has gone, and by then imbalance has turned whether the fill is good or bad. Orders further forward may be different.

**The predictions.**

| Prediction | Result |
|---|---|
| S is below zero | Wrong. It is slightly above. |
| A is below zero but smaller than 0.10 | The size was right. The sign was not shown. |
| Most losing fills have a millisecond of warning, and F is high as well | Right |
| The fills that are left still lose money after crossing to exit | Right: -1.27 ticks a share, against -1.26 without cancelling |
| After the design days: A and S within 0.05 of zero, H within five points of F | Right on average. On one day the gap between H and F was 5.0 points. |

The review expected S to be negative even without information, because a thinning queue causes both the fill and the price move. That happened in simulated markets and did not happen here.

## Which data, and how much it can prove

M7 uses the eight old days. Every one has been used before, so **M7 is exploratory and will say so everywhere.** The rules are tried on 30 December 2019 and 30 January 2020, committed, and then run once on the other six. M6's five test days are not touched. Confirming M7 would need new days, and that is a separate decision for later.

## What the review changed

The first version was reviewed before any data was run. A second author, given only the written rules, rebuilt the recorder and the first version of the analysis. Three of the four output files were identical to the last byte. The fourth differed in two orders out of 232, where one sentence of the rules was loose. A hostile review of the design then led to these changes:

- **The own-queue control is new, and its result A is now primary.** The first version had only the blind control, which the signal would beat even in a market without information.
- **The mark moved** from five seconds after posting to one second after the fill. Under the old mark, an early fill was scored over almost five seconds and a late one over almost none.
- **The blind control now matches how orders began.** Orders with short queues both fill sooner and turn sooner.
- **K replaces a measure called G,** which was easy to misread as the total gain over the blind control.
- **Q3 has a new baseline.** The first version compared turns with the moment an order joins, when many real orders are new and unusually likely to be withdrawn.

The reviewer called the first objection fatal and the result guaranteed. That was too strong. In five simulated markets without information the effect ran from 0.006 to 0.147 ticks, so its size is not automatic. The added control is right either way.

## How the code is checked

- **Fills.** The recorder is a second implementation of M6's fill rules and shares no code with it. On synthetic days every fill of every order is the same. On every market day it must return M6's orders unchanged before anything else is looked at.
- **Signals.** A slow Python version stores the whole book after every nanosecond and looks each order up in that history. It agrees on every turn, queue fraction, later quote and count of real orders.
- **Analysis.** A plain version, one order at a time, agrees on 156 numbers to nine decimals. Synthetic days with a planted answer return it. On a day where the signal only repeats our own queue, S is clearly negative and A is zero, which is what A is for.
- **Planted bugs.** 68 deliberate errors, among them a cancel that acts before its trigger. The tests catch all of them. One was missed at first, because the synthetic days had too few messages sharing a nanosecond. A day full of ties was added.

All of it lives in `m7/` with its own build file. M6's run refuses to start if `include/`, `src/` or the main build file differ from the frozen version, so M7 leaves them alone.

## Limits

- **Cancels can lose the race.** The feed doesn't show cancel requests that arrived too late. A study with exchange message data from London found that the aggressive order won about 90% of such races (Aquilina, Budish and O'Neill, [2020 draft](https://benny.aeaweb.org/conference/2021/preliminary/paper/Tt353Bff)). A fixed delay L is a simplification, and it probably flatters the cancel.
- **One venue.** A real market maker also watches other exchanges and futures. H is what this signal on this feed can do, and not the most any signal could do.
- **Nobody reacts to our order,** as in M6.
- **No reposting.** After a cancel the order stays out until the next decision. A real market maker would post again.
