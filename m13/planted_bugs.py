#!/usr/bin/env python3
# ruff: noqa: E501
"""Plant bugs in M13's code, one at a time, and check that a test notices each.

planted_bugs.py [--only WORD] [--jobs N]

Building goes in parallel. The checks with real sockets run one at a time, because
two of them side by side can fail without any bug: the first version of this
program did not know that and counted such failures as catches. So a failure of
the whole way has to happen twice, and the healthy code has to pass three times.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# (file, name, text to find exactly once, replacement)
BUGS = [
    ("mold.hpp", "numbers are read the wrong way round", "(unsigned{p[0]} << 8U) | p[1]", "(unsigned{p[1]} << 8U) | p[0]"),
    ("mold.hpp", "a cut packet is used", "if (packet.size() - at < 2) {\n      return false;", "if (packet.size() - at < 2) {\n      return true;"),
    ("mold.hpp", "bytes after the last message are ignored", "return at == packet.size();", "return true;"),
    ("mold.hpp", "messages of any length are taken", "if (n > kMaxMessage || packet.size() - at < n) {", "if (packet.size() - at < n) {"),
    ("arbiter.hpp", "an end of session counts as 65,535 messages", "x.count == kEnd ? 0 : x.count;", "x.count;"),
    ("arbiter.hpp", "every session is ours", "} else if (session_ != x.session) {", "} else if (false) {"),
    ("arbiter.hpp", "any number is believed", "x.sequence - next_ > kFar", "x.sequence - next_ > UINT64_MAX - 1"),
    ("arbiter.hpp", "a heartbeat tells nothing", "seen_ = std::max(seen_, x.sequence + n);", "seen_ = n == 0 ? seen_ : std::max(seen_, x.sequence + n);"),
    ("arbiter.hpp", "the highest number is the last one heard", "seen_ = std::max(seen_, x.sequence + n);", "seen_ = x.sequence + n;"),
    ("arbiter.hpp", "the end is one too far", "end_ = x.sequence;", "end_ = x.sequence + 1;"),
    ("arbiter.hpp", "a message is handed on twice", "} else if (s < next_) {\n      ++st_.repeated;", "} else if (s < next_) {\n      ++st_.repeated;\n      h_.message(s, m, now);"),
    ("arbiter.hpp", "what waited is forgotten", "      deliver(m, now);\n      release();", "      deliver(m, now);"),
    ("arbiter.hpp", "what waited is kept for the next round", "      x->full = 0;\n      --waiting_;", "      --waiting_;"),
    ("arbiter.hpp", "a message that waited seems new", "x->size}, came_[next_ & (o_.window - 1)]);", "x->size}, came_[(next_ + 1) & (o_.window - 1)]);"),
    ("arbiter.hpp", "the window is one too long", "s - next_ >= o_.window", "s - next_ > o_.window"),
    ("arbiter.hpp", "a waiting message is written over", "Slot& x = slot(s); x.full != 0", "Slot& x = slot(s); x.full == 2"),
    ("arbiter.hpp", "a call before its time acts", "if (now < deadline_) {", "if (deadline_ == kNever) {"),
    ("arbiter.hpp", "it gives up one request too early", "if (asked_ == o_.tries) {", "if (asked_ + 1 >= o_.tries) {"),
    ("arbiter.hpp", "it never gives up", "if (asked_ == o_.tries) {", "if (asked_ == o_.tries + 1000) {"),
    ("arbiter.hpp", "after a loss it hands on nothing", "      next_ += n;\n      release();", "      next_ += n;"),
    ("arbiter.hpp", "after a loss the next hole is not seen", "      release();\n      watch(now, true);", "      release();\n      deadline_ = kNever;"),
    ("arbiter.hpp", "it asks again at once", "deadline_ = now + (o_.retry << asked_);", "deadline_ = now;"),
    ("arbiter.hpp", "its patience does not grow", "(o_.retry << asked_)", "o_.retry"),
    ("arbiter.hpp", "it does not wait for the other line", "deadline_ = now + o_.wait;", "deadline_ = now;"),
    ("arbiter.hpp", "a new hole inherits the requests of the last", "    asked_ = 0;\n    if", "    if"),
    ("arbiter.hpp", "it asks for one message only", "std::min<std::uint64_t>(to - next_, o_.most)", "std::min<std::uint64_t>(to - next_, 1)"),
    ("arbiter.hpp", "it asks for everything at once", "std::min<std::uint64_t>(to - next_, o_.most)", "std::min<std::uint64_t>(to - next_, kEnd - 1)"),
    ("arbiter.hpp", "a late packet of a line counts as an answer", "deadline_ = answered ? now : now + o_.retry;", "deadline_ = now;"),
    ("arbiter.hpp", "it waits between two parts of a hole", "deadline_ = answered ? now : now + o_.retry;", "deadline_ = now + o_.retry;"),
    ("arbiter.hpp", "it gives up on what it never asked for", "    const std::uint64_t n = std::min<std::uint64_t>(to - next_, o_.most);\n    if (asked_ == o_.tries) {", "    const std::uint64_t n = asked_ == o_.tries ? to - next_ : std::min<std::uint64_t>(to - next_, o_.most);\n    if (asked_ == o_.tries) {"),
    ("arbiter.hpp", "there is a message number 0", "x.sequence == 0 || ", ""),
    ("arbiter.hpp", "numbers run over at the end", " || x.sequence > UINT64_MAX - kFar) {", ") {"),
    ("arbiter.hpp", "an end is an end, whatever comes after it", "next_ == end_; }", "next_ >= end_; }"),
    ("arbiter.hpp", "it asks for what it has", "      if (slot(s).full != 0) {\n        return s;", "      if (false) {\n        return s;"),
    ("arbiter.hpp", "a hole that is gone is still open", "      deadline_ = kNever;\n      hole_ = want_to_", "      hole_ = want_to_"),
    ("itch_send.cpp", "repeats start one too late", "Writer w(session_, s);", "Writer w(session_, s + 1);"),
    ("itch_send.cpp", "a repeat leaves out its last message", "for (; s < to; ++s) {", "for (; s + 1 < to; ++s) {"),
    ("itch_send.cpp", "a swapped packet is never sent", "      out_.send(late_[line], to);\n      late_[line].clear();", "      late_[line].clear();"),
    ("itch_send.cpp", "a heartbeat names one message too many", "write_header(h, {session_, next_, what});", "write_header(h, {session_, next_ + 1, what});"),
    ("itch_send.cpp", "a repeat may hold what was written over", "if (next_ - s > o_.keep) {", "if (next_ - s > 4 * o_.keep) {"),
    ("itch_send.cpp", "what is due goes out without the last packet", "    flush();\n    const double seconds", "    const double seconds"),
    ("itch_live.cpp", "a loss is not reported in the exit code", "    if (wrong_ || given_up_ || misfits_ > 0) {", "    if (given_up_ || misfits_ > 0) {"),
    ("itch_live.cpp", "nobody looks at the clock", "      arbiter_->poll(now_ns());", "      static_cast<void>(now_ns());"),
    ("itch_live.cpp", "the last snapshots are missing", "      book_->finish();\n", ""),
    ("itch_live.cpp", "the ring gives a packet back before it is used", "      live->packet(*reinterpret_cast<const Packet*>(b.data));\n      level", "      ring.release_read();\n      std::this_thread::sleep_for(std::chrono::microseconds(20));\n      live->packet(*reinterpret_cast<const Packet*>(b.data));\n      level"),
    ("arbiter.hpp", "it forgets how many wait", "      ++waiting_;\n", ""),
    ("arbiter.hpp", "it does not see that the hole goes on", "next_ + o_.most + 1U", "next_ + o_.most"),
    ("day_state.hpp", "a replaced order keeps its place", "o.joined = ++count_;", "o.joined = o.joined != 0 ? o.joined : ++count_;"),
    ("day_state.hpp", "a replaced order keeps its time", "    o.price = m.price();\n    o.time = m.timestamp();", "    o.price = m.price();"),
    ("day_state.hpp", "an execution at another price does not count", "OrderExecutedWithPrice& m) { reduce(m.order_ref(), m.executed_shares()); }", "OrderExecutedWithPrice& m) { static_cast<void>(m); }"),
    ("day_state.hpp", "an order that is used up stays", "if (n >= orders_[k].shares) {", "if (n > orders_[k].shares) {"),
    ("day_state.hpp", "an order has its first number of shares", "orders_[k].shares -= n;", "static_cast<void>(n);"),
    ("day_state.hpp", "the orders come as they lie in memory", "return orders_[a].joined < orders_[b].joined;", "return a < b;"),
    ("day_state.hpp", "the owner is forgotten", "const bool named = o.owner[0] != 0;", "const bool named = false;"),
    ("day_state.hpp", "the trading state is missing", "out(Bytes{stocks_[l].action});", ""),
    ("day_state.hpp", "the short sale rule is missing", "out(Bytes{stocks_[l].short_sale});", ""),
    ("day_state.hpp", "a halt of one market takes the place of another", "market == 'Q' ? 0 : market == 'B' ? 1 : 2", "0"),
    ("day_state.hpp", "a replaced order keeps its tracking number", "    o.tracking = m.tracking_number();\n    insert(o);\n  }\n  template <class M>\n  void on(", "    insert(o);\n  }\n  template <class M>\n  void on("),
    ("day_state.hpp", "a stock is told twice", "    if (s.directory[0] == 0) {\n", "    {\n"),
    ("soup.hpp", "the number is one too small", "put_number(end + 1, next);", "put_number(end + 1, next - 1);"),
    ("soup.hpp", "anybody's session is served", "login[2] != 'L' || !ours ||", "login[2] != 'L' ||"),
    ("soup.hpp", "a picture can start in the middle", " || get_number({login + 29, 20}) != 1) {", ") {"),
    ("soup.hpp", "a packet is read before it is there", "in_.size() - at_ >= 2U + get16", "in_.size() - at_ >= 1U + get16"),
    ("soup.hpp", "an end without a picture is no matter", 'fail("the picture has no end");', ";"),
    ("soup.hpp", "nobody needs a login", "type == 'S' && !accepted_", "type == 'S' && false"),
    ("soup.hpp", "a number of twenty digits runs over", "if (v > (UINT64_MAX - (c - '0')) / 10) {", "if (false) {"),
    ("soup.hpp", "it waits for ever for a silent server", "now_ns() - heard_ > patience_ ?", "false ?"),
    ("soup.hpp", "the first live message may be number 0", "if (!n || *n == 0) {", "if (!n) {"),
    ("soup.hpp", "a cut picture is a picture", 'return reader_.fail("the connection ended too early");', "return State::complete;"),
    ("udp.hpp", "the stamp of the kernel is not used", "    if (at == 0) {\n      at = now_ns();", "    if (at != 1) {\n      at = now_ns();"),
    ("itch_send.cpp", "a message is neither in the picture nor after it", "door_->look(state_, next_, session_)", "door_->look(state_, next_ + 1, session_)"),
    ("itch_send.cpp", "the picture is a message behind", "    if (door_) {\n      state_.on(m);\n    }\n    ++next_;", "    static Bytes last;\n    static std::array<std::uint8_t, 64> copy;\n    if (door_ && !last.empty()) {\n      state_.on(last);\n    }\n    std::memcpy(copy.data(), m.data(), m.size());\n    last = Bytes{copy.data(), m.size()};\n    ++next_;"),
    ("itch_live.cpp", "what comes with the picture is thrown away", "      aside_.push_back({p.at, p.line, {p.data.begin(), p.data.begin() + p.size}});\n", ""),
    ("itch_live.cpp", "the arbiter starts one too late", "a.first = image_->picture().next();", "a.first = image_->picture().next() + 1;"),
    ("itch_live.cpp", "the picture is not put into the book", "      image_->picture().each([&](Bytes m) {", "      image_->picture().each([&](Bytes m) {\n        return;"),
    ("itch_live.cpp", "checksums from before the picture are given", "      if (t >= from) {", "      if (t >= from || true) {"),
    ("itch_live.cpp", "the checksums from before a loss are gone", "        checkpoints_.insert(checkpoints_.end(), book_->snapshots().begin(), book_->snapshots().end());\n        count_misfits();", "        count_misfits();"),
    ("itch_live.cpp", "after a loss the wrong book goes on", "if (wrong_ && !o_.pictures.empty()) {\n      // Every", "if (false) {\n      // Every"),
    ("itch_live.cpp", "after a loss it forgets what has come already", "      keep(sequence, m, came);  //", "      //"),
    ("itch_live.cpp", "what waited behind a second hole is forgotten", "      arbiter_->each_waiting([this](std::uint64_t s, Bytes m, std::uint64_t came) { keep(s, m, came); });\n", ""),
    ("itch_live.cpp", "five failures in a day are enough", "    failures_ = 0;\n", ""),
    ("itch_live.cpp", "nobody minds that messages do not fit the book", "misfits_ > 0) {\n      return 3;", "false) {\n      return 3;"),
    ("itch_live.cpp", "unreadable messages do not matter", "return unreadable_ == 0 && finished() ? 0 : 2;", "return finished() ? 0 : 2;"),
    ("itch_live.cpp", "checksums of a wrong book are printed", "wrong_ ? right_ : all.size()", "all.size()"),
    ("itch_live.cpp", "a picture from before the loss is used", "if (picture_->picture().next() < lost_to_) {", "if (false) {"),
    ("itch_live.cpp", "a picture of any numbering is believed", "now_ns() - image_at_ > 1'000'000'000U) {", "false) {"),
    ("itch_live.cpp", "a picture of any session is believed", "    a.session = image_->picture().session();\n", ""),
    ("itch_live.cpp", "an empty message starts a book", "    if (m.size() < 11) {", "    if (!book_) {\n      build(0);\n    }\n    if (m.size() < 11) {"),
    ("lines.hpp", "nobody minds that all packets are of another session", "return since_ == 0 || now_ns() - since_ < limit_;", "return true;"),
    ("lines.hpp", "it looks at the clock before it has read what is there", "return now_ns() > p.at + 1'000'000U;", "return p.at == 1;"),
    ("itch_live.cpp", "without a picture it says that all is well", "    if (wrong_ || given_up_ || misfits_ > 0) {", "    if (wrong_ || misfits_ > 0) {"),
    ("itch_live.cpp", "how long a packet takes counts from the start", ">= o_.measure_from;", ">= 0;"),
    ("itch_live.cpp", "a picture without news after it is lost", "if (!book_ && image_ && finished()) {", "if (false) {"),
    ("itch_picture.cpp", "a picture after a loss for good", "      if (lost_) {\n        return 3;\n      }\n", ""),
    ("itch_picture.cpp", "it never asks for repeats", "        arbiter_.poll(now_ns());", "        static_cast<void>(now_ns());"),
    ("itch_picture.cpp", "the number is one too large", "door_.look(state_, arbiter_.next(),", "door_.look(state_, arbiter_.next() + 1,"),
    ("itch_picture.cpp", "it serves before it knows the session", "if (arbiter_.seen() == 0) {", "if (false) {"),
    ("itch_picture.cpp", "it leaves at once at the end of the day", "o_.linger * 1e9", "o_.linger * 0"),
    ("itch_burst.cpp", "everybody waits for the last arrival only", "free_at = t + w + cost;", "free_at = t + cost;"),
    ("itch_burst.cpp", "the time before the open counts", "if (t >= kOpen && t < kClose) {", "if (t < kClose) {"),
    ("itch_burst.cpp", "a window is closed at both ends", "while (in.front() + width <= t) {", "while (in.front() + width < t) {"),
    ("itch_burst.cpp", "the time after the close counts", "if (t >= kOpen && t < kClose) {", "if (t >= kOpen) {"),
    ("itch_burst.cpp", "a packet waits for the next message", "leave(std::min(t, first + delay), out);", "leave(t, out);"),
    ("itch_burst.cpp", "a packet has room without end", "|| bytes + 2 + size > kMaxPacket)", "|| false)"),
]  # fmt: skip


ONE_AT_A_TIME = threading.Lock()


def caught(bug) -> tuple[bool, str]:
    file, _, old, new = bug
    with tempfile.TemporaryDirectory() as d:
        root = Path(d) / "repo"
        for part in ("include", "src", "m13", "m6/ref", "tools/itchref"):
            shutil.copytree(ROOT / part, root / part, ignore=shutil.ignore_patterns("__pycache__"))
        p = root / "m13" / file
        text = p.read_text()
        if text.count(old) != 1:
            return False, f"the text occurs {text.count(old)} times"
        p.write_text(text.replace(old, new))
        build = root / "b"
        build.mkdir()
        env = os.environ | {"M13_BUILD": str(build)}

        def run(*cmd):
            args = {"cwd": root, "capture_output": True, "text": True, "env": env, "timeout": 200}
            try:
                return subprocess.run([str(c) for c in cmd], check=False, **args)
            except subprocess.TimeoutExpired:  # a bug can make it wait for ever, and that is noticed too
                return subprocess.CompletedProcess(cmd, 1, "", "never ends")

        cc = ("c++", "-std=c++20", "-O1", "-pthread", "-Iinclude", "-Im13")
        book = ("src/source.cpp", "src/fast_book.cpp", "src/reference_book.cpp", "-lz")
        for made in (run(*cc, "m13/mold_replay.cpp", "-o", build / "mold-replay"),
                     *(run(*cc, f"m13/{x.replace('-', '_')}.cpp", *book, "-o", build / x)
                       for x in ("itch-send", "itch-live", "itch-picture", "itch-burst", "itch-state"))):  # fmt: skip
            if made.returncode:
                return False, "does not compile: " + made.stderr[-300:]
        if run(sys.executable, "-B", "m13/ref/moldref.py", "--build", build, "--runs", 300).returncode:
            return True, "differs from the slow version"
        with ONE_AT_A_TIME:
            r = run(sys.executable, "-B", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "m13/test_feed.py")
            if r.returncode == 1:
                failed = [x for x in r.stdout.splitlines() if x.startswith("FAILED")]
                return True, failed[0].split("::")[-1].split(" ")[0] if failed else "a test failed"
            if run(sys.executable, "-B", "m13/ref/stateref.py", "--build", build).returncode:
                return True, "another picture than the slow one"
            healthy = old == new
            for k in range(3 if healthy else 2):
                r = run(sys.executable, "-B", "m13/ref/whole_way.py", "--build", build)
                if healthy and r.returncode:
                    return True, "the whole way fails"
                if not healthy and not r.returncode:
                    return False, "it failed once and passed once" if k else "nothing noticed"
            what = [x for x in r.stdout.splitlines() if "DIFF" in x or "WRONG" in x]
            return not healthy, "the whole way: " + (what[0][:90] if what else "never ends")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", default="")
    ap.add_argument("--jobs", type=int, default=2)
    a = ap.parse_args()
    bugs = [b for b in BUGS if a.only in b[0] + " " + b[1]]
    healthy = caught(("mold.hpp", "", "#pragma once", "#pragma once"))
    if healthy[0]:
        print(f"the checks fail without a bug, so they say nothing: {healthy[1]}")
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
