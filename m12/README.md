# m12: a backtester with the real place in the queue

`itchsim.py` replays a NASDAQ day and lets a strategy's orders stand in the real queues. The design, the checks and the study are in [docs/src/m12_simulator.md](../docs/src/m12_simulator.md).

```bash
cmake -S m12 -B build/m12 -G Ninja -DCMAKE_BUILD_TYPE=Release && cmake --build build/m12

# one day once: 24 bytes for every message that matters, one file per stock
build/m12/itch-events --symbols AMD,T --out events/20191230 12302019.NASDAQ_ITCH50.gz

uv run --group analysis python m12/example.py events/20191230/AMD.ev
```

A strategy is a loop: run until something happens, look, send.

```python
from itchsim import Day, Sim, SEC, PRICE, ORDERS

sim = Sim(Day("events/20191230/AMD.ev"), queue="exact", rule="checked", delay=1_000_000)
sim.run(until=36_000 * SEC)  # 10:00
bid = sim.buy(sim.bid, 100)  # joins the best bid one millisecond later, at the back
while bid.live and sim.now < 36_060 * SEC:
    sim.run(until=36_060 * SEC, wake=PRICE | ORDERS)
    if sim.bid != bid.price:
        bid.cancel()
        break
print(bid.status, bid.ahead, sim.position, sim.cash)
```

`queue="uniform"` (or any other of M4's seven simple models) replaces the real place by that model's guess, as a backtest on price-level data has to. Two need a fitted curve (`phi`, 20 numbers): `"calibrated"`, and `"drawn"`, which throws a coin at every withdrawal. `fit.py` makes the curve.

If you only have price-level data: `"power3"`, which needs no fit, came closest over the 160 stocks of the study, for the profit per share. To see how much the place matters, run the backtest with the pessimistic and with the uniform guess too. For all 160 stocks of the study, all with a one-tick spread, the average profit per share one second after the fill lay between the two. That does not hold for the dollars of a day, for wider spreads or for the difference between two strategies.

| File | What it is |
|---|---|
| `events.hpp`, `itch_events.cpp` | one stock's day as a flat file |
| `exchange.hpp`, `api.cpp` | the exchange, and its C interface |
| `itchsim.py` | the same from Python |
| `maker.py`, `study.py`, `analyse.py` | the study |
| `wide.py` | the same makers on 160 stocks, by length of the queue |
| `fit.py` | the curve for a better guess, from the makers' own orders |
| `sensitivity.py` | the main numbers with other marks, delays and signals |
| `parts.py` | what is inside "the signal" and "the lost place" |
| `when.py` | at which moments the guess is wrong |
| `chance.py` | the makers in M11's made-up markets |
| `itch_ticks.cpp`, `confirm_runs.py`, `confirm.py`, `power.py` | the plan to confirm two claims on new days ([draft](../docs/src/m12_registration.md)): which stocks, the runs, the claims, and how often they would pass |
| `registered_run.py`, `test_registered_run.py` | the registered run, and what it refuses |
| `report.py` | the page with the results, whose words and order were fixed before there were any |
| `test_confirm.py`, `planted_confirm.py` | checks of the plan's code, and wrong lines that they must notice |
| `ref/confirmref.py`, `ref/ticksref.py` | the claims, the choice of stocks and the spreads worked out a second time |
| `ref/runsref.py` | a sample of the runs behind the claims again, on the slow exchange and from the raw messages |
| `ref/exchref.py` | a slow second exchange on the raw messages, under a random strategy |
| `ref/makerref.py` | the study's makers and results, written again on the slow exchange |
| `ref/against_m8.py` | the same fills as M8 at the back of the queue |
| `ref/against_hftbacktest.py` | the same orders through hftbacktest |
| `test_sim.py`, `planted_bugs.py` | days worked out on paper, and wrong lines that the checks must notice |
