# M16: Does it hold on another exchange?

*itchbook design document, milestone 16, 29 December 2026. The question, the measures and the predictions below were written and committed before the recording began.*

*The results are at the end. They were added on 2 January 2027, and nothing between this line and them was changed.*

## Why this milestone

Everything in this project about queues comes from one exchange and from eight days in 2019 and 2020. M4 found that cancellations come from behind: for an order in the middle of its queue only 4 to 5% of the cancelled shares stood ahead of it, where the usual guess says half. M12 found that this guess makes a simple market maker look better than it is. Both could be a habit of NASDAQ, of its traders or of those years.

Another exchange answers that better than more days of the same one. It should be as different as possible and still have the one thing that matters: a line at each price, first come, first served, in which every order can be seen.

## The exchange

Bitstamp trades cryptocurrencies, around the clock, every day of the year. It publishes every order by its number, without an account: when it is created, when a part of it trades, when it goes. Each event names the one before it, so a lost message is noticed. Trades name both orders.

Before choosing it I looked at two things, on a recording of 90 seconds of Bitcoin against the dollar, a pair that is not in the study.

- **Is the stream complete?** 37,895 events, no break in the chain. Applied to a whole book at the start they gave the whole book at the end, except for 3 of 7,720 orders, which were cancelled in the 0.17 seconds before the first event.
- **Is the first in line served first?** In all 51 trades the order that was hit was the first at its price. In 25 of them others stood behind it.

## The pairs

A place in a queue matters only where there is a queue. Bitcoin moves in steps of one cent at 48,000 dollars, so hardly two orders share a price. I looked once at the book of all 252 pairs and took the six with the most orders at a price among those against the dollar that trade more than 50,000 dollars a day.

| Pair | Orders at the best bid and ask in that one look | Dollars traded in a day |
|---|---|---|
| USDT/USD | 12 and 2 | 17.5 million |
| USDC/USD | 5 and 1 | 2.7 million |
| WLFI/USD | 4 and 2 | 0.2 million |
| PEPE/USD | 3 and 9 | 0.16 million |
| SHIB/USD | 6 and 7 | 0.14 million |
| BONK/USD | 11 and 12 | 0.06 million |

**USDT/USD is the main pair**, because it is the only one with long queues and a lot of trading. The other five are reported next to it and decide nothing. Apart from that one look and a count of messages in one minute I have seen no data of these six.

## The days

Whole days in UTC: 30 and 31 December 2026 and 1 January 2027. The recorder starts on the afternoon before, and what it hears before the first midnight does not count. An hour with a gap in the connection is left out as a whole, and a day with fewer than 20 good hours too. An hour is good if the chain has no break and every whole book in it is matched by the stream.

These are the last days of the year, and that is not a normal week. But the market never closes, and there is no choice of days here: they are simply the next ones.

## The measures

They are those of M4 and M12, with amounts of the coin instead of shares.

1. **Who leaves.** For every order that joins the best price behind at least one other, and for every withdrawal at its price while it rests: how far back it stands, r, the amount ahead divided by the amount ahead and behind, and whether what was withdrawn stood ahead of it. The number is the share of withdrawn amount that stood ahead, for r between 0.45 and 0.55. An even guess says 0.5. NASDAQ: 0.04 to 0.05.
2. **What the guess does to a backtest.** M12's market maker that stays, with its real place and with the even guess. The number is the difference in profit per unit filled, in ticks, one second after the fill. NASDAQ: 0.033, the guess too good.

## How the numbers are made

*Added in the afternoon of 29 December 2026, after the recorder was started and before the first of the three days began. I built and tried all of it on Bitcoin, Ether and made-up streams. No price, order or result of the six pairs has been looked at, only how many messages came.*

`m16/line.py` turns the stream into lines of orders, `m16/study.py` makes the two numbers. It refuses to open the six pairs before the last day is over.

The stream has traps. The first three would have changed the numbers, the last would have thrown away good hours:

- An order that trades at once is announced like any other, at its limit, before its trades. Taken at its word it would stand across the other side of the book for a moment and count as the best price. It is kept in hand until its price no longer reaches the other side, and only what is left of it joins a line. Some of these are withdrawn in that same moment.
- `amount_traded` is what one event traded, not a running sum. Read as a sum, trades turn into withdrawals.
- A deleted order may have traded or been withdrawn. Only the amount traded in that event tells which.
- An order to buy for so many dollars is announced with an amount of zero, because its amount is not known yet.

An hour counts only if every whole book in it has the same orders with the same amounts as mine. On the Bitcoin and Ether recordings none differed.

The order within a line cannot be checked that way, because the whole books list the orders at a price by their numbers. Of two orders sent at the same time the one with the higher number can come first. The trades show who is right: in one hour of Bitcoin and Ether all 1,940 went to the order that I had first in line. In 4 of them the lowest number was another one. The same count is made for the six pairs and stands next to the results.

These choices were open in the plan above and are fixed now:

- An order is watched from the moment it joins, also if that was before midnight. Only withdrawals within the good hours of a day count, once for every watched order in the same line, as in M4.
- A withdrawal and a new order at the same price are two things here. NASDAQ has a message that does both at once, and M4 left those at the same price out.
- The maker's orders are worth 100 dollars, and it stops adding on a side at 1,000. It runs through every stretch of good hours without a pause, starting with nothing. What it sends arrives after 1 ms, as in M12. The same with 100 ms stands next to it, because a program at home is not faster, and decides nothing.
- Profit is without fees. They are the same for both runs and fall out of the difference.
- Bitstamp counts time in whole milliseconds. Within one the simulator shows only the end.

The tests: made-up streams in Bitstamp's words whose lines and answers are known, a second, slow count that takes the trades from the other channel and walks every line from its front, the simulator's book against Bitstamp's own at the time of every whole book, a backtest worked out by hand, and 57 planted bugs that all have to be noticed.

## What I expect

- **Claim 1.** The share is below 0.25, half of what the even guess says, for USDT/USD on every day. I expect it higher than on NASDAQ, about 0.1 to 0.2. The queues are much shorter and a few programs own much of them. A program that takes back all its orders at once also takes those near the front.
- **Claim 2.** The even guess makes the maker look better than it is, for USDT/USD on every day. I do not say by how much.
- If claim 1 fails, "cancellations come from behind" is a fact about NASDAQ and not about queues. Then the README has to say so, and that is worth knowing.

With three days neither claim is a test in the sense of M11 and M12. It is a prediction written down first, and it can be wrong.

## What this cannot say

One exchange, a handful of pairs and a few days at the end of a year. Bitstamp shows only its own orders, and for the same coin there are larger places elsewhere. Orders hide here too. And nothing is said about whether anybody could earn money with this.

The recordings stay on my computer. Only counts and results go into this repository.

## Results

*Added on 2 January 2027.* The recording ended at 00:05 UTC that day. `m16/study.py` ran once, with the code of commit 250a0be, which was public before the first of the three days began.

**Neither prediction held.**

| USDT/USD | 30 December | 31 December | 1 January | Predicted | NASDAQ |
|---|---:|---:|---:|---|---|
| Share of the withdrawn amount that stood ahead | 0.318 | 0.299 | 0.351 | below 0.25 | 0.04 to 0.05 |
| The even guess makes the maker look better by, in ticks | -0.023 | -0.050 | -0.099 | above zero | 0.033 |

**Who leaves.** The share is below the even guess of 0.5 on every day, so more of what was withdrawn stood behind than in front. But it is far from NASDAQ, and above the 0.1 to 0.2 that I expected. So "cancellations come from behind" in the strong form of M4, 4 to 5% ahead in the middle of a queue, is a fact about NASDAQ and not about queues.

**What the guess does to a backtest.** On NASDAQ it flattered the maker. Here it made the maker look worse, on all three days. It also gave it fewer fills than the real place did, 496 for 556 on the first day, where on NASDAQ it gave more. I do not know why, and the plan has no test for a reason. What follows is narrow: the sign of the error cannot be carried from one market to another.

**The other five pairs** decide nothing, as the plan says. In all 15 of their days the share is below 0.25, between 0.003 and 0.222. The guess is too good on 10 of the 15.

| Pair | Day | Good hours | Withdrawals | Stood ahead | Even guess | Fills, real and guessed | Maker, real | Maker, guessed | Guess too good by | The same at 100 ms |
|---|---|---|---|---|---|---|---|---|---|---|
| usdtusd | 2026-12-30 | 21 | 554 | 0.318 | 0.497 | 556 and 496 | -0.054 | -0.077 | -0.023 | -0.018 |
| usdtusd | 2026-12-31 | 24 | 446 | 0.299 | 0.501 | 504 and 451 | -0.026 | -0.076 | -0.050 | -0.031 |
| usdtusd | 2027-01-01 | 24 | 51 | 0.351 | 0.511 | 193 and 153 | -0.053 | -0.152 | -0.099 | +0.002 |
| usdcusd | 2026-12-30 | 21 | 102 | 0.003 | 0.500 | 327 and 369 | +2.340 | +1.827 | -0.513 | -0.832 |
| usdcusd | 2026-12-31 | 24 | 182 | 0.004 | 0.504 | 391 and 402 | +0.293 | +0.352 | +0.059 | +0.101 |
| usdcusd | 2027-01-01 | 24 | 38 | 0.055 | 0.488 | 150 and 175 | +1.033 | +0.873 | -0.160 | +0.125 |
| wlfiusd | 2026-12-30 | 21 | 3,498 | 0.222 | 0.498 | 189 and 192 | -0.240 | -0.241 | -0.001 | +0.002 |
| wlfiusd | 2026-12-31 | 24 | 2,984 | 0.164 | 0.497 | 159 and 203 | -0.150 | -0.151 | -0.001 | +0.020 |
| wlfiusd | 2027-01-01 | 24 | 2,418 | 0.181 | 0.498 | 229 and 268 | -0.188 | -0.182 | +0.006 | +0.013 |
| pepeusd | 2026-12-30 | 21 | 11,254 | 0.138 | 0.503 | 354 and 420 | -0.104 | -0.064 | +0.040 | +0.063 |
| pepeusd | 2026-12-31 | 23 | 12,555 | 0.134 | 0.501 | 377 and 521 | +0.017 | +0.107 | +0.090 | +0.094 |
| pepeusd | 2027-01-01 | 24 | 9,341 | 0.094 | 0.501 | 209 and 193 | -0.035 | -0.037 | -0.003 | +0.021 |
| shibusd | 2026-12-30 | 21 | 36,322 | 0.038 | 0.499 | 258 and 345 | -0.152 | -0.053 | +0.099 | +0.121 |
| shibusd | 2026-12-31 | 23 | 53,419 | 0.031 | 0.501 | 313 and 518 | -0.038 | +0.046 | +0.085 | +0.113 |
| shibusd | 2027-01-01 | 24 | 151,757 | 0.006 | 0.497 | 217 and 425 | -0.085 | +0.055 | +0.140 | +0.167 |
| bonkusd | 2026-12-30 | 21 | 11,657 | 0.105 | 0.499 | 210 and 248 | -0.189 | -0.167 | +0.022 | +0.022 |
| bonkusd | 2026-12-31 | 24 | 8,520 | 0.082 | 0.501 | 122 and 181 | -0.111 | -0.018 | +0.093 | +0.096 |
| bonkusd | 2027-01-01 | 24 | 5,270 | 0.076 | 0.501 | 161 and 201 | -0.080 | -0.056 | +0.024 | +0.024 |

(Withdrawals are those seen from r between 0.45 and 0.55. Amounts ahead are shares of what was withdrawn. The maker's numbers are ticks per unit filled, one second after the fill, without fees.)

**How much weight this carries.** Not much beyond the verdict. There are no error bars: three days are too few for them. On 1 January only 51 withdrawals counted for USDT/USD, and the maker had between 153 and 556 fills a day. With a delay of 100 ms instead of 1 ms the third day changes its sign, to +0.002.

**What went wrong on the way.**

- The recorder was dead for two hours on the evening of 29 December in Vancouver, because the program that had started it was restarted. 30 December lost the hours 1, 2 and 3 UTC and kept 21. The plan asks for 20.
- PEPE and SHIB lost one hour each on 31 December. A whole book already showed an order that was stamped 45 and 25 microseconds after it. Nothing was missing, but the rule wants every whole book to match, and the rule stayed.
- In three seconds of 31 December 15 trades in USDT/USD are in the stream of orders and not in the stream of trades. The study takes them from the orders.

**Is the first in line served first?** Nearly always. In USDT/USD 8,770 of 8,785 trades went to the order that I had first. The other 15 went past an older order at the same price, in hours where every whole book matched. One reason could be a buyer or seller who would have met an order of his own, but the stream does not say. In the other five pairs all 19,734 trades went to the first.
