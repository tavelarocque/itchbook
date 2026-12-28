# Pre-registration: how much does a guessed place in the queue flatter a backtest?

_Tave La Rocque. FIRST DRAFT of 27 December 2026, not frozen and not registered. `m12/registered_run.py` of section 7 is not written yet. It will be frozen at the tag `m12-prereg-freeze-v1` of https://github.com/tavelarocque/itchbook. The simulator and the first study are described in `docs/src/m12_simulator.md`. Where it differs from this document, this document decides._

## 1. The question

A backtest of a strategy that rests orders in the book has to know how many shares stand ahead of each order. Data with prices and sizes does not say it, so the place is guessed. The textbook guess is the uniform one: when shares leave the queue without a trade, they are taken to have stood anywhere in it with equal chance.

M12 built an exchange that knows the real place, ran the same simple market makers with the real place and with the guess, and compared the profit per share. That was exploratory, on eight NASDAQ days of 2019 and 2020 that had been used before. This study takes two claims from it, fixed here in full, and tests them on thirteen days that nobody in this project has looked at:

- the uniform guess makes a simple market maker look better than it is, by more than 0.02 ticks a share, and
- it flatters a maker that leaves the queue on a signal more than one that stays.

The second is the more useful one. If it holds, a queue model that has been checked with one strategy has not been checked for another, and a comparison of two strategies can come out wrong although both ran on the same data.

## 2. What is already known to the author

**The old results.** With the rules of this document, on the eight old days, in ticks of one cent a share (`m12/results/old_days.tsv`):

| | Number | Checked rules: mean, range of the days | Lock rules: mean, range of the days |
|---|---|---|---|
| 1 | Error of the uniform guess, maker that stays | 0.036, 0.025 to 0.045 | 0.037, 0.026 to 0.045 |
| 2 | The same for the maker that leaves, minus number 1 | 0.033, 0.021 to 0.048 | 0.035, 0.021 to 0.050 |

Both claims hold on each of the eight days under both rules. That is how they were chosen, so it is not evidence.

**Where the claims come from.** The first study used eight stocks and then 160. There the error was 0.033 and 0.031 for the maker that stays, and 0.063 and 0.055 for the one that leaves. Two things changed since.

- *The stocks are picked by a rule, on each day by itself.* The eight stocks were chosen because their spread was nearly always one tick in 2019. Prices have changed since, and which stocks trade at one tick on the new days is not known here. The rule of section 3 was fixed from the number of stocks that it finds, before any profit with it was seen. It finds between 254 and 315 stocks a day, and fewer than half of them were among the 160.
- *The bound of claim 1 was set after the old results.* The first version of this draft said "more than 0.01". The old days would confirm that almost whatever happens, so it was raised to 0.02, the size that M9 fixed as the one that matters and M11 uses too. The bound of claim 2 has been zero from the start.

**How sure is the outcome?** Fairly sure, if the market still works as in 2019 (section 6). So the use of this study is not suspense. It is to find out whether a result of old, much-used days survives six years and a new choice of stocks, with everything written down first.

**The test days.** No price, trade or outcome from them has been read by this project. Everything that section 2 of `docs/src/m11_registration.md` says about these days holds here too: six of the files were downloaded and hashed in October 2026 without being analysed, and none of the thirteen days belongs to this study alone. Five are M6's, all are shared with M11, and eight are also promised to a study of order flow and volatility (https://osf.io/z4t7x). No study reads another's results before its own run. M6's text calls every other analysis of its five days exploratory. That sentence was written to keep out ideas that come after the data are open, and this document is registered before any of the files is downloaded. A reader who prefers the stricter reading can leave those five days out, because the values of all days are printed.

**Others have used some of the days.** Two papers were read before this plan, and nothing in it was chosen from them. *Online Queue-Position Estimation from Level-2 Order Books Using Level-3 Supervision* (arXiv 2612.36065, 22 December 2026) measures how wrong such guesses are about the *place*, on 71 US stocks and thirty trading days of March to June 2026. Those may include the three days of 2026 used here. It finds the uniform guess worse than the pessimistic one. It does not measure profit, and says that this would need simulated orders that stay in the book, which is what is done here. *Adverse Selection and Fill Timing in Limit Orders* (arXiv 2612.12087) uses NASDAQ orders of October to December 2025, so also the eight December days, and is not about guessed places.

## 3. Data and stocks

NASDAQ TotalView-ITCH 5.0, the same thirteen full-day files as in M11, in the same five runs of days:

| Run | Days |
|---|---|
| July 2021 | Tuesday 13 |
| August 2021 | Friday 13 |
| December 2025 | Monday 8 to Friday 12, and Tuesday 16 to Thursday 18 |
| May 2026 | Friday 15 and Monday 18 |
| June 2026 | Friday 12 |

The check of each file and the rules for dropping a day are those of section 3 of M6's registration, and they are run by M6 and M11. This study reads the whole files, not the cuts of twenty stocks.

**The stocks of a day** are all companies that meet five conditions on that day. `m12/itch_ticks.cpp` measures them between 10:00 and 15:55, and it knows nothing of any simulated order:

1. listed on NASDAQ or the NYSE (market category Q, G, S or N), and not marked as an exchange-traded product;
2. trading with a valid quote for at least 20,000 of the 21,300 seconds;
3. a spread of one cent for at least 90% of that time;
4. an average mid price of at least 5 dollars;
5. at least 100,000 displayed shares executed on NASDAQ.

These are the stocks in which a queue matters. In a stock with a wide spread there is little queue to be wrong about.

**One cent is still the tick.** In 2024 the SEC decided on half-cent ticks for exactly such stocks. The start was put off first [to November 2026](https://www.sec.gov/files/rules/exorders/2025/34-104172.pdf) and then [to November 2027](https://www.federalregister.gov/documents/2026/12/23/2026-26206/the-trade-through-rule-and-locked-and-crossed-markets-provisions-of-regulation-nms), so on all thirteen days the tick is one cent.

## 4. The two makers

Both run in the simulator of M12, once with the real place and once with the uniform guess. Orders arrive one millisecond after they are sent and never change the real book.

- **stay** keeps one order of 100 shares at the best bid and one at the best ask, from 10:00 to 15:55. When the best price moves, it cancels and joins the new best at the back. It sends nothing on a side where a fill could take its position beyond 1,000 shares.
- **leave** does the same. It also cancels an order when imbalance turns against it, and joins again when the book is back on its side. Imbalance is (shares on its own side - shares on the other) / (both) at the best prices. "Against" is below -0.5, and "back" is above zero.

**m** is the profit per filled share in ticks: the mid one second after the fill compared with the price paid, in the order's favour, plus the rebate. The rebate is the same with the real place and with the guess, so it drops out of both claims.

**The error of the guess** is m with the uniform guess minus m with the real place, for the same maker, stock and day.

**Fills** are decided by M12's rules. The *checked* rules are primary: a print fills an order that has nobody ahead, and a trade that takes the whole level fills everything there. Under the *lock* rules a new order from the other side that would have met ours counts instead of the swept level. A claim has to hold under both.

A stock counts on a day if both makers fill at least 1,000 shares with the real place and with the guess, under both rules. A day needs 30 such stocks, otherwise it has no number.

## 5. The claims

1. **For the maker that stays, the error of the uniform guess is above 0.02 ticks a share.**
2. **The error is larger for the maker that leaves than for the one that stays.**

Claim 2 has a second meaning. The error of leave minus the error of stay is the same number as the cost of leaving that the guess hides. On the old days leaving costs 0.049 ticks a share with the real place, and the guess shows only 0.016 of it.

**What the claims do not need.** In the ten made-up markets of M11, where nobody knows anything, the error for the maker that stays lies between -0.004 and 0.016, and the difference between the makers between -0.002 and 0.026. The largest values belong to a market in which orders are mostly withdrawn from the back of the queue. That fits the likely reason: a real order moves up more slowly than the guess believes, because those who leave tend to stand behind it. So "confirmed" would say that the guess is too kind in the real market, and by how much. It would not say that anybody knows where the price goes.

## 6. The test

It is the test of M11, with its reasons in section 7 of `docs/src/m11_registration.md`. Stocks count equally within a day, days count equally within a run, and each run counts once, because neighbouring days are alike. For each claim, t is the distance of the mean of the runs from the bound divided by the standard error over the runs, and p is the one-sided probability of a larger t with one degree of freedom less than there are runs. Each claim has a p for each set of fill rules. The larger one goes through Holm's procedure at 5% over the two claims.

| Verdict | When |
|---|---|
| **Confirmed** | Holm passes the larger p |
| **Depends on the disputed fills** | it does not, but Holm on the checked rules alone passes the claim |
| **Not shown** | neither |
| **No test** | fewer than four runs have a day with a number. It still counts as one of the two for Holm |

"Not shown" does not mean that the claim is false. The values of all days and a 95% interval over the runs are printed either way.

**Power** (`m12/power.py`). If run means are normal, with the means and covariances of the eight old days and a correlation of 0.5 between the days of a run, the claims are confirmed this often:

| | Claim 1 | Claim 2 | Both |
|---|---:|---:|---:|
| Five runs, days like the old ones | 99.9% | 100% | 99.9% |
| Four runs | 98.8% | 99.8% | 98.8% |
| Days that vary twice as much | 77% | 90% | 77% |
| Only half as far from the bounds as on the old days | 76% | 90% | 76% |
| Exactly on the bounds, so both just not true | 2.2% | 2.4% | 1.0% |

So if a claim is not confirmed, the market has probably changed, and that would be news.

**Reported and not tested**, for the same days and stocks:

- the error of the maker that leaves, by itself, and both errors in the fifth of the stocks with the shortest and with the longest queues (old days: 0.014 and 0.079 for the one that stays, 0.028 and 0.148 for the one that leaves);
- the errors of the pessimistic guess (-0.040 and -0.038) and of hftbacktest's power3 (-0.004 and 0.013);
- how often the real m lies between the pessimistic and the uniform guess (96% and 92% of the stocks);
- how many more shares the uniform guess fills (4.5% and 12.1%), and how many of them too early (23% and 40%);
- what leaving costs with the real place (-0.049), and the part of it that is the lost place (-0.037).

## 7. Procedure

1. The code and this document are committed and tagged, and this document is registered with the commit's hash, **before any of the thirteen files is downloaded** (for six of them, downloaded again). M6 and M11 are registered first or on the same day, and nothing is fetched for any of the three until all of them are.
2. M6 and M11 fetch and check the files, and their manifests with the hash of every file are committed.
3. `m12/registered_run.py` takes the code out of the registered commit, compares every file with its hash, writes down the commit, the tools and the hashes, and refuses to go on until that record is pushed.
4. It then picks the stocks of each day, runs the makers, and works out the claims. `m12/ref/confirmref.py`, a second program that shares no code with the first, picks the stocks and computes every number again. No result is shown until both agree.
5. The output is committed unedited.

If a bug is found after the run, the first results stay, and the repaired ones are written beside them with the reason. No parameter, rule or claim changes after a test file is opened. Every other M12 number on these days is exploratory.

## 8. What this study cannot show

- **How others would have reacted.** The simulated orders take nothing away from anybody. The real place means a real queue in a market that did not notice us.
- **That the fills are right.** Which prints fill a resting order rests on rules. The two sets used here differ in the cases that were in doubt, and M6 tested the most doubtful one on real orders.
- **Anything about good strategies.** Both makers lose money per share on the old days. They are simple on purpose, because everybody can check them. A better strategy will have an error of another size, and that is the point of claim 2.
- **Dollars.** The claims are about the profit per share one second after the fill. The dollars of a day are mostly a bet on the position.
- **Other markets.** Stocks with a wide spread, half-cent ticks, futures and crypto are not covered.
- **That the uniform guess is the worst or the best.** Other guesses are only reported.

## Appendix: exact rules

The makers, the exchange and the guesses are those of `m12/maker.py`, `m12/exchange.hpp` and `m12/itchsim.py` at the registered commit, described in `docs/src/m12_simulator.md`. A second exchange and second makers agree with them on every fill (`m12/ref`).

**The spread of a day.** Time counts while the stock is in the state "trading", both sides have a price, and the ask is above the bid. The state and the prices hold from one message to the next. The average mid is weighted by time. Executed shares are those of messages of type E.

**Unscored fills.** A fill without a valid quote one second later is left out of m and still counts among the 1,000 shares.

**Fifths.** The stocks that count on a day are ordered by the average number of shares ahead of the staying maker's orders when they join, with the real place, and by name if two are equal. A fifth has a fifth of their number, rounded down.

**Between.** The real m lies between two others if it is not below both and not above both.

**Too few shares in a run that is only reported** (below 1,000) leaves the stock out of that number and out of no other.
