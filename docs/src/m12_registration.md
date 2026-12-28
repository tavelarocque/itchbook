# Pre-registration: how much does a guessed place in the queue flatter a backtest?

_Tave La Rocque. THIRD DRAFT of 28 December 2026, after two outside reviews and a check of the answers, not frozen and not registered. It will be frozen at the tag `m12-prereg-freeze-v1` of https://github.com/tavelarocque/itchbook. Commit: COMMIT_HASH. A commit cannot contain its own hash, so the hash is filled in only in the PDF that is registered. The simulator and the first study are described in `docs/src/m12_simulator.md`. Where it differs from this document, this document decides._

## 1. The question

A backtest of a strategy that rests orders in the book has to know how many shares stand ahead of each order. Data with prices and sizes does not say it, so the place is guessed. The textbook guess is the uniform one: when shares leave the queue without a trade, they are taken to have stood anywhere in it with equal chance.

M12 built an exchange that knows the real place, ran the same simple market makers with the real place and with the guess, and compared the profit per share. That was exploratory, on eight NASDAQ days of 2019 and 2020 that had been used before. This study takes two claims from it, fixed here in full, and tests them on thirteen days that nobody in this project has looked at:

- the uniform guess makes a simple market maker look better than it is, by more than 0.02 ticks a share, and
- it flatters each share of a maker that leaves the queue on a signal more than a share of one that stays, by more than 0.02 ticks.

The second is the more useful one. If it holds, a queue model that has been checked with one strategy has not been checked for another, and a comparison of two strategies can come out wrong although both ran on the same data.

Both claims are about the profit **per filled share**. That matters for the second. In ticks earned over a whole day the guess flatters the maker that *stays* more, because it fills more than three times as many shares. On the old days that is so on each of the eight.

## 2. What is already known to the author

**The old results.** With the rules of this document, on the eight old days, in ticks of one cent a share (`m12/results/old_days.tsv`):

| | Number | Checked rules: mean, range of the days | Lock rules: mean, range of the days |
|---|---|---|---|
| 1 | Error of the uniform guess, maker that stays | 0.036, 0.025 to 0.045 | 0.037, 0.026 to 0.045 |
| 2 | The same for the maker that leaves, minus number 1 | 0.033, 0.020 to 0.048 | 0.035, 0.021 to 0.050 |

Both claims hold on each of the eight days under both rules, claim 2 on the lowest day only just (0.0203 under the checked rules). That is how they were chosen, so it is not evidence.

**How much hangs on the choices.** Per filled share the sign never changes. The size does, and it can come close to the bound, most of all for claim 2. In ticks a day, the last row, the second number changes its sign too. The same eight days, checked rules, with other choices than the ones registered here:

| | Error, stay | Leave minus stay |
|---|---:|---:|
| As registered: the average stock, one second after the fill | 0.036 | 0.033 |
| The middle stock of the day | 0.026 | 0.022 |
| All filled shares in one heap | 0.028 | 0.021 |
| Five seconds after the fill | 0.032 | 0.031 |
| Thirty seconds after the fill | 0.027 | 0.028 |
| The fifth of the stocks with the shortest queues | 0.014 | 0.014 |
| The fifth with the longest queues | 0.079 | 0.069 |
| Ticks earned over the day, not per share | 1,508 | -843 |

So claim 1 is mostly a statement about long queues, and a quarter of it is gone when the fill is marked after thirty seconds. The average leans on cheap stocks with very long queues, and the middle stock is nearer to the bound. For claim 2 it is almost on it (0.022), and so is the heap (0.021). The first study saw the same: over its 160 stocks the errors were 0.031 and 0.055 if every stock counts the same, and 0.022 and 0.036 if every share does. All these numbers will be worked out for the new days too, beside the claims.

**Where the claims come from.** The first study used eight stocks and then 160. There the error was 0.033 and 0.031 for the maker that stays, and 0.063 and 0.055 for the one that leaves. Two things changed since.

- *The stocks are picked by a rule, on each day by itself.* The eight stocks were chosen because their spread was nearly always one tick in 2019. Prices have changed since, and which stocks trade at one tick on the new days is not known here. The three main limits of the rule in section 3 (one cent for 90% of the time, 5 dollars, 100,000 shares) are those of the 160 stocks, whose results had been seen. New are the choice day by day, the 20,000 seconds and the kinds of securities. The first two were fixed from the number of stocks that the rule finds. The kinds came out of the review (section 3), and on the old days they move neither mean behind the claims by more than 0.0001, and no single day by more than 0.0003. It finds between 253 and 314 stocks a day, and at most half of them were among the 160. For the others alone the two numbers are about as large (0.035 and 0.032).
- *Both bounds were set after the old results.* The author's first version of claim 1 said "more than 0.01". The old days would confirm that almost whatever happens, so it was raised to 0.02, the size that M9 fixed as the one that matters and M11 uses too. Claim 2 had a bound of zero until a first outside review said that the same argument holds for it. Then it had half of the other bound, and a second review found no good reason for the half. Now both have the same one. The drafts in the repository show the changes to claim 2. The change to claim 1 was made before the first draft was saved, so nobody can check it.

**How sure is the outcome?** For claim 1 fairly sure, if the market still works as in 2019 (99%, section 6). For claim 2 less so: 85%, and 36% if the days vary twice as much. So the use of this study is not suspense. It is to find out whether a result of old, much-used days survives six years and a new choice of stocks, with everything written down first. The two claims are also not two independent pieces of evidence. Over the old days their numbers move together (a correlation of 0.75), and a stock with a large error for one maker has a large one for the other.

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

**The stocks of a day** are all securities that meet six conditions on that day. `m12/itch_ticks.cpp` measures them between 10:00 and 15:55, and it knows nothing of any simulated order:

1. listed on NASDAQ or the NYSE (market category Q, G, S or N);
2. shares of a company, by the day's own directory: common stock, ordinary shares, ADS, shares of beneficial interest or limited partnerships (class C, O, A, S or L), marked as real (authenticity P) and as no exchange-traded product (flag N);
3. trading with a valid quote for at least 20,000 of the 21,300 seconds;
4. a spread of one cent for at least 90% of that time;
5. an average mid price of at least 5 dollars;
6. at least 100,000 displayed shares executed on NASDAQ.

These are the stocks in which a queue matters. In a stock with a wide spread there is little queue to be wrong about.

The second condition came out of the review. The first draft asked only for the flag, and on the old days it let in an exchange-traded note on four days and NASDAQ's test symbol ZVZZT on one. Units, warrants, preferred shares and notes are out by class now. The shares of blank-cheque companies stay in, because nothing in the data tells them from others. There were many of them in 2021, and most trade near ten dollars. Both numbers behind the claims are therefore also reported without the stocks whose average mid lies between 9.50 and 10.50 dollars.

**One cent is still the tick.** In 2024 the SEC decided on half-cent ticks for exactly such stocks. The start was put off first [to November 2026](https://www.sec.gov/files/rules/exorders/2025/34-104172.pdf) and then [to November 2027](https://www.federalregister.gov/documents/2026/12/23/2026-26206/the-trade-through-rule-and-locked-and-crossed-markets-provisions-of-regulation-nms), so on all thirteen days the tick is one cent.

## 4. The two makers

Both run in the simulator of M12, once with the real place and once with the uniform guess. Orders arrive one millisecond after they are sent and never change the real book.

- **stay** keeps one order of 100 shares at the best bid and one at the best ask, from 10:00 to 15:55. When the best price moves, it cancels and joins the new best at the back. It sends nothing on a side where a fill could take its position beyond 1,000 shares, and takes an order back when that becomes so.
- **leave** cancels for the same reasons, and also when imbalance turns against its order. It joins only when the book is on its side. That holds every time it wants to join: at the start, after a fill, after a move of the price and after it has left. Imbalance is (shares on its own side - shares on the other) / (both) at the best prices. "Against" is below -0.5, and "on its side" is above zero.

**m** is the profit per filled share in ticks, with every share of the stock's day counted alike: the mid one second after the fill compared with the price paid, in the order's favour, plus the rebate. The rebate is the same with the real place and with the guess, so it drops out of both claims.

**The error of the guess** is m with the uniform guess minus m with the real place, for the same maker, stock and day.

**Fills** are decided by M12's rules. The *checked* rules are primary: a print fills an order that has nobody ahead, and a trade that takes the whole level fills everything there. Under the *lock* rules a new order from the other side that would have met ours counts instead of the swept level. A claim has to hold under both.

A stock counts on a day if both makers fill at least 1,000 shares with the real place and with the guess, under both rules. A day needs 30 such stocks, otherwise it has no number.

## 5. The claims

1. **For the maker that stays, the error of the uniform guess is above 0.02 ticks a share.**
2. **Per filled share, the error for the maker that leaves is larger than the error for the one that stays, by more than 0.02 ticks.**

Both claims have the bound that M9 and M11 use for a size that matters. For the second it is a demanding one. The old mean is 0.033 and the middle stock 0.022, so a true effect can miss it. A bound of 0.01 would be passed 99.6% of the time instead of 85% if the new days are like the old ones, but there would be no reason for it except that.

Claim 2 has a second meaning. The error of leave minus the error of stay is the same number as the cost of leaving that the guess hides. On the old days leaving costs 0.049 ticks a share with the real place, and the guess shows only 0.016 of it.

**What the claims do not need.** In the ten made-up markets of M11, where nobody knows anything, the error for the maker that stays lies between -0.004 and 0.016, and the difference between the makers between -0.002 and 0.026. The largest values belong to a market in which orders are mostly withdrawn from the back of the queue. That market lies above the bound of claim 2, and one in which some trades move the price lies about on it (0.020). So claim 2 speaks about queues and about who leaves them, and not about knowledge. The first of the two markets fits the likely reason for the error: a real order moves up more slowly than the guess believes, because those who leave tend to stand behind it. So "confirmed" would say that the guess is too kind in the real market, and by how much. It would not say that anybody knows where the price goes.

## 6. The test

It is the test of M11, with its reasons in section 7 of `docs/src/m11_registration.md`. Stocks count equally within a day, days count equally within a run, and each run counts once, because neighbouring days are alike. For each claim, t is the distance of the mean of the runs from the bound divided by the standard error over the runs, and p is the one-sided probability of a larger t with one degree of freedom less than there are runs. Each claim has a p for each set of fill rules. The larger one goes through Holm's procedure at 5% over the two claims.

| Verdict | When |
|---|---|
| **Confirmed** | Holm passes the larger p |
| **Depends on the disputed fills** | it does not, but Holm on the checked rules alone passes the claim |
| **Not shown** | neither |
| **No test** | fewer than four runs have a day with a number. It still counts as one of the two for Holm |

A day on which the rule finds no stock, or fewer than 30 that count, has no number. If M6's check of the files leaves fewer than four runs of days, nothing is run at all, and the verdict of both claims is "no test".

"Not shown" does not mean that the claim is false. The values of all days are printed either way, and with four runs or more a 95% interval over the runs.

**Power** (`m12/power.py`). If run means are normal, with the means and covariances of the eight old days and a correlation of 0.5 between the days of a run, the claims are confirmed this often:

| | Claim 1 | Claim 2 | Both |
|---|---:|---:|---:|
| Five runs, days like the old ones | 98.9% | 84.8% | 84.8% |
| Four runs | 94.0% | 73.1% | 73.1% |
| Days that vary twice as much | 62.7% | 35.9% | 35.4% |
| Only half as far from the bounds as on the old days | 62.8% | 36.1% | 35.4% |
| Exactly on the bounds, so both just not true | 2.4% | 2.6% | 1.2% |
| The same, with half of the variance common to the runs of a year | 4.6% | 4.9% | 2.5% |
| Four runs, and days that vary twice as much | 47.8% | 27.5% | 26.3% |
| Half as far, and days that vary twice as much | 21.3% | 12.3% | 10.4% |

Claim 1 is confirmed a little less often than with a smaller bound for claim 2, because Holm lets a claim pass at 5% only after the other one has passed at 2.5%. The last two rows are the price of being wrong about how much the days differ from each other. Six years lie between the old days and most of the new ones, so they are not far-fetched. If a claim is not confirmed, the reason can be a changed market. It can also be shorter queues, higher prices or another mix of stocks, with a guess that is as good or as bad as before: over the old stock-days the error grows by 0.017 ticks each time the queue doubles, so with all queues half as long claim 1 would sit at about its bound. The average length of the queue is reported beside the claims for this reason. If the mean of a claim is above its bound and the middle stock is not, the page with the results says that the claim is about the average and not about a typical stock.

**Reported and not tested**, for the same days and stocks:

- every row of the second table in section 2, and the part of the stocks in which the error and the difference are above zero (old days: 97% and 84%);
- both numbers behind the claims without the stocks between 9.50 and 10.50 dollars (0.036 and 0.032);
- both claims without M6's five days, for a reader who takes M6's sentence about them literally (section 2). Four runs of days are left then;
- the error of the maker that leaves, by itself (0.069), and in the fifths of the stocks with the shortest and the longest queues (0.028 and 0.148);
- the average number of shares ahead of the staying maker when it joins (4,108);
- the errors of the pessimistic guess (-0.040 and -0.038) and of hftbacktest's power3 (-0.004 and 0.013);
- how often the real m lies between the pessimistic and the uniform guess (96% and 92% of the stocks);
- how many more shares the uniform guess fills (4.5% and 12.1%), and how many of them too early (23% and 40%);
- what leaving costs with the real place (-0.049) and with the guess (-0.016), and the part of the real cost that is the lost place (-0.037).

The table of all stocks with their class, spread, price and volume is published for every day.

## 7. Procedure

1. The code and this document are committed and tagged, and this document is registered with the commit's hash, **before any of the thirteen files is downloaded** (for six of them, downloaded again). M6 and M11 are registered first or on the same day, and nothing is fetched for any of the three until all of them are.
2. M6 and M11 fetch and check the files, and their manifests with the hash of every file are committed.
3. `m12/registered_run.py` takes the code out of the registered commit, compares every file with its hash, writes down the commit, the tools and the hashes, and refuses to go on until that record is pushed.
4. It then picks the stocks of each day, runs the makers, and works out the claims. Three programs look again (below), and no result is shown until all of them agree. If one does not, only its name and the number of differences are shown. The differences could give the results away, so they are written to a file, and its hash is shown.
5. The output is committed unedited. `m12/report.py` turns it into the page with the results. The order of that page, its tables and the sentence for each verdict are part of the registered code, and the run makes the page with the code that it took out of the commit.

**The three second looks:**

- `m12/ref/ticksref.py` measures the spreads of the picked stocks with the simulator's own book;
- `m12/ref/runsref.py` takes five stocks of each day, the first ones by the SHA-256 of the day and the name, and makes all fourteen runs of each again, from the raw messages, with makers and an exchange that were written a second time and count the queue by keeping it as a list. A guessed place is a fraction, and when exactly half a share gets past it, the last digit of a sum decides. The two versions may decide such a tie differently, if that alone explains every difference in the run. A tie is anything within a millionth of half a share, one or two of a run may be turned, and at most 100 choices are tried. On the 160 old stock-days that the review ran, a tie had to be turned in 11 runs, and one was always enough. If more are needed, the run counts as a disagreement. The sample finds mistakes that touch many stocks. A mistake in one of a hundred stocks would be missed about half of the time. The same author wrote both versions, so they can share a wrong idea of how the exchange works, and no sample shows that;
- `m12/ref/confirmref.py` picks the stocks again and computes every number again from the table of runs. It shares no code with the first program, but it does read the same table. That is why the second check is there.

**If a bug is found after the run,** the first results stay. The reason is written into `again.txt` and committed, the bug is fixed in a new commit, `start --repair 1` and `run --repair 1` use that commit, and the new results are written beside the first. **If there are no first results,** because a second version does not agree, a file cannot be read, or the compiler or a list of days has changed since the start, the same path is used, with the registered code if nothing is wrong with it. Every repair needs the record of the first start on the server, made with the registered commit. It says in its own record and above its results that it is a second start, and whether it uses the registered code. When two versions disagree, there is no result until one of them is repaired. The one that is shown to depart from this text is the wrong one, and the first program is taken to be right as long as nobody has shown that.

**If the registered code cannot even start,** the reason and the new code are committed and pushed before anything is run, and nothing that comes out is called registered.

**Changes.** No parameter, rule or claim changes after a test file is opened. Every other M12 number on these days is exploratory.

**What no program can stop.** Somebody can delete files, move the tag before the lists of the days are committed, change such a list in a second commit, read the working folder of a run that broke off, or use a second copy of the repository. The record of the start names the commit, every file that is used with its hash, the days that were dropped, and how often the lists were changed. It is on a server that is not the author's before the run, so that others could see it.

## 8. What this study cannot show

- **How others would have reacted.** The simulated orders take nothing away from anybody. The real place means a real queue in a market that did not notice us.
- **That the fills are right.** Which prints fill a resting order rests on rules. The two sets used here differ in the cases that were in doubt, and M6 tested the most doubtful one on real orders.
- **Anything about good strategies.** Both makers lose money per share on the old days. They are simple on purpose, because everybody can check them. A better strategy will have an error of another size, and that is the point of claim 2.
- **Dollars.** The claims are about the profit per share one second after the fill. The dollars of a day are mostly a bet on the position.
- **Other markets.** Stocks with a wide spread, half-cent ticks, futures and crypto are not covered.
- **That the uniform guess is the worst or the best.** Other guesses are only reported.

## Appendix: exact rules

The makers, the exchange and the guesses are those of `m12/maker.py`, `m12/exchange.hpp` and `m12/itchsim.py` at the registered commit, described in `docs/src/m12_simulator.md`. A second exchange and second makers agree with them on every fill (`m12/ref`).

**The spread of a day.** A file without its end-of-messages event is refused. Time counts while the stock is in the state "trading", both sides have a price, and the ask is above the bid. The state and the prices hold from one message to the next. The average mid is weighted by time. Executed shares are those of messages of type E.

**Unscored fills.** A fill without a valid quote one second later is left out of m and still counts among the 1,000 shares.

**The heap.** All shares of a day that a maker filled in the stocks that count are put together, once with the guess and once with the real place, and the two profits per share are subtracted.

**Fifths.** The stocks that count on a day are ordered by the average number of shares ahead of the staying maker's orders when they join, with the real place, and by name if two are equal. A fifth has a fifth of their number, rounded down.

**Between.** The real m lies between two others if it is not below both and not above both.

**Too few shares in a run that is only reported** (below 1,000) leaves the stock out of that number and out of no other.
