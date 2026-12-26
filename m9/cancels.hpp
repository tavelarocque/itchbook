#pragma once
// Cancels: ghosts in the places that owners give up, and in the places of
// ordinary orders at ordinary moments (docs/src/m9_cancels.md).
//
// Everything about time, queues and fills is m8::Ghosts. Two things open a
// scene here, each with one ghost:
//   - a real order is taken away whole from the best price by its owner, at a
//     one-tick spread. The ghost takes its place in that instant, between two
//     messages, and later messages of the same nanosecond already count;
//   - every `spacing`, on each side of each stock, a real order at the best
//     price is picked at random. The ghost stands just ahead of it.
// With each withdrawal a second ghost stands on the other side of the book, in the
// place of a real order picked at random there. What both have in common is the
// moment, and what only the first has is the withdrawal's side. If other real orders
// stand at the withdrawn order's price, a third ghost takes the place of one of them,
// picked at random (M10, docs/src/m10_follow.md). With `pairs`, an ordinary order gets such
// a neighbour as well, so that M11 can compare neighbours with neighbours.
// A ghost has ahead of it what the real order had, and the real order itself is
// counted as behind it. For each scene the state of the public
// book just before is kept, and how lively the best prices had been.
//
// A change at the best prices is a message after which one of the two best
// prices, or the displayed shares at one of them, is different.

#include <array>
#include <cstddef>
#include <cstdint>
#include <deque>
#include <functional>
#include <vector>

#include "ghost.hpp"

namespace itchbook::m9 {

using book::Locate;
using book::OrderRef;
using book::Price;
using book::Shares;
using book::Side;

// A fixed scramble of a number (splitmix64), used wherever something is picked at random.
[[nodiscard]] constexpr std::uint64_t scramble(std::uint64_t x) {
  x += 0x9E3779B97F4A7C15ULL;
  x = (x ^ (x >> 30U)) * 0xBF58476D1CE4E5B9ULL;
  x = (x ^ (x >> 27U)) * 0x94D049BB133111EBULL;
  return x ^ (x >> 31U);
}

enum class How : std::uint8_t { ordinary, withdrawn, across, neighbour, ordinary_neighbour };

struct State {
  How how = How::ordinary;
  Shares size = 0;            // of the real order whose place it is
  std::int64_t level = 0;     // displayed shares at its price, itself included
  std::int64_t opposite = 0;  // displayed shares at the other best price
  std::int64_t ahead = 0;
  std::uint64_t quiet = 0;  // since the last change at the best prices, in ns
  std::uint32_t busy = 0;   // changes at the best prices in the last second
};

// spacing: between ordinary moments. life: how long a ghost stands.
struct Options : m8::Options {
  Options() { spacing_ns = m8::kSec / 4; }
  std::uint64_t one_in = 4;       // one withdrawal in this many is used
  std::uint64_t quiet_ns = 0;     // and only if nothing has changed at the best prices for this long
  std::uint64_t light_under = 0;  // and only if its size is less than one in this many of its queue; 0: any size
  std::uint64_t pairs = 0;        // 1: an ordinary order has a neighbour too
  std::function<void(const m8::Scene&, const State&)> on_place;
};

class Cancels : public m8::Ghosts {
 public:
  explicit Cancels(const Options& o)
      : Ghosts(plain(o)),
        one_in_(o.one_in),
        quiet_ns_(o.quiet_ns),
        light_under_(o.light_under),
        pairs_(o.pairs != 0),
        on_(o.on_place),
        last_(o.symbols.size()) {}

  void add(std::uint64_t ts, Locate l, OrderRef ref, char side, Shares n, Price p) {
    Ghosts::add(ts, l, ref, side, n, p);
    note(ts, l);
  }
  void execute(std::uint64_t ts, Locate l, OrderRef ref, Shares n) {
    Ghosts::execute(ts, l, ref, n);
    note(ts, l);
  }
  void execute_with_price(std::uint64_t ts, Locate l, OrderRef ref, Shares n) {
    Ghosts::execute_with_price(ts, l, ref, n);
    note(ts, l);
  }
  void cancel(std::uint64_t ts, Locate l, OrderRef ref, Shares n) {
    Ghosts::cancel(ts, l, ref, n);
    note(ts, l);
  }
  void remove(std::uint64_t ts, Locate l, OrderRef ref) {
    Ghosts::remove(ts, l, ref);
    note(ts, l);
  }
  void replace(std::uint64_t ts, Locate l, OrderRef old_ref, OrderRef new_ref, Shares n, Price p) {
    Ghosts::replace(ts, l, old_ref, new_ref, n, p);
    note(ts, l);
  }

  // Withdrawals from the best price at a one-tick spread in the time window, used or not.
  [[nodiscard]] std::uint64_t withdrawals() const { return withdrawals_; }

 private:
  struct Lively {
    m8::Bbo quote;
    std::array<std::int64_t, 2> shares{};
    std::uint64_t changed = 0;
    std::deque<std::uint64_t> recent;  // changes in the last second, and perhaps older ones
  };

  static m8::Options plain(m8::Options o) {
    o.places = 0;  // one ghost
    o.signal = false;
    return o;
  }
  [[nodiscard]] static bool one_tick(const m8::Bbo& q) { return q.trading && q.bid != 0 && q.ask == q.bid + 100; }

  void note(std::uint64_t ts, Locate l) {
    const Sym* s = sym(l);
    if (s == nullptr) {
      return;
    }
    Lively& v = last_[static_cast<std::size_t>(s - syms_.data())];
    const m8::Bbo q = bbo(*s);
    const std::array<std::int64_t, 2> now = {best(*s, Side::buy), best(*s, Side::sell)};
    if (q.bid != v.quote.bid || q.ask != v.quote.ask || now != v.shares) {
      v.quote = q;
      v.shares = now;
      v.changed = ts;
      v.recent.push_back(ts);
      while (v.recent.front() + m8::kSec <= ts) {
        v.recent.pop_front();
      }
    }
  }
  // One of the real orders at the best price of this side, by a random number. `never` is not picked.
  [[nodiscard]] std::uint32_t pick(const Sym& s, Side side, std::uint64_t random, std::uint32_t never = kNil) const {
    const Level& lv = s.book[at(side)].begin()->second;
    std::uint64_t n = 0;
    for (std::uint32_t k = lv.head; k != kNil; k = real_[k].next) {
      n += k != never ? 1 : 0;
    }
    if (n == 0) {
      return kNil;
    }
    std::uint64_t left = random % n;
    for (std::uint32_t k = lv.head;; k = real_[k].next) {
      if (k != never && left-- == 0) {
        return k;
      }
    }
  }
  // Put a ghost in the place of real order i at time t.
  void stand(std::uint64_t t, std::size_t which, std::uint32_t i, How how) {
    const Real& x = real_[i];
    Lively& v = last_[which];
    while (!v.recent.empty() && v.recent.front() + m8::kSec <= t) {
      v.recent.pop_front();
    }
    State a;
    a.how = how;
    a.size = x.shares;
    a.level = level(syms_[which], x.side, x.price)->shares;
    a.opposite = best(syms_[which], opposite(x.side));
    for (std::uint32_t k = x.prev; k != kNil; k = real_[k].prev) {
      a.ahead += real_[k].shares;
    }
    a.quiet = t - v.changed;
    a.busy = static_cast<std::uint32_t>(v.recent.size());

    const std::uint32_t k = open(static_cast<std::uint32_t>(which), x.side, x.price, t);
    m8::Scene& c = pool_[k];
    c.level0 = a.level;
    c.ghosts[0].behind = x.seq;
    c.ghosts[0].ahead = c.ghosts[0].ahead0 = a.ahead;
    c.resting = true;
    if (state_.size() < pool_.size()) {
      state_.resize(pool_.size());
    }
    state_[k] = a;
  }
  void withdrawing(std::uint64_t ts, Sym& s, OrderRef ref, std::uint32_t i) override {
    const Real& x = real_[i];
    const m8::Bbo q = bbo(s);
    if (ts < o_.start_ns || ts >= o_.end_ns || !one_tick(q) || x.price != (x.side == Side::buy ? q.bid : q.ask)) {
      return;
    }
    ++withdrawals_;
    const auto which = static_cast<std::size_t>(&s - syms_.data());
    const bool light = light_under_ == 0 || light_under_ * x.shares < static_cast<std::uint64_t>(best(s, x.side));
    if (scramble(ref) % one_in_ == 0 && light && ts - last_[which].changed >= quiet_ns_) {
      const std::uint32_t other = pick(s, opposite(x.side), scramble(~ref));
      stand(ts, which, i, How::withdrawn);
      stand(ts, which, other, How::across);
      if (const std::uint32_t next = pick(s, x.side, scramble(ref ^ 1), i); next != kNil) {
        stand(ts, which, next, How::neighbour);
      }
    }
  }
  void decide(std::uint64_t t) override {
    for (std::size_t which = 0; which < syms_.size(); ++which) {
      const Sym& s = syms_[which];
      if (!s.seen || !one_tick(bbo(s))) {
        continue;
      }
      for (const Side side : {Side::buy, Side::sell}) {
        const std::uint64_t random = scramble(t ^ (std::uint64_t{s.locate} << 48U) ^ (side == Side::buy ? 0 : 1));
        const std::uint32_t i = pick(s, side, random);
        stand(t, which, i, How::ordinary);
        if (const std::uint32_t next = pairs_ ? pick(s, side, scramble(random), i) : kNil; next != kNil) {
          stand(t, which, next, How::ordinary_neighbour);
        }
      }
    }
    if (t + o_.spacing_ns < o_.end_ns) {
      due_.push({t + o_.spacing_ns, Do::decide, 0, 0, 0, 0});
    }
  }
  void done(std::uint32_t k) override { on_(pool_[k], state_[k]); }

  std::uint64_t one_in_;
  std::uint64_t quiet_ns_;
  std::uint64_t light_under_;
  bool pairs_;
  std::function<void(const m8::Scene&, const State&)> on_;
  std::vector<Lively> last_;
  std::vector<State> state_;  // by slot in pool_
  std::uint64_t withdrawals_ = 0;
};

}  // namespace itchbook::m9
