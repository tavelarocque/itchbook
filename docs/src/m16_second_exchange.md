# M16: Does it hold on another exchange?

*itchbook design document, milestone 16, 29 December 2026. The question, the measures and the predictions below were written and committed before the recording began.*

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

The order within a line cannot be checked that way, because the whole books list the orders at a price by their numbers. Of two orders sent at the same time the one with the higher number can come first. The trades show who is right: in about an hour of Bitcoin and Ether all 1,732 went to the order that I had first in line. In 4 of them the lowest number was another one. The same count is made for the six pairs and stands next to the results.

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
