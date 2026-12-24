# M6: Do the forecasts survive being filled?

_itchbook design document, milestone 6. 23 December 2026. The plan was frozen that day and, in its final form, on 24 December at the tag `m6-prereg-freeze-v3`. It has not yet been submitted for registration. Two earlier tags were never submitted: `m6-prereg-freeze-v1` lacked the day check described in section 11, and `m6-prereg-freeze-v2` had a later run date and did not disclose that a paper read for this study covers the three December test days. The simulator was built and checked on 23 December, on days already used by earlier studies. The second question was rewritten later that day, after a test on real orders (section 4) showed that the fill rule matters far more than the queue model. The analysis code was then written and committed, and the pilot on the eight old days was run after that. Its results are in section 11. The closest papers were then read, and Q2 was put more plainly. The five clean days have not been downloaded. The registration text is `docs/src/m6_registration.md`, and section 13 lists what has been decided._

## 1. The question

M5 ended on a negative result. No model had a profitable trade once it paid the spread and the fee. It also named the obvious reply: post limit orders, and earn the spread instead of paying it. M6 tests that reply.

The arithmetic shows why the question is a close one. Take a stock with a one-tick spread, where a tick is one cent, and measure everything in ticks from the mid. Let y be the move of the mid in our favour from the decision to the exit. A taker who enters and exits by crossing pays one tick of spread and 0.6 ticks of fees, so y must exceed 1.6. Now enter with a limit order at the touch instead. The fill comes half a tick better than the mid and earns a rebate, 0.13 ticks at the lowest current tier for a NASDAQ-listed stock. The exit still crosses, costing half a tick and a 0.30 tick fee:

    net = y + 0.50 + 0.13 - 0.50 - 0.30 = y - 0.17

The hurdle falls from 1.6 ticks to about 0.17. M5's forecasts have edges of that size. If the edge carried over unchanged, passive entry would sit near break-even.

It will not carry over unchanged. M5 measured its edge over every decision, and a limit order earns only when it is filled. A buy order at the bid is filled when someone sells into it, which happens more often when the price is about to fall. So the filled orders are not a random sample of the decisions. They lean towards the ones where the forecast was wrong. This is adverse selection, and it is the whole problem.

"Does it make money" is therefore the wrong primary question. It bundles a stable quantity, how filling selects against a forecast, with unstable ones: the fee tier, the exit rule, and whether a model trained in 2019 still works. M6 asks two narrower questions that the data can address, and reports profit as a secondary result.

- **Q1, survival.** Among orders that are filled, how much better do orders on the forecast's side do than orders posted with no forecast?
- **Q2, the fill rule.** A backtest has to decide when an order that never existed would have traded. How much does the answer depend on that choice? The main comparison is between a rule that counts only fills proved by a later trade and a rule checked against what happened to real orders. Two other rules from published work are reported beside it.

Q2 was first about the queue: how much an L2 queue model distorts the result. The first fill counts all but answered that. At this horizon the L2 model invents only 2 to 3% of its fills, while 27 to 40% of the fills made with the true queue depend on the choice of fill rule. The L2 comparison is kept as a secondary check.

### A correction to how M5's edge should be read

M5's headline edge, 0.11 to 0.43 ticks per trade, pools all twenty stocks. As first published, it was compared with the cost of a one-tick stock. Those are different populations, and M5's walkthrough was corrected on 23 December 2026. Recomputing from M5's saved predictions on the same two test days gives the split below.

| Edge before costs, ticks | Pooled (as published) | Decisions with a one-tick spread | Wider spreads |
|---|---|---|---|
| Ridge, 1 s / 5 s / 30 s | 0.139 / 0.248 / 0.230 | 0.084 / 0.137 / 0.158 | 0.217 / 0.403 / 0.329 |
| DeepLOB, 1 s / 5 s / 30 s | 0.111 / 0.212 / 0.425 | 0.087 / 0.144 / 0.188 | 0.144 / 0.306 / 0.751 |
| Deep model on OFI, 1 s / 5 s / 30 s | 0.142 / 0.329 / 0.392 | 0.065 / 0.118 / 0.200 | 0.249 / 0.622 / 0.657 |

58% of decisions had a one-tick spread. The pooled figure is pulled up by expensive stocks whose spread is many ticks wide: ridge at five seconds earns 1.91 ticks on AMZN and 0.05 to 0.23 on most of the others. M5's verdict stands, and is in fact stronger, because the edge where the cost is 1.6 ticks is only 0.07 to 0.20. For M6 it matters more, because 0.137 ticks is already below the 0.17 hurdle before any adverse selection.

## 2. What is already known, and what is not

The basic effect is established, so M6 must not present it as a discovery.

- **Fills are adversely selected.** DeLise, *The Negative Drift of a Limit Order Fill* ([arXiv 2407.16527](https://arxiv.org/abs/2407.16527)), models and measures it. *The Market Maker's Dilemma* ([arXiv 2502.18625](https://arxiv.org/abs/2502.18625)) placed real orders on Binance's Bitcoin perpetual and found that likelier fills have worse returns, that fills at the back of the queue are generally worse than fills at the front, and that quoting with no signal lost money.
- **Queue position has a price.** Moallemi and Yuan, [*A Model for Queue Position Valuation*](https://drupalgsb-test.paas.cc.columbia.edu/sites/default/files-efs/pubfiles/25461/queue-value-2016.pdf), find that a good position can be worth about as much as the spread, partly because adverse selection grows with queue position.
- **Signals can help placement.** Lehalle and Mounjid ([arXiv 1610.00261](https://arxiv.org/abs/1610.00261)) use book imbalance to control a limit order, and show that latency erodes the gain.
- **Hypothetical orders in an L3 replay are not new.** *Model-Free Passive Execution via Order-Level Shadowing* ([arXiv 2609.18019](https://arxiv.org/abs/2609.18019)) does this on E-mini S&P futures.
- **L2 queue error is not new either.** Besides M4, *Online Queue-Position Estimation from Level-2 Order Books Using Level-3 Supervision* ([arXiv 2612.36065](https://arxiv.org/abs/2612.36065), December 2026) measures it on 71 US stocks. It reports position error, not simulated fills or profit, and calls economic evaluation future work.
- **The closest work to Q1.** *The Market Maker's Dilemma* also tried posting on the side its imbalance signal favoured. Counting the maker rebate, that lost slightly more per trade than quoting both sides with no signal (-0.47 against -0.43 basis points). The authors give the reason: such orders nearly always miss the favourable moves, and fill mostly when the signal is wrong. That is the effect Q1 measures. M6 adds other markets, a true queue and a plan fixed in advance, and not the idea.
- **The closest work to Q2.** *When to Make, Take, or Wait* ([arXiv 2612.21155](https://arxiv.org/abs/2612.21155), December 2026) proposes the same comparison for Treasury futures: hold the policy fixed and vary the replay's fill assumptions, from trade-through to a queue replay. It is a design. Its only results come from a simulation, and it says that historical profitability remains unmeasured. DeLise compares three simple fill rules with a commercial simulator on one day, and finds that the rules which ignore adverse price moves earn far more than the simulator does. *Market Simulation under Adverse Selection* ([arXiv 2409.12721](https://arxiv.org/abs/2409.12721), 2024) makes a similar point on four CME futures. Neither checks a rule against real orders in the data. So the question in Q2 is not new. The check on real orders, and the size of the effect with a true queue, may be.
- **Earlier work on real orders.** Treating execution and cancellation as competing outcomes for real orders, as section 4 does, is established: see Chakrabarty and others, *A Competing Risk Analysis of Executions and Cancellations in a Limit Order Market* ([2006](https://doi.org/10.2139/ssrn.934785)).
- **The closest work on L2 error.** *Same Book, Different Fills* ([arXiv 2609.13597](https://arxiv.org/abs/2609.13597), September 2026) shows, on two Tokyo stocks, that changing only the assumed source of cancellations moves execution cost by 0.4 to 1.0 basis points. It had no order-level data, so it compares assumptions with each other and not with the truth.

### Which fill rules people use

Before registering Q2 I checked whether anyone uses a rule that counts only proved fills. If nobody did, D would compare a sensible rule with one that no one would choose. The rules differ a great deal from one another.

| Rule | Found in | Nearest rule here |
|---|---|---|
| A later trade must reach an order behind V | kaspar-hft, the simulator behind [arXiv 2609.18019](https://arxiv.org/abs/2609.18019) | **strict** (rule 1 of its two) |
| The best ask comes down to V's price, a trade prints beyond it, or V is first and a trade prints at it | hftbacktest, [documentation](https://hftbacktest.readthedocs.io/en/latest/order_fill.html) | **lock**, without its queue condition |
| The queue ahead reaches zero | *Adverse Selection and Fill Timing in Limit Orders* ([arXiv 2612.12087](https://arxiv.org/abs/2612.12087), December 2026), on twelve NASDAQ stocks | **front**, below |
| Every adverse price move fills the order, and other fills arrive at a fixed rate | DeLise | none, it has no queue |

So proof-only fills are a real choice and not a straw man, though I found one simulator that uses them and cannot say how common they are. The opposite choice is also in print. Section 4 says that reaching the front of the queue is not a fill, and the third row counts it as one. M6 therefore reports that rule too, as **front**: an order counts as filled in full if nothing is ahead of it when its five seconds end. None of these sources reports a test of its rule on real orders in the feed. DeLise says that many simulated fills were compared with live ones and that prices were close, without giving figures.

### How the sources were read

2409.12721 was read in full. For 2502.18625, 2407.16527, 2612.12087 and 2609.18019 the methods, the fill rules and the main results were read, and appendices or later discussion were skimmed. For 2612.21155 and 2609.13597 the main pages were read as extracts. The others were read through abstracts and summaries. The searches covered arXiv, alphaXiv, OpenAlex and the web on 23 December 2026. They found no paper that tests a simulator's fill rule on real orders left alone at the best price. That is not proof that none exists.

What remains open, as far as these searches found: whether a forecast's edge survives being filled on NASDAQ stocks with the true queue, and how much the fill rule is worth once it is checked against real orders.

The Binance result matters for expectations. If it carries over, V would be near zero or negative.

## 3. Definitions and the primary metrics

**Decision points.** Every 5 seconds from 10:00:00 to 15:55:00, for each symbol, when the symbol is trading and both sides of the book are present. The first half hour is excluded because it is used to set a scale (section 6).

**Orders.** At each decision, simulate a buy at the best bid and a sell at the best ask, 100 shares each, whatever the forecast says. Each order rests until it is filled or until the exit time, with no repricing. The two orders are simulated independently of each other.

Simulating both sides at every decision is the main structural choice. A strategy then becomes a choice of which simulated orders to count. "No signal" counts both. "Ridge" counts the side the forecast points to. All strategies are compared on the same decisions, the simulator never sees a forecast, and it runs only once per day of data.

**The payoff.** For a filled order, let y be the mid at the decision time plus h, minus the mid at the decision, signed so that positive is good for the order, in ticks. Let s be the spread at the decision and r the rebate. Marked at the mid, the profit per share is

    m = s/2 + y + r

because the fill price is exactly half a spread better than the decision mid. The same y is M5's frictionless edge, so the two milestones are directly comparable. An unfilled order earns zero.

**Horizon.** h = 5 seconds is primary. At 1 second few orders can be filled. At 30 seconds M5 found direction close to a coin flip. The other two horizons are reported as secondary.

**Which decisions count.** The stock is trading with a valid quote both at the decision and five seconds later, and the forecast exists and is not exactly zero. A decision that fails this is dropped for every strategy, so all of them are compared on the same decisions. An order rejected on arrival counts as posted and unfilled.

**Averaging.** Average over filled shares within a symbol and day, then give each symbol equal weight, then treat each day as one observation. A symbol counts on a day only if it has at least 500 eligible decisions and at least 100 filled orders in every arm being compared. The primary population is decisions with a spread of exactly one tick. Wider spreads are a separate, secondary table, so AMZN cannot drive the result again.

### Primary metric 1: survival, V

    V = mean y over filled orders on ridge's side  -  mean y over all filled orders

Before conditioning on fills, the second term is zero by construction, because each decision's buy and sell cancel. V is therefore what is left of the forecast's edge after filling. It is compared with the unconditional edge, but as a difference and not a ratio, because a ratio with a small denominator is unstable.

### Primary metric 2: what the fill rule is worth, D

    D = mean m over fills under the strict rules  -  mean m over fills under the checked rules

Both rule sets are defined in section 4. Strict counts a fill only when a later trade proves it. Checked adds the case where a trade empties V's price level, which real orders show is a fill about 98% of the time. D is computed on the no-signal orders, so it does not depend on any forecast being good. It is the error, in ticks per filled share, of a backtest that accepts only visible proof.

*Written before the pilot, and wrong about the sign (section 11):* I expect D to be positive. The fills that strict leaves out happen at the moment the level breaks, when the price is moving against the order, so leaving them out flatters the strategy. The sign is close to a foregone conclusion and the size is not. On the eight old days strict misses 19 to 28% of the checked fills, so D reaches 0.10 ticks only if the missed fills are 0.35 to 0.53 ticks worse than the ones it keeps.

### Secondary metrics

- **Net ticks per filled share and per posted order**, exiting by crossing the spread at h and paying the taker fee. This is the answer to "does it make money".
- **Fill rate** under each rule set.
- **The L2 error:** mean m under the uniform L2 model's fills minus mean m under L3 fills, both under the lock rules. This was the original D. It is expected to be small.
- **The disputed fills:** the same difference between the lock rules and the checked rules. Section 4 could not settle which is right there.
- **The front error:** mean m when reaching the front counts as a fill, minus mean m under the checked rules. With D it shows the range covered by rules in use.
- **Two predictions** (section 13): the fill gap, which is the fill rate on ridge's side minus the rate on the other side, and the proof gap, which is mean y over sweeps that the strict rules also fill minus mean y over sweeps they do not.
- **Missed moves:** mean y over unfilled orders (section 5).

## 4. The fill model

The simulated order is called V below. The rules describe a buy at price p. A sell is the mirror image.

**Joining the queue.** The decision uses the book at time t. The order reaches the book at t + L, with L = 1 millisecond in the primary run, and 0, 10 and 100 milliseconds as sensitivity runs. It joins behind every displayed share at p at that moment. If the ask has fallen to p or below by then, the order is rejected as if it were post-only, and counted.

**Moving up.** This is what L3 data buys us. Each real order carries its arrival number, so every order at p is known to be ahead of V or behind it.

- An execution, cancel or delete of an order **ahead** reduces the shares ahead by exactly its size.
- The same event **behind** V changes nothing.
- A replace removes the old order from where it stood. The new one joins the back, even at the same price.

No assumption about where cancels come from is needed. That assumption is the entire content of an L2 model.

**Being filled.** Reaching the front is not a fill. V is filled only on evidence that a seller reached it.

1. **An order behind V is executed** (message E) while nothing is ahead of V. NASDAQ ranks equally priced displayed orders by time (Rule 4757, [rule text](https://www.sec.gov/file/exhibit-5-4779)), so that seller would have met V first.
2. **A trade prints below p**, displayed or hidden, while nothing is ahead of V. Better prices execute first, so V had priority.
3. **A trade empties the level** while V rests there (*sweep*). V was next in line, and the trade had just consumed everything before it. The rest of V is filled. The level has to be empty. If orders behind V are left standing, the trade stopped before them, so it is taken not to have had more to give, and V is not filled.
4. **A sell order is added at p or below** while nothing is ahead of V (*lock*). With V displayed at p, that order would normally have traded against it.

Rules 1 and 2 are proved by the feed. Rules 3 and 4 are inferences, and the next part tests them on real orders. The rule sets are:

| Rule set | Rules | Role |
|---|---|---|
| Strict | 1, 2 | the "visible proof only" arm of D |
| **Checked** | 1, 2, 3 | **primary**, decided on 23 December 2026 |
| Lock | 1, 2, 4 | sensitivity; the primary rules of the first draft |
| Wide | 1, 2, 4, and hidden trades at p | sensitivity |

The filled quantity is the smaller of V's remaining shares and the size of the triggering event. Partial fills accumulate.

**The judgement calls.** Each one has a sensitivity run.

*The lock rule is not certain.* ITCH does not reveal the order type (NASDAQ's [ITCH FAQ](https://m.nasdaqtrader.com/Content/TechnicalSupport/FAQs/ITCH_FAQ.pdf) says so). A post-only sell would have been repriced instead of trading with V. There is a deeper problem too. Many sells arrive at p *because* the bid at p has just vanished. If V had still been there, the bid would not have vanished, and those sells might never have come.

*Hidden executions at exactly p.* The feed reports every hidden trade with side B, so the resting side is unknown. Displayed orders have priority over hidden ones at the same price, so such a trade might have filled V. Every other rule set ignores it. The **wide** set counts it as a fill when nothing is ahead of V.

*Executions out of order.* M2 found 0.13% of plain executions across the whole market hitting an order that was not first in its queue. A separate project of mine measured 0.98% on twenty symbols on 30 December 2019, and the gap between the two figures is unexplained. If an order behind V executes while shares are still ahead, V is not filled and the event is counted. Messages of type C mostly do not follow queue order, so they reduce the shares ahead when they hit an order ahead, but never fill V. To the L2 arm a C message is size leaving the level without a print there, so it is handled as a cancellation.

**The L2 arm.** The same V, at the same time, with the same starting queue. The shares ahead are now updated by `after_cancel` from `queue/models.hpp`, using only level sizes and trade prints. Rule 1 becomes "a print is larger than the estimated shares ahead". Rules 2 and 4 are given to the L2 arm too, since an L2 observer can see them. This arm is compared under the lock rules, for which it was built and tested. This makes the comparison fair: the arms differ only in how the queue ahead is known.

### Checking the rules on real orders

The question behind rules 3 and 4 is what happens to a small order that is the last one left at the best price. Real orders end up in that place many thousands of times a day, and the feed says what became of each one. So the rules can be tested without assuming anything about sellers.

**Two kinds of episode.** A *real* episode starts when an order leaves the best bid and exactly one order remains there. That order is followed until it is executed, withdrawn by its owner, joined by another bid at p, or passed by a better bid, for at most five seconds. A *ghost* episode starts when an order leaves the best bid and none remains. An imaginary order is left there and judged by the simulator's lock and trade-through rules. The two situations are the same, one step apart, so if the rule is right, ghosts should be filled about as often as real orders are really executed. Only one-tick spreads are used, and the real orders are reweighted to the ghosts' mix of stocks.

**The problem of withdrawals.** Owners withdraw their orders and V does not. A withdrawn order might or might not have traded, so the real fill rate is only known to lie between two bounds: withdrawn orders never fill (at least), or they all would have (at most). The gap is narrow only for orders whose owners do not react. The age of the order is a guide to that. Of orders left alone by a cancellation, 43% are withdrawn within five seconds, but only 12% of those that had already rested ten minutes.

**How it was run.** The definitions were shaped on 30 December 2019 and 30 January 2020. The two pass criteria below were then written into `m6/lone_fates.py`, and the other six old days were run once. Nothing was committed in between, so the order of events rests on this note and not on a public timestamp. No price after a fill was read.

**Result, six days.** Percent filled within five seconds, averaged over days.

| What emptied the level | Real orders that had rested | Orders | Real, at least | Real, at most | Lock rule |
|---|---|---|---|---|---|
| A trade | any time | 348,767 | 93.4 | 97.3 | 81.9 |
| A trade | 10 seconds | 19,371 | **98.1** | 98.9 | 82.0 |
| A cancellation | any time | 1,758,292 | 10.8 | 54.1 | 42.1 |
| A cancellation | 1 minute | 26,452 | 20.6 | 42.0 | 42.2 |
| A cancellation | 10 minutes | 3,541 | 23.3 | **35.5** | 42.7 |

- **Criterion A, the sweep rule: accepted.** It needed at least 90% of real orders that had rested ten seconds to trade after a sweep, with a 95% interval over days. The result is 98.1% [97.5, 98.6]. Most of it is immediate: 93% trade at the same nanosecond as the trade that left them alone. If one more order had stood there, the sweep would have taken it.
- **Criterion B, the lock rule is too generous after a cancellation: not shown.** The lock rule's rate exceeds even the upper bound by 7.2 points on average, but the interval is [-1.9, 16.2]. On five of the six days the rule was above the bound, and on 18 October 2019 it was 5.8 points below it. The rule may be too generous. Six days do not establish it.

**Right total, wrong moment.** After a sweep the lock rule gives 82% against a real 98%, which looks like a modest error. The timing shows it is closer to a coincidence. The real fills come at the instant of the sweep. By that instant the lock rule has filled 4%. It reaches 41% a tenth of a millisecond later, and on the first design day most of that came from sells arriving 20 to 60 microseconds after the level cleared. That is about the time a fast trader needs to see the level disappear and quote on the other side. The rule finds the right orders for the wrong reason.

**What this settles for M6.** Between 27 and 40% of the lock rule's fills cannot be proved from the feed. The sweep rule settles 51 to 66% of those. The rest, 9 to 19% of the lock rule's fills, follow a cancellation and stay disputed. The checked rules leave them out, which probably errs in the strategy's favour, since real orders in that place do trade at least 23% of the time. That is why every verdict must also hold under the lock rules, which count all of them.

**What this does not settle.**

- *Real orders are not V.* The comparison assumes that a real last order and V would be treated alike. After a trade that is mild: V, like the real order, is a small bid at the back of the line. After a cancellation it is less so, and an order that has rested ten minutes is not a typical one.
- *Partial fills.* When a sweep reaches a real last order it takes all of it, up to 100 shares, 84 to 90% of the time. The sweep rule credits V in full, so it slightly overstates the size filled.
- *Wider spreads.* The test covers one-tick spreads only, like the primary metrics. The secondary table for wider spreads uses the same rules without this support.
- *Reactions.* This checks whether V would trade, not how others would have behaved because of it.

### What a replay cannot show

**The order would have changed what others did.** This is the main limit and no analysis of historical data removes it. In the replay, every other participant behaves as if V did not exist. In reality an extra 100 shares at the bid changes the displayed size and the imbalance that other algorithms react to. Some would join, some would cancel, and some sellers would hit the bid sooner. The bias has no known sign. Keeping V small limits it: M4's median order joined behind 700 shares, so 100 shares is a visible but modest addition. It is not zero.

The other limits are these.

- **Displaced trades.** Shares V would have taken are still shown going to someone else. The book after a fill is therefore slightly wrong.
- **Capacity.** The result holds for one small order at a time. It says nothing about size.
- **Other venues.** The feed is NASDAQ only. The touch is NASDAQ's, not the national best price, as in M5.
- **Competition on speed.** L is assumed. Others who see the same signal may join first, and the replay contains their orders only as they really were.

The conclusion can therefore be "these fills would have been worth X if nobody reacted", and never "this strategy earns X".

## 5. Measuring adverse selection

Three measurements, all on the simulated orders.

**The selection gap.** For no-signal orders, the mean of y over filled orders. Over all orders it is zero by construction, so this number is the cost of being filled, in ticks. It is expected to be negative. It is a check on the simulator, not a finding.

**Mark-outs from the fill.** The signed change in the mid from just before the fill to 0.1, 1, 5 and 30 seconds after it. The mid is read before the triggering message is applied. Reading it afterwards would hide the part of the loss that arrives with the fill itself. This separates an immediate loss (the level broke) from a slow one (informed flow).

**Fills against non-fills.** The mean of y for unfilled orders. If the forecast is right, the price moves away and the order is missed. The gap between filled and unfilled orders on the forecast's side shows directly how much of the forecast's skill went into moves it never captured.

All three are also split by shares ahead at entry, since M4 and the literature both suggest that the back of the queue is worse.

## 6. Baselines and arms

| Arm | Which orders count | Fills | Role |
|---|---|---|---|
| No signal | both sides, every decision | L3, checked rules | reference for V and D |
| Ridge on multi-level OFI | the side ridge favours | L3 | **V** |
| DeepLOB | the side DeepLOB favours | L3 | left out of the registered study |
| No signal | both sides, every decision | L3, strict rules | **D** |
| No signal | both sides, every decision | the uniform M4 L2 model | secondary |
| No signal | both sides, every decision | L3, front rule | secondary |
| Random side | one side at random, fixed seed | L3 | placebo, V must be near zero |
| Oracle | the side that will be right | L3 | upper bound |

Ridge is the primary signal and not DeepLOB. On M5's one-tick decisions they are level at five seconds (0.137 and 0.144). Ridge is far easier to explain and has fewer ways to break six years after training.

**The signal has no threshold.** It picks a side at every decision. A threshold would be a parameter to tune, and it would change which decisions are compared.

**Carrying a 2019 model to 2025 and 2026.** The M5 coefficients are frozen. Ridge divides order flow by each stock's typical depth, and that number is stale after six years and several stock splits. The replacement is the median depth at the touch from 9:30 to 10:00 on the same day, which uses no future data. Whether this changes ridge on the old days must be checked in stage 2. The calibrated L2 model keeps the curve M4 fitted on 30 December 2019.

**The intercept.** M5 saved ridge's coefficients but not its intercepts, so the frozen model could not be applied to a new day. The intercepts were recovered from M5's saved predictions (`m6/ridge_intercepts.json`). With them, `m6/forecast.py` reproduces every saved prediction on all 140 symbol-days to within 0.000002 ticks.

**DeepLOB is not ready.** M5 saved its forecasts a quarter second off M6's decision times. Using it here means running the saved network again at the right times. It is left out of the registered study.

**The gate.** Before V is read, check that ridge still forecasts: its unconditional five-second edge on the new days must have a 95% interval above zero. If it fails, V is declared uninformative, because an edge that no longer exists cannot be said to survive or not. D is unaffected.

## 7. Fees and rebates

All in dollars per share, for stocks at $1 or more. One tick is $0.01, so $0.0010 is 0.10 ticks.

| Item | Rate | Source |
|---|---|---|
| Remove liquidity, 2019 | 0.0030 | Standard fee, any tape: [Release 34-86026](https://www.sec.gov/files/rules/sro/nasdaq/2019/34-86026.pdf) |
| Add displayed, lowest tier, 2019, NASDAQ-listed | 0.0015 | Section 118(a)(1) text in [SR-NASDAQ-2019-036](https://listingcenter.nasdaqomx.com/assets/rulebook/nasdaq/filings/SR-NASDAQ-2019-036.pdf) |
| Add displayed, lowest tier, 2019, other listings | 0.0020 | Sections 118(a)(2) and (3), same filing |
| Remove liquidity, November 2026 | 0.0030 | [Release 34-106987](https://public-inspection.federalregister.gov/2026-24296.pdf) |
| Add displayed, lowest tier, November 2026, NASDAQ-listed | 0.0013 | same release |
| Add displayed, lowest tier, November 2026, other listings | 0.0018 | same release |

The lowest tier is primary because it needs no volume. Higher tiers reach about 0.0030, which only large firms earn. That case is shown as one labelled sensitivity row, since it lowers the hurdle from 0.17 ticks to zero, and hiding that would be misleading.

**The test days.** NASDAQ set the lowest tier to these same rates, 0.0018 and 0.0013, in June 2022 ([Release 34-95091](https://www.sec.gov/rules/sro/nasdaq/2022/34-95091.pdf)), cutting them from the 2019 rates above. The November 2026 filing still shows them. The test days, in December 2025 and May 2026, fall between the two. No filing that changed them in between was found, but no rule text dated to those months was found either, so this is an inference. V does not involve fees, and the rebate matters to D only through the mix of listings.

**Tick size.** A half-cent tick for some stocks and a lower fee cap were adopted in 2024. Compliance was put off to November 2026 ([order of 31 October 2025](https://www.sec.gov/files/rules/exorders/2025/34-104172.pdf)) and then to November 2027 ([Release 34-105656](https://www.sec.gov/files/rules/exorders/2026/34-105656.pdf)). Every candidate day therefore trades on a one-cent tick.

## 8. Data: what is clean

"Clean" here means that no study has looked at any outcome on that day.

| Day | M4 | M5 | Volatility study | Elsewhere | Status for M6 |
|---|---|---|---|---|---|
| 30 Jan 2019 | | train, universe | yes | other projects | used |
| 27 Mar 2019 | | train | yes | other projects | used |
| 30 Jul 2019 | | train | yes | other projects | used |
| 30 Aug 2019 | | train | yes | other projects | used |
| 18 Oct 2019 | | | yes | another project | used, but new to M4 and M5 |
| 30 Oct 2019 | | validation | yes | other projects | used |
| 30 Dec 2019 | yes | **test** | yes | other projects | used |
| 30 Jan 2020 | yes | **test** | yes | other projects | used |
| Nine days, 2021 to 2026 | | | reserved | | unread, promised to the volatility replication |
| 16, 17, 18 Dec 2025 | | | | | **clean** |
| 15, 18 May 2026 | | | | | **clean**, year inferred |

**None of the eight days on disk is honestly out of sample.** 18 October 2019 comes closest, but another project of mine already scored order-flow signals against next-minute returns on it, which is close to what M6 measures.

The five clean days are on [NASDAQ's server](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/) and are not in `data/manifest.tsv`. They total 65.5 GB compressed. The May files are named `itch50_05_15.gz` and `itch50_05_18.gz`, with no year. They were posted on 9 June 2026. In 2025, 18 May was a Sunday, and in 2026 the two dates are a Friday and the next Monday, so 2026 is the natural reading. It must be confirmed against known prices when they are first opened.

### Options

- **A. Develop on the old eight, freeze, test once on the clean five. Chosen on 23 December 2026.** It keeps the test honest and leaves the reserved days alone. The price is a six-year gap between training and test, which the gate in section 6 handles.
- **B. Retrain on the December days and test on the May days.** This removes the stale-model problem but leaves two test days, which section 9 shows is too few to conclude anything.
- **C. Open the nine reserved days.** This gives up to fourteen days and real power. It also spends the volatility study's replication set for a different purpose. That is a decision for that project, and not one M6 should take on its own.
- **D. Buy more days.** Twenty or more consecutive days would fix both the power and the stale model. The cost has not been looked up.

**Hygiene.** The clean days are not downloaded until the code is frozen and tagged. The universe stays M5's twenty names, with FB read as META. A name that no longer trades, or no longer meets the minimum counts in section 3, is dropped by that rule and never replaced.

## 9. Inference and power

**The unit is the day.** There will be roughly 4,000 decisions per symbol per day, but they are not independent. Orders seconds apart share the same price path, and all stocks share the market. Treating them as independent would give tiny, false error bars. Each day yields one V and one D, and the interval is a t interval on the day values.

Five days rules out two familiar methods. A bootstrap over five days is unreliable, because it can only reuse five values. An exact sign-flip test has 2^5 = 32 outcomes, so its smallest two-sided p-value is 2/32 = 0.0625, and it can never reach 5%. The t interval assumes that day averages are roughly normal, which is reasonable for averages over many stocks and orders but cannot be checked with five values. The day values will be printed next to every interval.

**Multiple testing.** There are two confirmatory quantities, V and D. Each gets a 97.5% interval, so the chance that either interval misses its true value is at most 5%. Everything else is labelled descriptive.

**The size that matters: 0.10 ticks.** It was fixed on 23 December 2026, before any M6 result existed. It is well over half of ridge's one-tick edge (0.137) and more than half of the 0.17 tick hurdle, so an error or an effect of that size would change a reader's decision. It was set when D still meant the L2 error. It is kept for the new D, because the argument for it does not depend on where the error comes from.

**What five days can detect.** With five days and 97.5% intervals the t multiplier is 3.50. Let sd be the standard deviation of the day values.

| Days | Half-width of the interval | Smallest effect found with 80% power |
|---|---|---|
| 3 | 3.58 sd | 4.6 sd |
| 5 | 1.56 sd | 2.05 sd |
| 7 | 1.12 sd | 1.49 sd |

To detect 0.10 ticks with 80% power, sd must be at most 0.049. For comparison, the unconditional one-tick edge at five seconds, computed on M5's validation and test days, had sd 0.053 for ridge, 0.034 for the deep OFI model and 0.014 for DeepLOB. Each of those comes from only three days, so they are rough. V conditions on fills, which adds noise, and subtracts a paired baseline, which removes some. **The study is borderline, and this is its weakest point.** D compares two rule sets on the same orders, so it should be much steadier.

**The power rule, applied before the clean days are opened.** In stage 2, compute V and D on the old days: D on all eight, V on the four that ridge was not trained on. Take the upper 80% confidence limit of each sd, because an sd from a handful of days is itself uncertain.

- If the limit is at most 0.049, that metric goes ahead as confirmatory.
- If it is between 0.049 and 0.064, it goes ahead, labelled underpowered. The interval's half-width is still at most 0.10.
- If it is above 0.064, that metric is not tested on the clean days. The choice is then more data or a smaller claim.

## 10. What will count as an answer

Written before any result. CI is the 97.5% interval.

| Metric | Result | Verdict |
|---|---|---|
| V | gate fails | **Uninformative.** The 2019 model has expired. |
| V | CI entirely above 0 | **Yes, the edge survives filling.** Called small if the CI is also entirely below 0.10. |
| V | CI entirely below 0.10 and not above 0 | **No.** Any surviving edge is smaller than 0.10 ticks. |
| V | CI includes both 0 and 0.10 | **Uninformative.** |
| D | CI entirely above 0.10 or below -0.10 | **Yes, the fill rule materially changes the answer.** |
| D | CI entirely within -0.10 to 0.10 | **No, not materially.** |
| D | anything else | **Uninformative.** |

A verdict must also hold when the lock rules replace the checked rules, which for D means strict minus lock. If it changes, the verdict is "depends on the disputed fills", and that is the finding. V under the strict rules is reported but does not decide.

**Profit.** The words "makes money" are allowed only if the 95% interval of net ticks per filled share is above zero at the lowest rebate tier, exiting by crossing, under the checked and the lock rules. I do not expect this. Because of section 4's limits, even that result would be described as a replay result and not as a strategy.

No parameter changes after the clean days are opened. A bug found afterwards is fixed, the run is repeated, and both versions are reported.

## 11. Verification

The rule from M1 to M4 stands: every layer is checked against something it cannot fake.

**An independent Python reference.** A second simulator, written from this document and not from the C++, on top of `tools/itchref/bookref.py`. It finds V's position by walking the queue each time and keeps no running count. Both must agree on every field of every order: join time, shares ahead at entry, each partial fill, its rule and its time. The comparison runs on synthetic days and on full real days for at least two symbols.

**The shadow test, on real fills.** This is the strongest check available, because it uses fills that really happened. Take M4's tracked real orders and place V immediately ahead of each one, at the same price and time. When the real order trades at the front of its queue, V must be filled at that same message or earlier. If V is filled while the real order rests on unfilled, something is wrong or the exchange broke priority. In M4, 97.5% of filled orders were at the head when filled, so agreement should be about that high. The gate is 97% agreement, with every exception classified by cause.

**Property tests** on random event streams:

- the shares ahead always equal a direct count from `FastBook`, and never increase;
- no fill happens while shares are ahead;
- of two orders at the same price, the earlier one never fills later;
- strict fills are a subset of checked fills and of lock fills, and lock fills of wide fills;
- cutting the file off at any time leaves every earlier result unchanged, which catches look-ahead;
- the real book's checksum is identical with and without simulated orders.

**Planted bugs.** `m6/planted_bugs.py` edits a copy of the simulator, rebuilds it and runs the tests. At least one test must fail for each of its twenty-one bugs, among them:

- fill V as soon as the queue ahead reaches zero;
- count a cancel from behind as if it were ahead;
- let a same-price replace keep its place;
- join the queue as it stood at the decision and not at t + L;
- let a C message fill V;
- accept a behind-execution while shares are still ahead;
- read the quote after the triggering message;
- give the L2 arm the L3 count;
- treat a level emptied by cancellations as a sweep.

The analysis has its own set, `m6/planted_bugs_analysis.py`, with twenty-nine bugs. Among them are the wrong sign of y for sells, a rebate paid on unfilled orders, forecasts shifted one row into the future, a depth scale that sees the whole day, and the rebates of NASDAQ-listed and other stocks swapped.

**Checks on the statistics.** The random-side placebo must give V near zero on the old days. A synthetic day with a known planted V must give it back. The whole analysis runs end to end on synthetic days before it touches a real one.

**Protecting the frozen study.** The volatility study's drivers refuse to run if any file is added under `tools/` or if `data/manifest.tsv` changes, and that file's hash is part of the registration. So M6 does neither. The engine goes in `include/itchbook/passive/`, everything else in a new top-level `m6/` folder, and the new days in `m6/manifest.tsv`. `tools/est`, `data/phase4` and `data/phase5` are not touched.

### Results so far (23 December 2026)

The simulator checks use 30 December 2019 and 30 January 2020. The real-order check uses all eight old days. Earlier studies had already used every one of them.

- **Tests of the simulator.** 19 hand-worked cases and 6 properties pass, also under the address and undefined-behaviour sanitizers. 21 of 21 planted bugs are caught.
- **The sweep rule,** added after the real-order check. Two tests on all eight days. The strict, lock, wide and L2 results of all 1,363,200 orders are the same as before the change. And the first fill under the checked rules falls at the same nanosecond as in a separate count made from the real-order episodes, for all 856,316 one-tick orders that can be compared. The simulator finds a sweep in V's queue, and the episodes find it in the book.
- **Tests of the real-order check** (`include/itchbook/passive/lone.hpp`, `m6/itch_lone.cpp`). 11 hand-worked cases pass and 10 of 10 planted bugs are caught. One of the ten was missed at first, and a test was added for it. A separate Python version, `m6/ref/loneref.py`, agrees on every episode of two synthetic settings and of SBUX on 30 December 2019. The analysis script has a self-test with answers worked out by hand.
- **Python reference.** Identical on every field, the sweep rule included, for three synthetic settings, and for SBUX and AMZN on 30 December 2019: 17,040 orders.
- **Shadow test**, under the strict and lock rules. On M5's twenty stocks, following 1 in 16 real orders that joined the best price:

| | 30 Dec 2019 | 30 Jan 2020 |
|---|---|---|
| Real orders followed | 231,740 | 391,134 |
| Filled, real or simulated | 10,372 | 16,532 |
| Same shares at the same message | 99.90% | 99.96% |
| Real order filled out of turn | 10 | 5 |
| Only the simulated order filled | 0 | 1 |

The gate was 97%. The test shows that the simulated queue reaches zero exactly when the exchange reaches that place in line. It does not test the other rules, because the real order is always there to take the trade, and it cannot test how others would have reacted to an extra order. Separately, 373 and 469 of the followed orders were hit by C messages, which by design never fill V, so the simulator slightly under-fills.

- **The analysis code** (`m6/forecast.py`, `m6/analyse.py`), tested on synthetic days only. A second version in plain Python, `m6/ref/analyseref.py`, recomputes every metric one order at a time and agrees to nine decimals. On days with a planted answer, the known V and D come back: over sixteen fresh days, a planted V of 0.2787 was found as 0.2775 and a planted D of 0.0375 as 0.0374. With no planted edge V is near zero, and the random side always is. Changing the data after a decision never changes its forecast. 25 of 25 planted bugs are caught. All of this was done before the code met a real day. The front rule and the two predictions were added after the pilot, with planted answers of their own and four more planted bugs. One of the four was missed at first and a test was added for it, so the count is now 29 of 29.

**What the fill counts show.** These are simulated orders at one-tick decisions, primary settings. No profit was looked at. The first two days are the ones the rules were designed on.

| Percent filled within 5 seconds | Strict | Checked | Lock | Checked fills that strict misses | Lock fills still disputed |
|---|---|---|---|---|---|
| 30 Dec 2019 | 14.8 | 20.5 | 24.9 | 28% | 19% |
| 30 Jan 2020 | 26.3 | 32.4 | 37.0 | 19% | 13% |
| 30 Jan 2019 | 27.4 | 34.6 | 37.8 | 21% | 9% |
| 27 Mar 2019 | 25.8 | 32.4 | 38.3 | 21% | 16% |
| 30 Jul 2019 | 16.5 | 22.7 | 27.0 | 27% | 17% |
| 30 Aug 2019 | 18.4 | 25.5 | 30.5 | 28% | 17% |
| 18 Oct 2019 | 19.5 | 26.3 | 30.6 | 26% | 15% |
| 30 Oct 2019 | 17.7 | 24.6 | 29.4 | 28% | 18% |

*The fill rule decides a lot.* Strict and lock differ by 27 to 40% of the lock rule's fills. The hidden-trade question hardly matters: on the two design days the wide rules add 0.1 points or less.

*The queue model decides little, at this horizon.* On the two design days the uniform model fills 25.6% and 37.8% of orders under the lock rules, and 97.2% and 97.9% of its fills are also L3 fills. M4's much larger errors were for long queues. A 100-share order that rests five seconds at a one-tick spread is mostly filled when its whole level is cleared, and then every model agrees. For the L2 error to reach 0.10 ticks, the invented fills would have to differ from the real ones by about 3.6 and 4.7 ticks, which is implausible in five seconds on these stocks.

- **The day check** (`m6/check_day.py`). It applies the registered rules for dropping a day and answers keep, drop or look. Synthetic files that break the rules in nine known ways are each judged as they should be, and an undamaged one is kept. It also cuts out the registered stocks and numbers their orders afresh. That matters because the simulator's tables are as long as the largest order number: on 30 January 2020 its memory falls from 3.67 GB to 0.15 GB. On all eight old days the 1,363,200 simulated orders and every forecast are the same as before. Only the columns that hold a message's position in the file differ, and the analysis does not use them.

### The pilot (23 December 2026)

Run once on the eight old days, after the analysis code was committed (`6cae0bc`). **Exploratory:** every one of these days had been used before. V uses the four days ridge was not trained on, and D uses all eight. All figures are ticks per filled share at a one-tick spread. V and D have 97.5% intervals and the rest 95%. The independent version agrees on every metric on the four days it was run on. The full output is in `m6/results/`.

| | Mean | Interval | Day sd | Under the lock rules |
|---|---|---|---|---|
| Ridge's edge before filling | 0.126 | [0.101, 0.150] | 0.015 | |
| **V**, what is left of it after filling | **-0.004** | [-0.027, 0.019] | 0.011 | -0.001 [-0.020, 0.019] |
| V with a random side | -0.006 | [-0.021, 0.009] | 0.009 | -0.005 |
| **D**, strict minus checked | **-0.181** | [-0.190, -0.172] | 0.009 | -0.236 [-0.276, -0.195] |
| L2 error | 0.021 | [0.018, 0.023] | 0.003 | |
| Net per filled share, ridge's side, crossing to exit | -1.32 | [-1.48, -1.17] | 0.098 | -1.26 |

**The power rule says go for both.** The 80% limits on the day sd are 0.019 for V and 0.012 for D, against the 0.049 allowed. Replacing M5's depth scale with the opening one leaves ridge's edge almost unchanged: 0.1263, 0.1165 and 0.1469 on the last three days, against 0.1267, 0.1173 and 0.1457.

**On these days the edge does not survive being filled.** An average fill comes with a mid move of 1.02 ticks against the order. On ridge's side it is 1.03, and on the other side 1.02. The forecast says nothing about how bad a fill will be.

**It does say how likely a fill is.** Over all eight days, orders on ridge's side were filled 25.7% of the time, and orders on the other side 36.0%. So the forecast's edge is real, and it sits in the orders that do not fill. This is what *The Market Maker's Dilemma* reported for Bitcoin. On the four days used for V, ridge's side loses 0.376 ticks per posted order and quoting both sides loses 0.423, so the signal reduces the damage without ever earning.

**D has the opposite sign to my prediction.** I expected the strict rules to flatter a strategy, because they leave out fills made as the level breaks. The breakdown shows why that was wrong.

| What filled the order (checked rules, eight days) | Per 100 orders | Mean y |
|---|---|---|
| An order behind it traded | 11.7 | -0.90 |
| A trade beyond its price | 2.8 | -1.66 |
| A sweep, and a later trade proved it | 9.3 | -1.37 |
| A sweep that no later trade ever proved | 7.0 | -0.44 |

The strict rules wait for a later trade to prove the fill. That proof comes mainly when the price keeps moving against the order. When the price recovers, no proof comes and the fill is never counted. So asking for proof keeps the bad sweeps and drops the milder ones. It uses what happens after the fill to decide whether there was a fill, which is a form of look-ahead. Per filled share the strict rules look 0.18 ticks too bad. Per posted order they look better than the checked rules (-0.360 against -0.420), because they miss some losing fills altogether. Neither number is what a better-supported rule gives, and they err in opposite directions.

**How far apart the rules are.** The front rule was added after the pilot, so this table is exploratory twice over. It covers the eight old days, at one-tick spreads, for orders on both sides. Net is after crossing to exit. The interval for strict is at 97.5% and the others at 95%. Every day is in `m6/results/pilot_fill_rules.tsv`, and the independent version agrees on the two days it was run on.

| Rule | Filled, percent | Mean y | m, compared with checked | Net per posted order |
|---|---|---|---|---|
| Strict | 23.8 | -1.20 | -0.181 [-0.190, -0.172] | -0.360 |
| **Checked** | 30.9 | -1.02 | 0 | -0.420 |
| Lock | 35.4 | -0.97 | +0.055 [0.023, 0.087] | -0.450 |
| Front | 42.3 | not computed | +0.338 [0.283, 0.393] | not computed |

From strict to front the average fill changes by 0.52 ticks. That is about the half tick a passive order earns at a one-tick spread, so the choice of rule can hide or invent the whole reward. The lock rule, the closest to hftbacktest's, differs from checked by less than 0.10. The large errors are at the two ends: demanding proof, and accepting position. The front rule looks better because some orders reach the front and are never traded with, and those are mostly the ones where the price then moved their way.

**The two predictions on the old days.** The fill gap is -10.3 points [-10.7, -9.9] and the proof gap is -0.96 ticks [-1.08, -0.83]. Both suggested themselves in these data, so only the clean days can test them.

## 12. Stages

The times are estimates of working time, mostly review. The machine time per full-day replay is based on M5's feature extraction, which took between 44 seconds and about 10 minutes a day.

| Stage | Work | Estimate | Stop point |
|---|---|---|---|
| 0 | Settle section 13, finish the literature search: **done 23 December**. Register the plan: **frozen, to be submitted** | before 2 January | Plan registered, or M6 dropped. |
| 1 | Simulator, Python reference, property tests, planted bugs, shadow test, real-order check of the fill rules, sweep rule, analysis code and its tests: **all done 23 December** | 1 to 2 days | All checks pass, or no further. Old days only. |
| 2 | Pilot on the eight old days: fill rates, scale check, placebo, power rule: **done 23 December** | | **Go**, for both V and D. |
| 3 | Freeze and tag. Download five days, verify, one run | 1 day, plus the download | Results exist. Nothing changes after this. |
| 4 | Secondary tables, figures, walkthrough, README | 2 to 3 days | Walkthrough reviewed. |

Each stage is useful alone. If stage 2 says no-go, stages 1 and 2 still give a verified passive-fill simulator, a fill rule tested on real orders, and D on eight days, labelled as exploratory.

## 13. Decided, and still open

Decided on 23 December 2026, before any M6 profit figure:

- **Test data:** option A in section 8, the five clean days, opened once.
- **The size that matters:** 0.10 ticks, for both V and D.
- **Q2 and the fill rule:** Q2 asks what the fill rule is worth, and the checked rules are primary. Decided after the real-order check, and before any profit figure.
- **M5's text:** corrected, so that the one-tick cost is compared with the one-tick edge.

- **The disputed fills:** both extremes are reported, and neither is picked. After a cancellation the real rate is only known to lie between about 23 and 36%.
- **Horizon and size:** 5 seconds and 100 shares. Both are reasoned choices and not derived ones, and the results depend on them.
- **DeepLOB:** left out of the registered study. Its saved forecasts are a quarter second off M6's decision times.
- **Two predictions to register.** The pilot suggested them, so on the old days they prove nothing. On the clean days they can fail. (a) Orders on ridge's side are filled less often than orders on the other side. (b) Sweeps that a later trade proves have a worse mean y than sweeps that none does. Each holds if its 95% interval is entirely below zero. They are outside the two confirmatory tests.

Still open: submission of the registration.

## 14. Questions to expect

*Why not just report profit?* Because profit mixes the effect being studied with a fee tier, an exit rule and the age of the model. If it came out negative, nobody could say which one was responsible.

*Isn't it obvious that fills are adversely selected?* Yes, and it has been published. The open question is whether a forecast's edge is larger than that selection, and how far an L2 backtest misjudges it.

*You predicted the wrong sign for D. What did you learn?* That a fill rule can look ahead. Waiting for a later trade to prove a fill keeps the fills after which the price kept falling, and drops the ones after which it recovered.

*Does anyone use the strict rule?* Yes. The simulator behind a 2026 paper on E-mini futures fills an order only when a later trade reaches an order behind it. I found one case and do not claim it is common.

*Has this comparison been done before?* The idea has been proposed, for Treasury futures, and simpler versions have been run against a commercial simulator. What I add is a rule checked on real orders, and a measured size.

*Where did the forecast's edge go?* Into the orders that never filled. The forecast lowers the chance of being filled from 36% to 26%, and does not make the fills it gets any better.

*Why does reaching the front of the queue not count as a fill?* Because being first means being next, not being traded with. The level can sit there until the order expires. A recent paper on NASDAQ stocks does count it. On the old days that makes the average fill look 0.34 ticks better.

*How do you know your simulated fills are right?* In two ways. Where a real order stood right behind the simulated one, both filled at the same message 99.9% of the time. And the rule that needs an inference, being taken by the trade that empties the level, was tested on real orders in the same place: 98% of them traded, most at the same nanosecond.

*What about the fills you cannot confirm?* After a cancellation the feed does not say. The checked rules leave those fills out, the lock rules count them all, and a verdict that depends on the choice is reported as depending on it.

*Your second criterion failed. Why keep the lock rule out?* Because not shown to be wrong is not the same as shown to be right. The sweep rule passed a test that it could have failed. The lock rule after a cancellation has no such support, so it is a sensitivity run and not the main result.

*Why trust five days?* Only as far as the interval allows. The power rule decides before the test whether five days are enough, and "uninformative" is one of the listed answers.

*What is the biggest thing this cannot tell you?* How others would have reacted to the order. Only live trading can show that.
