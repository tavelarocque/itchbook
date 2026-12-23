#pragma once
// LoneOrders: what happens to the last order left at the best price (M6; the
// question and the definitions are in docs/src/m6_passive.md, section 4).
//
// PassiveSim's lock rule says: when a simulated buy is alone at p and a sell
// order arrives at p, the sell would have traded with it. The feed cannot
// confirm that. This class collects two kinds of episode that can test it.
//
//   real   a removal at the best bid p leaves exactly one order there. That
//          order is followed. If a seller reaches it, the feed says so.
//   ghost  a removal at the best bid p leaves the level empty. An imaginary
//          order is left there and judged by the simulator's rules.
//
// Both start the same way, so if the lock rule is right, ghosts should be
// "filled" about as often as real orders are really executed.
//
// Everything is described for the bid; asks are the mirror image. An episode
// ends at the first of
//   real:   executed (E), executed_c (C), withdrawn (deleted, cancelled to
//           zero, or moved to another price by its owner);
//   ghost:  lock (a sell arrives at p or below), through (a trade below p);
//   both:   joined (another bid at p), improved (a bid above p), halted,
//           timeout (nothing within the horizon; an event at exactly the
//           horizon still counts).
// A lone order that changes size but not price goes on being followed.

#include <algorithm>
#include <array>
#include <cstdint>
#include <functional>
#include <limits>
#include <map>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <vector>

#include "itchbook/book/types.hpp"

namespace itchbook::passive {

using book::Locate;
using book::OrderRef;
using book::Price;
using book::Shares;
using book::Side;

struct LoneOptions {
  std::vector<std::string> symbols;
  std::uint64_t start_ns = 36'000'000'000'000ULL;  // episodes start in [start, end)
  std::uint64_t end_ns = 57'300'000'000'000ULL;
  std::uint64_t horizon_ns = 5'000'000'000ULL;
};

enum class Fate : std::uint8_t { executed, executed_c, withdrawn, lock, through, joined, improved, halted, timeout };
inline constexpr std::array<const char*, 9> kFateName = {"executed", "executed_c", "withdrawn", "lock",   "through",
                                                         "joined",   "improved",   "halted",    "timeout"};

struct Episode {
  static constexpr std::uint64_t kNever = std::numeric_limits<std::uint64_t>::max();
  bool ghost = false;
  book::Locate locate = 0;
  book::Side side = book::Side::buy;
  book::Price price = 0;
  std::uint64_t start_ts = 0;
  std::uint64_t start_msg = 0;
  char cause = 0;             // message type that left it alone: E C X D U
  book::Price opposite = 0;   // best price on the other side then; 0 = none
  book::Price behind = 0;     // next real price on its own side; 0 = none
  book::OrderRef ref = 0;     // real only
  book::Shares shares = 0;    // real only: its displayed size at the start
  std::uint64_t born_ts = 0;  // real only: when it joined the level
  Fate fate = Fate::timeout;
  std::uint64_t end_ts = 0;     // timeouts: start + horizon
  std::uint64_t end_msg = 0;    // 0 for timeouts and halts
  book::Shares end_shares = 0;  // size of the ending event
  // Lock only. Time since the last E on this side at the arriving price or
  // better, and the symbol's messages in between. An aggressor that empties
  // the level and rests its remainder shows up as a gap of about zero.
  std::uint64_t since_exec = kNever;
  std::uint64_t msgs_since_exec = kNever;
  friend bool operator==(const Episode&, const Episode&) = default;
};

class LoneOrders {
 public:
  explicit LoneOrders(LoneOptions o, std::function<void(const Episode&)> sink = {})
      : o_(std::move(o)), sink_(std::move(sink)) {
    slot_of_.fill(-1);
    syms_.resize(o_.symbols.size());
  }

  void directory(Locate l, std::string_view symbol) {
    for (std::size_t i = 0; i < o_.symbols.size(); ++i) {
      if (o_.symbols[i] == symbol) {
        slot_of_[l] = static_cast<std::int32_t>(i);
        syms_[i].locate = l;
      }
    }
  }
  void trading_state(std::uint64_t ts, Locate l, bool trading) {
    Sym* s = sym(l);
    if (s == nullptr) {
      return;
    }
    expire(*s, ts);
    s->trading = trading;
    if (!trading) {
      finish_if(*s, [](const Episode&) { return true; }, Fate::halted, ts, 0, 0);
    }
  }

  void add(std::uint64_t ts, Locate l, OrderRef ref, char side_c, Shares n, Price p) {
    Sym* s = next(ts, l);
    if (s == nullptr || (side_c != 'B' && side_c != 'S') || n == 0 || orders_.contains(ref)) {
      return;
    }
    const Side side = side_c == 'B' ? Side::buy : Side::sell;
    arrived(ts, *s, side, n, p);
    insert(ts, *s, ref, side, n, p);
  }
  void execute(std::uint64_t ts, Locate l, OrderRef ref, Shares n) { traded(ts, l, ref, n, 'E'); }
  void execute_with_price(std::uint64_t ts, Locate l, OrderRef ref, Shares n) { traded(ts, l, ref, n, 'C'); }
  void cancel(std::uint64_t ts, Locate l, OrderRef ref, Shares n) {
    Sym* s = next(ts, l);
    const auto it = orders_.find(ref);
    if (s == nullptr || it == orders_.end()) {
      return;
    }
    if (n >= it->second.shares) {
      withdrawn(ts, *s, ref, it->second.shares);
    }
    shrink(ts, *s, ref, n, 'X');
  }
  void remove(std::uint64_t ts, Locate l, OrderRef ref) {
    Sym* s = next(ts, l);
    const auto it = orders_.find(ref);
    if (s == nullptr || it == orders_.end()) {
      return;
    }
    withdrawn(ts, *s, ref, it->second.shares);
    shrink(ts, *s, ref, it->second.shares, 'D');
  }
  void replace(std::uint64_t ts, Locate l, OrderRef old_ref, OrderRef new_ref, Shares n, Price p) {
    Sym* s = next(ts, l);
    const auto it = orders_.find(old_ref);
    if (s == nullptr || it == orders_.end() || (new_ref != old_ref && orders_.contains(new_ref))) {
      return;
    }
    const Ord x = it->second;
    if (p == x.price && n > 0) {
      // Same owner, same price: the level's membership does not change.
      Level& lv = side_of(*s, x.side).at(rank(x.side, p));
      lv.refs ^= old_ref ^ new_ref;
      orders_.erase(it);
      orders_.emplace(new_ref, Ord{x.side, p, n, x.born});
      for (Episode& e : s->live) {
        if (!e.ghost && e.ref == old_ref) {
          e.ref = new_ref;
        }
      }
      return;
    }
    withdrawn(ts, *s, old_ref, x.shares);
    shrink(ts, *s, old_ref, x.shares, 'U');
    if (n > 0) {
      arrived(ts, *s, x.side, n, p);
      insert(ts, *s, new_ref, x.side, n, p);
    }
  }
  // P: a hidden order executed.
  void hidden(std::uint64_t ts, Locate l, Shares n, Price p) {
    if (Sym* s = next(ts, l); s != nullptr) {
      finish_if(
          *s, [&](const Episode& e) { return e.ghost && better(e.side, e.price, p); }, Fate::through, ts, msg_, n);
    }
  }
  void finish() {
    for (Sym& s : syms_) {
      expire(s, Episode::kNever);
    }
  }

  [[nodiscard]] const std::vector<Episode>& episodes() const noexcept { return done_; }

 private:
  struct Ord {
    Side side;
    Price price;
    Shares shares;
    std::uint64_t born;
  };
  struct Level {
    std::uint32_t orders = 0;
    OrderRef refs = 0;  // XOR of the references at this price; with one order left, its reference
  };
  // Levels sorted best first on both sides: bids are stored by -price.
  using Levels = std::map<std::int64_t, Level>;
  struct LastExec {
    std::uint64_t ts = 0;
    std::uint64_t msg = 0;  // the symbol's own message count
    Price price = 0;        // 0 = none yet
  };
  struct Sym {
    Locate locate = 0;
    bool trading = false;
    std::uint64_t msgs = 0;
    std::array<Levels, 2> levels;
    std::array<LastExec, 2> last_exec;
    std::vector<Episode> live;
  };

  [[nodiscard]] static bool better(Side side, Price a, Price b) noexcept { return side == Side::buy ? a > b : a < b; }
  [[nodiscard]] static Side other(Side s) noexcept { return s == Side::buy ? Side::sell : Side::buy; }
  [[nodiscard]] static std::int64_t rank(Side side, Price p) noexcept {
    return side == Side::buy ? -static_cast<std::int64_t>(p) : static_cast<std::int64_t>(p);
  }
  [[nodiscard]] static Levels& side_of(Sym& s, Side side) noexcept { return s.levels[side == Side::buy ? 0 : 1]; }
  [[nodiscard]] static Price best(Sym& s, Side side) noexcept {
    const Levels& m = side_of(s, side);
    return m.empty() ? 0 : static_cast<Price>(side == Side::buy ? -m.begin()->first : m.begin()->first);
  }
  [[nodiscard]] Sym* sym(Locate l) noexcept {
    const std::int32_t i = slot_of_[l];
    return i < 0 ? nullptr : &syms_[static_cast<std::size_t>(i)];
  }
  // Count the message; messages are numbered as in PassiveSim.
  [[nodiscard]] Sym* next(std::uint64_t ts, Locate l) {
    ++msg_;
    Sym* s = sym(l);
    if (s != nullptr) {
      ++s->msgs;
      expire(*s, ts);
    }
    return s;
  }

  void insert(std::uint64_t ts, Sym& s, OrderRef ref, Side side, Shares n, Price p) {
    orders_.emplace(ref, Ord{side, p, n, ts});
    Level& lv = side_of(s, side)[rank(side, p)];
    ++lv.orders;
    lv.refs ^= ref;
  }

  void traded(std::uint64_t ts, Locate l, OrderRef ref, Shares n, char type) {
    Sym* s = next(ts, l);
    const auto it = orders_.find(ref);
    if (s == nullptr || it == orders_.end()) {
      return;
    }
    const Ord x = it->second;
    const Shares v = std::min(n, x.shares);
    if (type == 'E') {
      finish_if(
          *s, [&](const Episode& e) { return e.ghost && e.side == x.side && better(e.side, e.price, x.price); },
          Fate::through, ts, msg_, v);
      s->last_exec[x.side == Side::buy ? 0 : 1] = {ts, s->msgs, x.price};
    }
    finish_if(
        *s, [&](const Episode& e) { return !e.ghost && e.ref == ref; }, type == 'E' ? Fate::executed : Fate::executed_c,
        ts, msg_, v);
    shrink(ts, *s, ref, v, type);
  }

  void withdrawn(std::uint64_t ts, Sym& s, OrderRef ref, Shares n) {
    finish_if(s, [&](const Episode& e) { return !e.ghost && e.ref == ref; }, Fate::withdrawn, ts, msg_, n);
  }

  // A new order, or one moved to a new price, reaches the book.
  void arrived(std::uint64_t ts, Sym& s, Side side, Shares n, Price p) {
    finish_if(s, [&](const Episode& e) { return e.side == side && e.price == p; }, Fate::joined, ts, msg_, n);
    finish_if(
        s, [&](const Episode& e) { return e.side == side && better(side, p, e.price); }, Fate::improved, ts, msg_, n);
    const LastExec& x = s.last_exec[side == Side::buy ? 1 : 0];
    for (Episode& e : s.live) {
      if (e.ghost && e.side != side && !better(side, e.price, p) && x.price != 0 && !better(e.side, p, x.price)) {
        e.since_exec = ts - x.ts;
        e.msgs_since_exec = s.msgs - x.msg - 1;
      }
    }
    finish_if(
        s, [&](const Episode& e) { return e.ghost && e.side != side && !better(side, e.price, p); }, Fate::lock, ts,
        msg_, n);
  }

  // n shares of an order leave its level; if that was the best level, see who is left.
  void shrink(std::uint64_t ts, Sym& s, OrderRef ref, Shares n, char type) {
    const auto it = orders_.find(ref);
    const Ord x = it->second;
    if (n < x.shares) {
      it->second.shares -= n;
      return;
    }
    orders_.erase(it);
    Levels& m = side_of(s, x.side);
    const auto lv = m.find(rank(x.side, x.price));
    const bool was_best = lv == m.begin();
    --lv->second.orders;
    lv->second.refs ^= ref;
    const std::uint32_t left = lv->second.orders;
    const OrderRef last = lv->second.refs;
    if (left == 0) {
      m.erase(lv);
    }
    if (!was_best || left > 1 || !s.trading || ts < o_.start_ns || ts >= o_.end_ns) {
      return;
    }
    Episode e;
    e.ghost = left == 0;
    e.locate = s.locate;
    e.side = x.side;
    e.price = x.price;
    e.start_ts = ts;
    e.start_msg = msg_;
    e.cause = type;
    e.opposite = best(s, other(x.side));
    const auto after = left == 0 ? m.begin() : std::next(m.begin());
    e.behind = after == m.end() ? 0 : static_cast<Price>(x.side == Side::buy ? -after->first : after->first);
    if (!e.ghost) {
      const Ord& r = orders_.at(last);
      e.ref = last;
      e.shares = r.shares;
      e.born_ts = r.born;
    }
    s.live.push_back(e);
  }

  void expire(Sym& s, std::uint64_t ts) {
    for (std::size_t i = 0; i < s.live.size();) {
      const Episode& e = s.live[i];
      if (ts > e.start_ts + o_.horizon_ns) {
        close(s, i, Fate::timeout, e.start_ts + o_.horizon_ns, 0, 0);
      } else {
        ++i;
      }
    }
  }
  template <class Pred>
  void finish_if(Sym& s, Pred which, Fate fate, std::uint64_t ts, std::uint64_t msg, Shares n) {
    for (std::size_t i = 0; i < s.live.size();) {
      if (which(s.live[i])) {
        close(s, i, fate, ts, msg, n);
      } else {
        ++i;
      }
    }
  }
  void close(Sym& s, std::size_t i, Fate fate, std::uint64_t ts, std::uint64_t msg, Shares n) {
    Episode e = s.live[i];
    s.live.erase(s.live.begin() + static_cast<std::ptrdiff_t>(i));
    e.fate = fate;
    e.end_ts = ts;
    e.end_msg = msg;
    e.end_shares = n;
    if (sink_) {
      sink_(e);
    } else {
      done_.push_back(e);
    }
  }

  LoneOptions o_;
  std::function<void(const Episode&)> sink_;
  std::array<std::int32_t, 65536> slot_of_{};
  std::vector<Sym> syms_;
  std::unordered_map<OrderRef, Ord> orders_;
  std::vector<Episode> done_;
  std::uint64_t msg_ = 0;
};

}  // namespace itchbook::passive
