# itchbook

A backtester that knows where your order really stands in the queue.

On NASDAQ, orders at the same price trade first come, first served. If you bid behind 3,000 shares, those 3,000 have to trade or be cancelled before you get anything. A backtest on ordinary price data sees only how large the queue is, so it has to guess how many of the shares that disappear were in front of you. NASDAQ's TotalView-ITCH feed names every single order, so itchbook does not guess: it keeps every queue order by order and puts yours into it. It can also run with the usual guesses, which shows what they do to your results.

```bash
pip install "git+https://github.com/tavelarocque/itchbook#subdirectory=python"
python -m itchbook
```

Installing compiles a small C++ library, which takes a few seconds. You need Linux or macOS, Python 3.11 or later, a C++20 compiler (GCC 13+, Clang 17+ or Xcode's command line tools 15+) and zlib, which is `sudo apt install zlib1g-dev` on Ubuntu and already there on a Mac.

The second command makes up a trading day and follows one order through it:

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

print(bid.status, sim.position, sim.cash)
print(sim.fills())  # each fill, with the shares that were really still ahead
```

`queue="uniform"` replaces the real place by a guess: cancellations fall evenly over the queue. `"pessimistic"` puts them all behind you and `"optimistic"` all in front. The other names are in `itchbook.MODELS`. Run a strategy with `"exact"` and with a guess, and the difference is what the guess does to it.

| | |
|---|---|
| `sim.bid`, `sim.ask`, `sim.bid_size`, `sim.ask_size` | the best prices and what is displayed there |
| `sim.depth("B", 5)`, `sim.size_at("B", price)` | deeper prices |
| `sim.buy(price, shares)`, `sim.sell(price, shares)` | send an order. One that would trade on arrival is rejected, unless `take=True`: then it trades at once against what is displayed |
| `order.status`, `order.ahead`, `order.left`, `order.cancel()` | one of your orders |
| `sim.position`, `sim.cash` | shares held, and dollars before fees and rebates |
| `sim.fills()`, `sim.orders()`, `day.quotes()` | everything afterwards, as numpy arrays |

Prices are whole numbers of 1/10,000 dollar, as in the feed: 200800 is $20.08, and one cent is `itchbook.TICK`. Times are nanoseconds after midnight in New York.

## A real day

NASDAQ gives away some [sample days](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/) of its feed. They are large, 3.5 gigabytes for this one, and NASDAQ's terms apply to them.

```bash
curl -O https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/12302019.NASDAQ_ITCH50.gz
python -m itchbook 12302019.NASDAQ_ITCH50.gz AMD
```

```python
from itchbook import Day, read

days = read("12302019.NASDAQ_ITCH50.gz", ["AMD", "INTC", "T"], out="days")  # about a minute, for any number of stocks
amd = days["AMD"]

amd = Day("days/AMD.ev")  # later, at once
```

## What it does not know

- **The market does not notice you.** The day goes on as it did. If your order takes a trade, the order behind you still gets its own. For 100 shares among thousands that is a small error, for large orders a big one.
- **One exchange.** The feed has NASDAQ's own orders, not those of other exchanges. Hidden orders show only when they trade.
- **No auctions, fees, rebates or odd-lot rules**, and a halt cancels your orders.
- **A fill is a rule.** You are filled when an order that stood behind you or at a worse price trades, and when a trade empties your whole price. `rule="strict"` leaves the second out, and `rule="lock"` adds a case. The [design document](https://github.com/tavelarocque/itchbook/blob/main/docs/src/m12_simulator.md) explains them.

## How it is checked

The package builds the simulator of the [itchbook](https://github.com/tavelarocque/itchbook) project from the same files as the studies there. A second version, written separately and much slower, reads the raw messages and has to agree on every fill of 360 random runs. On two real days its fills are the same as those of an earlier program of the project for 1,022,400 orders. For somebody else's opinion, 55,380 orders were also sent through [hftbacktest](https://github.com/nkaz001/hftbacktest): all but 1,926 ended the same way, and those differ by a known rule.

This is a research tool, and nothing here is advice to trade.

MIT license.
