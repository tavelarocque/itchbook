#!/usr/bin/env python3
# ruff: noqa: E501
"""Plant bugs in M12's code, one at a time, and check that a test notices each.

planted_bugs.py [--only WORD] [--jobs N]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# (file, name, text to find exactly once, replacement)
BUGS = [
    ("exchange.hpp", "orders arrive at once", "x.arrives = s_.now + o_.delay;", "x.arrives = s_.now;"),
    ("exchange.hpp", "cancels arrive at once", "way_.push_back({s_.now + o_.delay, id, What::cancel});", "way_.push_back({s_.now, id, What::cancel});"),
    ("exchange.hpp", "our order comes before a message of the same moment", "ev_[next_].ts() <= t) {", "ev_[next_].ts() <= t && (way_.empty() || ev_[next_].ts() < t)) {"),
    ("exchange.hpp", "a step runs past its end", "if (t > until ||", "if (t > until + 1'000'000'000 ||"),
    ("exchange.hpp", "the strategy is not woken", "if ((all & wake) != 0) {", "if ((all & wake) == wake && wake != 0) {"),
    ("exchange.hpp", "an order joins at the front", "x.ahead = x.ahead0 = size_at(x.side, x.price);", "x.ahead = x.ahead0 = 0;"),
    ("exchange.hpp", "the queue of the other side is ahead", "x.ahead = x.ahead0 = size_at(x.side, x.price);", "x.ahead = x.ahead0 = size_at(x.side ^ 1U, x.price);"),
    ("exchange.hpp", "the last real order counts as behind", "x.behind = came_;", "x.behind = came_ - 1;"),
    ("exchange.hpp", "a replaced order keeps its place", "came_ = id + 1;", "came_ = std::max(came_, id);"),
    ("exchange.hpp", "orders that would trade are taken in", "|| (meets && x.take == 0)", "|| (meets && x.take == 2)"),
    ("exchange.hpp", "an order at the other side's price does not meet it", "!better(x.side, price_of(opposite.begin()->first), x.price);", "better(x.side, x.price, price_of(opposite.begin()->first));"),
    ("exchange.hpp", "orders rest during a halt", "if (s_.trading == 0 || (meets", "if ((meets"),
    ("exchange.hpp", "a halt leaves orders alone", "if (s_.trading == 0) {", "if (s_.trading == 7) {"),
    ("exchange.hpp", "taking ignores the size shown", "std::min<std::int64_t>(size, x.left)", "std::max<std::int64_t>(size, x.left)"),
    ("exchange.hpp", "taking pays its own limit", "fill(id, price_of(k), static_cast", "fill(id, x.price, static_cast"),
    ("exchange.hpp", "taking goes through its limit", "if (x.left == 0 || better(x.side, price_of(k), x.price)) {", "if (x.left == 0) {"),
    ("exchange.hpp", "what is left of a taking order stays open", "      if (x.left > 0) {\n        end(x, Status::cancelled);\n      }\n", ""),
    ("exchange.hpp", "of two orders at a price the younger is first", "return better(x.side, x.price, orders_[k].price); });", "return !better(x.side, orders_[k].price, x.price); });"),
    ("exchange.hpp", "the worse price is served first", "return better(x.side, x.price, orders_[k].price); });", "return better(x.side, orders_[k].price, x.price); });"),
    ("exchange.hpp", "one trade fills everybody", "return static_cast<std::uint32_t>(std::max<std::int64_t>(0, n - taken));", "return static_cast<std::uint32_t>(std::max<std::int64_t>(0, n - 0 * taken));"),
    ("exchange.hpp", "sells are bought", "const std::int64_t sign = x.side == 0 ? 1 : -1;", "const std::int64_t sign = 1;"),
    ("exchange.hpp", "cash moves the wrong way", "s_.cash -= sign", "s_.cash += sign"),
    ("exchange.hpp", "a paused order trades", "x.paused != 0 ? 0 : std::min(n, x.left)", "std::min(n, x.left)"),
    ("exchange.hpp", "a pause cannot be ended", "w.what == What::pause ? 1 : 0", "1"),
    ("exchange.hpp", "somebody ahead does not matter", "o_.queue < 0 ? x.ahead == 0 : x.guess < 0.5", "o_.queue < 0 ? true : x.guess < 0.5"),
    ("exchange.hpp", "the exact place decides for the guesses too", "o_.queue < 0 ? x.ahead == 0 : x.guess < 0.5", "x.ahead == 0"),
    ("exchange.hpp", "a guess below one share counts as nobody", "x.guess < 0.5;", "x.guess < 1.5;"),
    ("exchange.hpp", "trades of orders ahead do not count", "      if (id < x.behind) {\n        x.ahead -= n;\n      } else if", "      if (id < x.behind) {\n        x.ahead -= n / 2;\n      } else if"),
    ("exchange.hpp", "an order behind us trades and we do not", "        reach = n;\n", "        reach = 0;\n"),
    ("exchange.hpp", "an order behind trades past the ones ahead", "} else if (x.ahead == 0) {", "} else {"),
    ("exchange.hpp", "the guess ignores what got past", "reach = std::llround(past);", "reach = x.guess <= 0 ? n : 0;"),
    ("exchange.hpp", "the guess is cut and not rounded", "reach = std::llround(past);", "reach = static_cast<std::int64_t>(past);"),
    ("exchange.hpp", "the swept level counts under every rule", "others == 0 && o_.rule == Rule::checked", "others == 0"),
    ("exchange.hpp", "the swept level never counts", "others == 0 && o_.rule == Rule::checked", "others < 0"),
    ("exchange.hpp", "a trade beyond our price does not fill", "taken += first(x) ? fill(k, x.price, rest(n, taken), Why::through) : 0;", ""),
    ("exchange.hpp", "a trade at a better price fills", "      if (better(side, p, x.price)) {\n        break;\n      }\n", ""),
    ("exchange.hpp", "withdrawals behind move us up", "x.ahead -= id < x.behind ? n : 0;", "x.ahead -= std::min<std::int64_t>(x.ahead, n);"),
    ("exchange.hpp", "withdrawals ahead do not move us up", "x.ahead -= id < x.behind ? n : 0;", ""),
    ("exchange.hpp", "withdrawals at other prices count", "      if (x.price != p) {\n        continue;\n      }\n      const std::size_t bin", "      const std::size_t bin"),
    ("exchange.hpp", "the model sees the queue after the withdrawal", "static_cast<double>(others), static_cast<double>(seen), o_.calibration);", "static_cast<double>(others - seen), static_cast<double>(seen), o_.calibration);"),
    ("exchange.hpp", "a replace at the same price shows all its shares", "e.shares < x.shares ? x.shares - e.shares : 0);", "x.shares);"),
    ("exchange.hpp", "a replace to another price is not an arrival", "          reached(side ^ 1U, e.price, e.shares, Why::locked);\n        }", "        }"),
    ("exchange.hpp", "arrivals fill under every rule", "if (o_.rule != Rule::lock || mine_[side].empty()) {", "if (mine_[side].empty()) {"),
    ("exchange.hpp", "arrivals fill the wrong side", "reached(side ^ 1U, e.price, e.shares, Why::locked);\n        break;", "reached(side, e.price, e.shares, Why::locked);\n        break;"),
    ("exchange.hpp", "an arrival at our very price does not count", "if (better(side, p, orders_[k].price)) {", "if (!better(side, orders_[k].price, p)) {"),
    ("exchange.hpp", "a hidden trade at our very price fills", "if (!better(side, orders_[k].price, p)) {", "if (better(side, p, orders_[k].price)) {"),
    ("exchange.hpp", "hidden trades only reach buyers", "        beyond(1, e.price, e.shares);\n", ""),
    ("exchange.hpp", "a trade off the displayed price prints", "      case Kind::off_price:\n      case Kind::cancel: {", "      case Kind::cancel: {"),
    ("exchange.hpp", "the size of the ask is the bid's", "top(book_[1], s_.ask, s_.ask_size);", "top(book_[1], s_.ask, s_.bid_size);"),
    ("exchange.hpp", "changes of size wake nobody", "changed |= size != n ? kSize : 0U;", ""),
    ("exchange.hpp", "the shares really ahead are not kept with the fill", "static_cast<std::uint32_t>(x.ahead), x.side", "0U, x.side"),
    ("exchange.hpp", "the coin takes part of a withdrawal", "? x.guess - seen : x.guess;", "? x.guess - seen / 2 : x.guess;"),
    ("exchange.hpp", "the coin is the same for every withdrawal", "+ x.draws++)", "+ x.draws)"),
    ("exchange.hpp", "all orders share one coin", "(std::uint64_t{id} << 32U) + ", ""),
    ("exchange.hpp", "a drawn place can lie outside the queue", "std::min(x.guess, all - seen)", "x.guess"),
    ("exchange.hpp", "moves are counted at the place after them", "      flow_.moved[bin] += id < x.behind ? n : 0;\n      x.ahead -= id < x.behind ? n : 0;", "      x.ahead -= id < x.behind ? n : 0;\n      flow_.moved[queue::Calibration::bin(static_cast<double>(x.ahead) / static_cast<double>(others))] += id < x.behind ? n : 0;"),
    ("exchange.hpp", "a replace at the same price counts as seen", "flow_.seen[bin] += seen;", "flow_.seen[bin] += n;"),
    ("itch_events.cpp", "orders with an owner's name are lost", "void on(const itch::AddOrderMpid& m) { added(m); }", ""),
    ("itch_events.cpp", "a delete takes one share", "m.order_ref(), UINT32_MAX, Kind::cancel);\n  }\n  void on(const itch::OrderReplace", "m.order_ref(), 1, Kind::cancel);\n  }\n  void on(const itch::OrderReplace"),
    ("itch_events.cpp", "trades off the displayed price are plain trades", "m.executed_shares(), Kind::off_price);", "m.executed_shares(), Kind::execute);"),
    ("itch_events.cpp", "an order can lose more than it has", "std::min(shares, s->left[i])", "std::min(shares, s->left[i] + 1)"),
    ("itch_events.cpp", "a replaced order changes sides", "const std::uint32_t k = enter(*s, m.new_order_ref(), side, m.shares());", "const std::uint32_t k = enter(*s, m.new_order_ref(), side ^ 1U, m.shares());"),
    ("itch_events.cpp", "hidden trades are left out", "      s->put(m12::event(m.timestamp(), Kind::hidden, 0, 0, 0, m.price(), m.shares()));\n", ""),
    ("itch_events.cpp", "every state is trading", "m.trading_state() == 'T' ? 1 : 0", "1"),
    ("itch_events.cpp", "a replace to nothing is ignored", "      reduce(m.timestamp(), m.stock_locate(), m.original_order_ref(), UINT32_MAX, Kind::cancel);\n      return;", "      return;"),
    ("api.cpp", "times may go back", "e.ts() < t || ", ""),
    ("api.cpp", "an order may lose more than it has", "e.shares > left[e.id] || ", ""),
    ("api.cpp", "an event may name the wrong side", " || side[e.id] != e.side()) {\n          return 1;\n        }\n        left[e.id] -=", ") {\n          return 1;\n        }\n        left[e.id] -="),
    ("itchsim.py", "the mid comes from the quote after", 'side="right") - 1', 'side="right")'),
    ("itchsim.py", "the mid at a change is the old one", 'side="right") - 1', 'side="left") - 1'),
    ("itchsim.py", "a mid without a bid or an ask", '& (r["bid"] > 0) & (r["ask"] > r["bid"])', ""),
    ("itchsim.py", "ahead is always the exact place", 'self.raw.ahead if self._sim.queue == "exact" else self.raw.guess', "self.raw.ahead"),
    ("itchsim.py", "a cut file is read", "if path.stat().st_size != 32 + 24 * n:", "if False:"),
    ("maker.py", "sells are marked as buys", 'sign = np.where(f["side"] == 0, 1.0, -1.0)', 'sign = np.ones(len(f))'),
    ("maker.py", "the mark is the mid at the fill", 'day.mid(f["ts"] + np.uint64(SEC))', 'day.mid(f["ts"])'),
    ("maker.py", "the rebates are swapped", 'if day.category in "QGS"', 'if day.category not in "QGS"'),
    ("maker.py", "every fill counts the same", "float((m[ok] * n[ok]).sum() / n[ok].sum())", "float(m[ok].mean())"),
    ("maker.py", "the position is left out of the dollars", "sim.cash + sim.position * mark / 10_000", "sim.cash"),
    ("maker.py", "the maker has no limit", "s.position + SHARES <= limit", "True"),
    ("maker.py", "the signal is read from the wrong side", "(0, s.bid, s.position + SHARES <= limit, i)", "(0, s.bid, s.position + SHARES <= limit, -i)"),
    ("maker.py", "staying listens to the signal", 'signals, keeps = how != "stay"', "signals, keeps = True"),
    ("maker.py", "the paused maker leaves", 'keeps = how != "stay", how == "pause"', 'keeps = how != "stay", False'),
    ("maker.py", "the paused maker never comes back", "signal <= 0 if paused[side] else", "True if paused[side] else"),
    ("maker.py", "it joins again too soon", "(not signals or signal > 0)", "(not signals or signal > -0.5)"),
    ("maker.py", "it stays behind when the price moves", "and raw.price == best and", "and"),
    ("analyse.py", "the error is taken in shares", 'x["shares"] / true["shares"] - 1', 'x["shares"] - true["shares"]'),
    ("analyse.py", "stocks with few fills count", "if min(x[\"shares\"] for x in r.values()) < MIN_SHARES:", "if False:"),
    ("analyse.py", "the guess is compared with the other maker", 'true = r[k, q], r[k, "exact"]', 'true = r[k, q], r["leave", "exact"]'),
    ("analyse.py", "the interval forgets the number of days", "/ (n - 1) / n)", "/ (n - 1))"),
    ("exchange.hpp", "a swept level gives no more than the trade had", "fill(k, p, x.left, Why::swept);", "taken += fill(k, p, rest(n, taken), Why::swept);"),
    ("study.py", "a day gets its own curve", 'other = "12302019" if day != "20191230" else "01302020"', 'other = "12302019" if day != "20200130" else "01302020"'),
    ("study.py", "a day gets its own curve of the makers", 'other = "20191230" if day != "20191230" else "20200130"', 'other = "20191230" if day != "20200130" else "20200130"'),
    ("study.py", "the two drawn guesses are swapped", '("drawn", expecting),\n            ("drawn from the visible", curve)', '("drawn", curve),\n            ("drawn from the visible", expecting)'),
    ("fit.py", "only the staying maker is used", 'for how in ("stay", "leave"):', 'for how in ("stay",):'),
    ("fit.py", "stocks weigh by their volume", "return out / out[0].sum() if out[0].sum() else out", "return out"),
    ("wide.py", "the groups come from the leaving maker", 's, "stay", "exact", "checked", True)]', 's, "leave", "exact", "checked", True)]'),
    ("wide.py", "the error of leave is taken against stay", 'r[k, q]["m"] - r[k, "exact"]["m"]', 'r[k, q]["m"] - r["stay", "exact"]["m"]'),
    ("wide.py", "between forgets the lower end", "min(a, b) <= real <= max(a, b) for a, real, b in rows", "min(a, b) < real < a for a, real, b in rows"),
    ("maker.py", "the uniform error is against stay", 'r[k, "uniform"]["m"] - r[k, "exact"]["m"]', 'r[k, "uniform"]["m"] - r["stay", "exact"]["m"]'),
    ("maker.py", "the study ends an hour early", "57_300 * SEC", "53_700 * SEC"),
    ("maker.py", "the rebate of the others is 0.15 too", '"other": 0.20', '"other": 0.15'),
    ("analyse.py", "what a guess hides forgets the staying maker", '- true["m"] - stay)', '- true["m"])'),
    ("parts.py", "a note counts at its own moment", "if t < int(f[\"ts\"])][-1]", "if t < int(f[\"ts\"])][0]"),
    ("parts.py", "the signal alone is where the maker is away", "return np.array([not [a", "return np.array([[a"),
    ("parts.py", "the held maker is never paused", "if hold:\n                        sim.pause(o, now_away)", "if False:\n                        sim.pause(o, now_away)"),
    ("maker.py", "the steps are mixed up", '("leaving", "leave", "stay")', '("leaving", "stay", "leave")'),
]  # fmt: skip


def caught(bug) -> tuple[bool, str]:
    file, _, old, new = bug
    with tempfile.TemporaryDirectory() as d:
        root = Path(d) / "repo"
        for part in ("include", "src", "m6/ref", "m7/ref", "m12", "tools/itchref", "results", "data"):
            shutil.copytree(ROOT / part, root / part, ignore=shutil.ignore_patterns("__pycache__"))
        p = root / "m12" / file
        text = p.read_text()
        if text.count(old) != 1:
            return False, f"the text occurs {text.count(old)} times"
        p.write_text(text.replace(old, new))
        lib = root / ("x.dylib" if sys.platform == "darwin" else "x.so")
        env = os.environ | {"ITCHSIM": str(lib)}

        def run(*cmd):
            args = {"cwd": root, "capture_output": True, "text": True, "env": env, "timeout": 300}
            try:
                return subprocess.run([str(c) for c in cmd], check=False, **args)
            except subprocess.TimeoutExpired:  # a bug can make the exchange run for ever, and that is noticed too
                return subprocess.CompletedProcess(cmd, 1, "", "never ends")

        cc = ("c++", "-std=c++20", "-O1", "-Iinclude", "-Im12")
        for made in (run(*cc, "-shared", "-fPIC", "m12/api.cpp", "-o", lib),
                     run(*cc, "m12/itch_events.cpp", "src/source.cpp", "-lz", "-o", "itch-events")):  # fmt: skip
            if made.returncode:
                return False, "does not compile: " + made.stderr[-300:]
        r = run(sys.executable, "-B", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "m12/test_sim.py")
        if r.returncode == 1:
            return True, "a test failed"
        slow = "makerref.py" if file == "maker.py" else "exchref.py"
        r = run(sys.executable, "-B", f"m12/ref/{slow}", "--build", root, "--days", 4, "--messages", 4000)
        return r.returncode != 0, "differs from the slow version" if r.returncode else "nothing noticed"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", default="")
    ap.add_argument("--jobs", type=int, default=2)
    a = ap.parse_args()
    bugs = [b for b in BUGS if a.only in b[0] + " " + b[1]]
    if caught(("exchange.hpp", "", "namespace itchbook::m12 {", "namespace itchbook::m12 {"))[0]:
        print("the checks fail without a bug, so they say nothing")
        return 1
    with ThreadPoolExecutor(a.jobs) as pool:
        results = list(pool.map(caught, bugs))
    for (file, name, *_), (ok, how) in zip(bugs, results, strict=True):
        print(f"{'caught' if ok else 'MISSED'}\t{file}\t{name}\t{how}")
    n = sum(ok for ok, _ in results)
    print(f"{n} of {len(bugs)} caught")
    return int(n != len(bugs))


if __name__ == "__main__":
    sys.exit(main())
