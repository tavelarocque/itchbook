# itchbook

A backtester that knows where your order really stands in the queue.

On NASDAQ, orders at the same price trade first come, first served. If you bid behind 3,000 shares, those 3,000 have to trade or be cancelled before you get anything. A backtest on ordinary price data sees only how large the queue is, so it has to guess how many of the shares that disappear were in front of you. NASDAQ's TotalView-ITCH feed names every single order, so itchbook does not guess: it keeps every queue order by order and puts yours into it. It can also run with the usual guesses, which shows what they do to your results.

```bash
pip install "git+https://github.com/tavelarocque/itchbook#subdirectory=python"
python -m itchbook
```

Installing compiles a small C++ library, which takes a few seconds. You need Linux or macOS, Python 3.11 or later, a C++20 compiler (GCC 13+, Clang 17+ or Xcode's command line tools 15+) and zlib, which is `sudo apt install zlib1g-dev` on Ubuntu and already there on a Mac.

The second command makes up a trading day, follows one order through it and then runs a simple strategy for the whole day. The first half of what it prints:

```
  time       shares ahead    guessed from sizes and trades
  10:15:00          2,120           2,120
  10:15:09          2,080           1,740
  10:15:19          2,080           1,325
  10:15:29          2,040           1,027
  10:15:39          1,540             338
  10:15:44          1,040          filled
  10:15:48            540          filled
  10:15:58            133          filled
  10:16:08              0          filled
  10:16:08         filled

The guess had it filled while 1,040 shares were still ahead of it.
```

And the second half. A guess fills orders while others are really still ahead of them:

```
  place in the queue    fills    with others still ahead    dollars, before fees and rebates
  real                    811                     0%               -82.99
  guess: pessimistic      812                     0%               -86.30
  guess: uniform        1,127                    31%               -70.97
  guess: optimistic     1,038                    41%               -39.91
```

Not every one of those fills came too early. When one large order takes everything at a price, the last in the queue is filled in the same moment as the first, and then the guess was only wrong about the order of things.

The made-up day says nothing about real markets. In it most cancellations come from the back of the queue because it was built that way, after what was [measured on real days](https://github.com/tavelarocque/itchbook/blob/main/docs/src/m4_queue.md). It is there so that you can try things without downloading anything.

## A strategy

A strategy is a loop: run until something happens, look, send.

```python
from itchbook import ORDERS, PRICE, SEC, Sim, sample_day

day = sample_day()
sim = Sim(day, queue="exact", delay=1_000_000)  # one millisecond from looking to arriving
sim.run(until=36_900 * SEC)  # 10:15, in nanoseconds after midnight

bid = sim.buy(sim.bid, 100)  # joins the best bid, at the back
while bid.live and sim.now < 37_200 * SEC:
    sim.run(until=37_200 * SEC, wake=PRICE | ORDERS)  # until a best price or one of our orders changes
    if sim.bid != bid.price:
        bid.cancel()
        sim.run(until=sim.now + sim.delay)  # the cancel needs its millisecond too

print(bid)
print(sim.fills())  # each fill, with the shares that were really still ahead
```

The loop needs the time in its condition. An order that nobody reaches stays there for good, and `run` returns at once when it is `until` already.

## What the guess does to a strategy

This is what the package is for. Write the strategy once and run it with the real place and with guesses:

```python
from itchbook import ORDERS, PRICE, SEC, Sim, sample_day

START, END = 36_000 * SEC, 57_300 * SEC  # 10:00 to 15:55


def maker(sim, limit=300):
    """Bid for 100 shares at the best price and offer 100 at the best price, and hold no more than `limit`."""
    mine = {}
    sim.run(START)
    while sim.now < END:
        for send, price, room in ((sim.buy, sim.bid, limit - sim.position), (sim.sell, sim.ask, limit + sim.position)):
            order = mine.get(send.__name__)
            if order and order.live:  # also while a cancel is on its way, because until then it can be filled
                if order.price != price:
                    order.cancel()
            elif room >= 100 and sim.trading and 0 < sim.bid < sim.ask:
                mine[send.__name__] = send(price, 100)
        sim.run(END, wake=PRICE | ORDERS)


day = sample_day()
for queue in ("exact", "pessimistic", "uniform"):
    sim = Sim(day, queue=queue)
    maker(sim)
    shares = sim.fills()["shares"].sum()
    print(f"{queue:12} {shares:8,} shares {sim.worth():9.2f} dollars {100 * sim.worth() / shares:7.3f} cents a share")
```

```
exact         141,526 shares   -151.77 dollars  -0.107 cents a share
pessimistic   139,140 shares   -165.14 dollars  -0.119 cents a share
uniform       150,024 shares    -87.83 dollars  -0.059 cents a share
```

`"uniform"` says that cancellations fall evenly over the queue, `"pessimistic"` puts them all behind you and `"optimistic"` all in front. The other names are in `itchbook.MODELS`. Two of them, `"calibrated"` and `"drawn"`, need a curve of 20 numbers as `phi=`.

## What there is

| | |
|---|---|
| `sim.bid`, `sim.ask`, `sim.bid_size`, `sim.ask_size`, `sim.trading` | the best prices, what is displayed there, and whether the stock trades |
| `sim.depth("B", 5)`, `sim.size_at("B", price)` | deeper prices, `"B"` for bids and `"S"` for offers |
| `sim.run(until, wake)` | go on, and stop early when something in `wake` changes: `PRICE`, `SIZE`, `ORDERS`, `TRADING`. Returns everything that changed on the way, so ask `sim.run(...) & ORDERS` whether it was one of yours |
| `sim.buy(price, shares)`, `sim.sell(price, shares)` | send an order. One that would trade on arrival is rejected, unless `take=True`: then it trades with what is displayed up to its price, and the rest is cancelled. For a market order, take with a price some cents beyond the best, such as `sim.ask + 10 * TICK` |
| `order.status` | `sent`, `resting`, `filled`, `cancelled`, `rejected` or `halted` |
| `order.ahead`, `order.left`, `order.live`, `order.cancel()` | the shares before it (`None` if it has no place, as before it has arrived), the shares it still wants, whether it can still trade |
| `sim.position`, `sim.cash`, `sim.worth()` | shares held, dollars without them, and dollars with them at the last mid price. Before fees and rebates |
| `sim.fills()` | a numpy table, and pandas takes it as it is: `ts`, `order` (its row in `sim.orders()`), `price`, `shares`, `ahead`, `side` (0 bought, 1 sold), `why` (a place in `itchbook.WHY`) |
| `sim.orders()` | one row for each order. `help(sim.orders)` names the columns |
| `day.quotes()` | every best bid and ask of the day: `ts`, `bid`, `ask`, `trading` |
| `day.mid(ts)` | the mid price after everything that happened at a time. For the one before a fill ask `day.mid(ts - 1)` |

Prices are whole numbers of 1/10,000 dollar, as in the feed: 200800 is $20.08, and one cent is `itchbook.TICK`. Times are nanoseconds after midnight in New York, and 10:00 is `36_000 * SEC`. The usual slips, such as a time in seconds or since 1970, a price in dollars or half a cent, are refused with a sentence that says what is wrong.

## A real day

NASDAQ gives away some [sample days](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/) of its feed. They are large, 3.5 gigabytes for this one, and NASDAQ's terms apply to them.

```bash
curl -O https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/12302019.NASDAQ_ITCH50.gz
python -m itchbook 12302019.NASDAQ_ITCH50.gz AMD
```

```python
from itchbook import Day, read

days = read("12302019.NASDAQ_ITCH50.gz", ["AMD", "INTC", "T"], out="days/20191230")  # a minute at most
amd = days["AMD"]

amd = Day("days/20191230/AMD.ev")  # later, at once
```

A real day starts at about 4:00 and ends at 20:00, and `sim.trading` is true for nearly all of it. Before 9:30 and after 16:00 spreads are wide and queues short, so give a strategy a time to start and one to end.

## What it does not know

- **The market does not notice you.** The day goes on as it did. If your order takes a trade, the order behind you still gets its own, and what you take is there again a moment later. For one order of 100 shares among thousands that is a small error. For a strategy that is always there it is not: the simple maker in the design document traded as much as 12% of all shares of a stock, and 35% of one on one day. In life those would have been missing for others.
- **One exchange.** The feed has NASDAQ's own orders, not those of other exchanges. Hidden orders show only when they trade.
- **No auctions, fees, rebates or odd-lot rules**, and a halt cancels your orders.
- **A fill is a rule.** You are filled when nobody is ahead of you and an order that stood behind you or at a worse price trades, and when a trade empties your whole price. `rule="strict"` leaves the second out. `rule="lock"` replaces it: you are filled when a new order from the other side reaches your price. The [design document](https://github.com/tavelarocque/itchbook/blob/main/docs/src/m12_simulator.md) explains them.

## How it is checked

The package builds the simulator of the [itchbook](https://github.com/tavelarocque/itchbook) project from the same files as the studies there. A second version, written separately and much slower, reads the raw messages and has to agree on every fill of 360 random runs. On two real days its fills are the same as those of an earlier program of the project for 1,022,400 orders. For somebody else's opinion, 55,380 orders were also sent through [hftbacktest](https://github.com/nkaz001/hftbacktest): all but 1,926 ended the same way, and those differ by a known rule.

This is a research tool, and nothing here is advice to trade.

MIT license.
