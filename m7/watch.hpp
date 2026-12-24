#pragma once
// Watch: how much warning a resting order gets (M7, docs/src/m7_cancel.md).
//
// Follows the same hypothetical orders as M6's PassiveSim, one buy at the best
// bid and one sell at the best ask at every decision time, and records what a
// cancel rule would need:
//   - the imbalance I at the best prices, from the order's side, when it joins;
//   - the first moment I is below each threshold while the order's life lasts,
//     whether or not the order has been filled by then (the moment it joins, if
//     I is below already);
//   - the first moment its own level is below each fraction of its starting
//     size, for a control that looks at nothing else;
//   - every partial fill, under the strict, checked and lock rules, with the
//     quotes 1 and 5 seconds after it;
//   - how long the order's own level had been below half its starting size when
//     the first checked fill came.
// Nothing is cancelled here. The replayed book does not depend on a simulated
// order, so a cancel that works at time c is the same as ignoring the fills
// after c, and the analysis does that for any threshold and delay.
//
// This is a second implementation of M6's fill rules on purpose: it shares no
// code with passive/simulator.hpp, and its fills must equal M6's exactly.
//
//   I = (Q_same - Q_other) / (Q_same + Q_other)
//
// with Q the displayed shares at the best price of each side. While a better
// price stands on the order's own side, I is not updated. If the order's level
// is empty and no better price stands there, I is -1. I is read as the book
// stands at the end of a nanosecond, never between two messages that carry the
// same time.
//
// It also counts what real orders do (Q3). When I first falls below zero, how
// many of the real orders then at that price are gone by their owner's choice
// within 10 us to 100 ms? And, for comparison, after moments in the life of
// such orders at which I had not turned: half a second into each second of it.
// Both are kept apart by the age of the simulated order, and the turns also by
// what the book did in that nanosecond.

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <deque>
#include <functional>
#include <initializer_list>
#include <limits>
#include <queue>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

#include "itchbook/book/fast_book.hpp"
#include "itchbook/book/ref_index.hpp"
#include "itchbook/book/types.hpp"

namespace itchbook::m7 {

using book::Locate;
using book::OrderRef;
using book::Price;
using book::Shares;
using book::Side;

inline constexpr std::uint64_t kSec = 1'000'000'000ULL;
inline constexpr Price kTick = 100;
inline constexpr std::array<double, 4> kThreshold = {0.0, -0.25, -0.5, -0.75};
// An order's own level, as eighths of its size when the order joined. The last one means empty.
inline constexpr std::array<std::int64_t, 9> kEighths = {8, 7, 6, 5, 4, 3, 2, 1, 0};
inline constexpr std::array<std::uint64_t, 2> kAfter = {kSec, 5 * kSec};
inline constexpr std::array<std::uint64_t, 5> kWindow = {10'000, 100'000, 1'000'000, 10'000'000, 100'000'000};

enum Rules : std::uint8_t { kStrict, kChecked, kLock };
inline constexpr std::array<char, 3> kRulesCode = {'S', 'C', 'L'};

enum class End : std::uint8_t { expired, rejected, halted };
inline constexpr std::array<const char*, 3> kEndName = {"expired", "rejected", "halted"};

struct Bbo {
  Price bid = 0;
  Price ask = 0;
  bool trading = false;
};

struct Part {
  Rules rules;
  std::uint64_t ts;
  Shares shares;
  std::array<Bbo, kAfter.size()> after;  // the quotes 1 and 5 seconds later
};

struct Watched {
  Locate locate = 0;
  Side side = Side::buy;
  Price price = 0;
  Shares shares = 0;
  std::uint64_t decided = 0;
  Bbo at_decision;
  Bbo at_exit;
  End end = End::expired;
  std::uint64_t ahead0 = 0;
  bool at_best = false;  // on joining, its level was the best on its side
  double i0 = 0;         // imbalance on joining, if at_best
  std::array<std::uint64_t, kThreshold.size()> turned{};  // 0 = never
  std::array<std::uint64_t, kEighths.size()> low{};       // 0 = never
  std::uint64_t thin_since = 0;  // when its level last fell below half of ahead0, before the first checked fill
  std::vector<Part> parts;
};

// Why a moment was chosen to look at the real orders. The first three are turns
// of the signal: in that nanosecond a trade took shares from the order's own
// level; if not, an owner withdrew some; or neither, so the change was elsewhere.
enum Why : std::uint8_t { kTrade, kCancel, kOther, kCalm };
inline constexpr std::array<const char*, 4> kWhyName = {"trade", "cancel", "other", "calm"};
inline constexpr std::size_t kAges = 5;  // whole seconds since the simulated order joined

struct Reaction {
  std::uint64_t moments = 0;
  std::uint64_t empty = 0;  // nobody was left at the price
  std::uint64_t orders = 0;
  std::array<std::uint64_t, kWindow.size()> cancelled{};
  std::array<std::uint64_t, kWindow.size()> executed{};
};
using Reactions = std::array<std::array<Reaction, kAges>, kWhyName.size()>;

struct Options {
  std::vector<std::string> symbols;
  std::uint64_t start_ns = 36'000 * kSec;
  std::uint64_t end_ns = 57'300 * kSec;
  std::uint64_t spacing_ns = 5 * kSec;
  std::uint64_t life_ns = 5 * kSec;
  std::uint64_t latency_ns = 1'000'000;
  Shares shares = 100;
  std::function<void(const Watched&)> on_order;
};

class Watch {
 public:
  explicit Watch(Options o) : o_(std::move(o)) {
    if (o_.start_ns < o_.end_ns) {
      due_.push({o_.start_ns, Do::decide, o_.start_ns});
    }
    slot_.fill(-1);
    syms_.resize(o_.symbols.size());
  }

  void directory(Locate l, std::string_view symbol) {
    for (std::size_t i = 0; i < o_.symbols.size(); ++i) {
      if (o_.symbols[i] == symbol) {
        slot_[l] = static_cast<std::int32_t>(i);
        syms_[i].locate = l;
        syms_[i].seen = true;
      }
    }
  }
  void trading_state(std::uint64_t ts, Locate l, bool trading) {
    advance(ts);
    if (Sym* s = sym(l)) {
      s->trading = trading;
      if (!trading) {
        for (Live& w : s->live) {
          if (w.resting) {
            w.resting = false;
            w.rec.end = End::halted;
          }
        }
      }
    }
  }

  void add(std::uint64_t ts, Locate l, OrderRef ref, char side_c, Shares n, Price p) {
    if (Sym* s = begin(ts, l)) {
      if ((side_c == 'B' || side_c == 'S') && index_.find(ref) == book::kNoSlot) {
        const Side side = side_c == 'B' ? Side::buy : Side::sell;
        arrived(ts, *s, side, n, p);
        index_.insert(ref, store({seq_++, p, n, side}));
      }
      book_.add(l, ref, side_c, n, p);
    }
  }
  void execute(std::uint64_t ts, Locate l, OrderRef ref, Shares n) {
    if (Sym* s = begin(ts, l)) {
      if (const std::uint32_t i = index_.find(ref); i != book::kNoSlot) {
        const Real x = real_[i];
        const Shares v = std::min(n, x.shares);
        for (Live& w : s->live) {
          if (!w.resting || w.rec.side != x.side) {
            continue;
          }
          if (w.rec.price == x.price) {
            w.traded = true;
            if (x.seq < w.seq) {
              w.ahead -= v;
            } else if (w.ahead == 0) {
              fill(ts, *s, w, {kStrict, kChecked, kLock}, v);
            }
            w.level -= v;
            if (w.level == 0) {
              fill(ts, *s, w, {kChecked}, w.rec.shares);
            }
          } else if (before(x.side, w.rec.price, x.price) && w.ahead == 0) {
            fill(ts, *s, w, {kStrict, kChecked, kLock}, v);
          }
        }
        taken(ts, *s, x, v);
        shrink(i, ref, v);
      }
      book_.execute(l, ref, n);
    }
  }
  void execute_with_price(std::uint64_t ts, Locate l, OrderRef ref, Shares n) {
    if (Sym* s = begin(ts, l)) {
      if (const std::uint32_t i = index_.find(ref); i != book::kNoSlot) {
        const Shares v = std::min(n, real_[i].shares);
        left(*s, real_[i], v, true);
        taken(ts, *s, real_[i], v);
        shrink(i, ref, v);
      }
      book_.execute(l, ref, n);
    }
  }
  void cancel(std::uint64_t ts, Locate l, OrderRef ref, Shares n) {
    if (Sym* s = begin(ts, l)) {
      if (const std::uint32_t i = index_.find(ref); i != book::kNoSlot) {
        const Shares v = std::min(n, real_[i].shares);
        left(*s, real_[i], v);
        if (v == real_[i].shares) {
          withdrawn(ts, *s, real_[i]);
        }
        shrink(i, ref, v);
      }
      book_.cancel(l, ref, n);
    }
  }
  void remove(std::uint64_t ts, Locate l, OrderRef ref) {
    if (Sym* s = begin(ts, l)) {
      if (const std::uint32_t i = index_.find(ref); i != book::kNoSlot) {
        left(*s, real_[i], real_[i].shares);
        withdrawn(ts, *s, real_[i]);
        drop(i, ref);
      }
      book_.remove(l, ref);
    }
  }
  void replace(std::uint64_t ts, Locate l, OrderRef old_ref, OrderRef new_ref, Shares n, Price p) {
    if (Sym* s = begin(ts, l)) {
      const std::uint32_t i = index_.find(old_ref);
      if (i != book::kNoSlot && (new_ref == old_ref || index_.find(new_ref) == book::kNoSlot)) {
        const Real x = real_[i];
        left(*s, x, x.shares);
        if (p != x.price || n == 0) {
          withdrawn(ts, *s, x);
        }
        drop(i, old_ref);
        if (n > 0) {
          if (p == x.price) {
            for (Live& w : s->live) {
              if (w.resting && w.rec.side == x.side && w.rec.price == p) {
                w.level += n;
              }
            }
          } else {
            arrived(ts, *s, x.side, n, p);
          }
          index_.insert(new_ref, store({seq_++, p, n, x.side}));
        }
      }
      book_.replace(l, old_ref, new_ref, n, p);
    }
  }
  // A hidden order traded: proof that a seller went below p, if it was below.
  void hidden(std::uint64_t ts, Locate l, Shares n, Price p) {
    if (Sym* s = begin(ts, l)) {
      for (Live& w : s->live) {
        if (w.resting && w.ahead == 0 && before(w.rec.side, w.rec.price, p)) {
          fill(ts, *s, w, {kStrict, kChecked, kLock}, n);
        }
      }
    }
  }
  void finish() { advance(std::numeric_limits<std::uint64_t>::max()); }

  [[nodiscard]] bool seen(std::size_t i) const { return syms_[i].seen; }
  [[nodiscard]] Locate locate(std::size_t i) const { return syms_[i].locate; }
  [[nodiscard]] const Reactions& reactions(std::size_t i) const { return syms_[i].react; }

 private:
  struct Real {
    std::uint64_t seq;
    Price price;
    Shares shares;
    Side side;
  };
  struct Live {
    Watched rec;
    bool joined = false;
    bool resting = false;  // in the queue; its trigger is still watched after a fill, but not after this
    std::uint64_t joined_at = 0;
    std::uint64_t seq = 0;
    std::int64_t ahead = 0;
    std::int64_t level = 0;  // displayed shares at its price
    std::uint64_t thin = 0;  // since when the level has been below half of ahead0; 0 = it is not
    bool thin_done = false;
    bool traded = false;  // since I was last read, a trade took shares from its level
    bool withdrawn = false;  // or an owner did
    std::array<Shares, 3> filled{};
  };
  struct Follow {
    std::uint64_t at;
    std::uint64_t seq;  // real orders with a smaller number were there
    Side side;
    Price price;
    Reaction* into;
  };
  // Things that happen at a set moment. At one moment they happen in this order.
  enum class Do : std::uint8_t { join, calm, mark, leave, settle, decide };
  struct Due {
    std::uint64_t at;
    Do what;
    std::uint64_t decided;  // the decision it belongs to
    std::uint32_t sym = 0;  // mark only: which stock, side, part and quote
    Side side = Side::buy;
    std::uint32_t part = 0;
    std::uint32_t k = 0;
    bool operator>(const Due& o) const { return at != o.at ? at > o.at : what > o.what; }
  };
  struct Sym {
    Locate locate = 0;
    bool seen = false;
    bool trading = false;
    bool touched = false;  // a message since I was last read
    std::vector<Live> live;
    std::deque<Follow> follow;
    Reactions react{};
  };

  // Price a is served before price b on this side.
  [[nodiscard]] static bool before(Side s, Price a, Price b) { return s == Side::buy ? a > b : a < b; }
  // An order on side s at price a would trade with an opposite one at price b.
  [[nodiscard]] static bool meets(Side s, Price a, Price b) { return a == b || before(s, a, b); }
  [[nodiscard]] static Side opposite(Side s) { return s == Side::buy ? Side::sell : Side::buy; }
  [[nodiscard]] Sym* sym(Locate l) {
    const std::int32_t i = slot_[l];
    return i < 0 ? nullptr : &syms_[static_cast<std::size_t>(i)];
  }
  [[nodiscard]] Bbo bbo(const Sym& s) const {
    Bbo q;
    if (const auto b = book_.best(s.locate, Side::buy)) {
      q.bid = b->price;
    }
    if (const auto a = book_.best(s.locate, Side::sell)) {
      q.ask = a->price;
    }
    q.trading = s.trading;
    return q;
  }

  // ---- time -----------------------------------------------------------------
  // A moment t means: after every message stamped t or earlier.
  Sym* begin(std::uint64_t ts, Locate l) {
    advance(ts);
    Sym* s = sym(l);
    if (s != nullptr) {
      s->touched = true;
    }
    return s;
  }
  void advance(std::uint64_t ts) {
    if (ts <= now_) {
      return;
    }
    for (Sym& s : syms_) {
      if (s.touched) {
        look(s, now_);
        s.touched = false;
      }
    }
    while (!due_.empty() && due_.top().at < ts) {
      const Due d = due_.top();
      due_.pop();
      switch (d.what) {
        case Do::join:
          join(d.at, d.decided);
          break;
        case Do::calm:
          calm(d.at, d.decided);
          break;
        case Do::mark:
          mark(d);
          break;
        case Do::leave:
          leave(d.decided);
          break;
        case Do::settle:
          settle(d.decided);
          break;
        case Do::decide:
          decide(d.at);
          break;
      }
    }
    now_ = ts;
  }

  void decide(std::uint64_t t) {
    for (Sym& s : syms_) {
      const Bbo q = s.seen ? bbo(s) : Bbo{};
      if (!q.trading || q.bid == 0 || q.ask <= q.bid) {
        continue;
      }
      for (const Side side : {Side::buy, Side::sell}) {
        Live w;
        w.rec.locate = s.locate;
        w.rec.side = side;
        w.rec.price = side == Side::buy ? q.bid : q.ask;
        w.rec.shares = o_.shares;
        w.rec.decided = t;
        w.rec.at_decision = q;
        s.live.push_back(w);
      }
    }
    const std::uint64_t joins = t + o_.latency_ns;
    due_.push({joins, Do::join, t});
    for (std::uint64_t age = kSec / 2; age < kAges * kSec && joins + age < t + o_.life_ns; age += kSec) {
      due_.push({joins + age, Do::calm, t});
    }
    due_.push({t + o_.life_ns, Do::leave, t});
    due_.push({t + o_.life_ns + kAfter.back(), Do::settle, t});
    if (t + o_.spacing_ns < o_.end_ns) {
      due_.push({t + o_.spacing_ns, Do::decide, t + o_.spacing_ns});
    }
  }
  void join(std::uint64_t t, std::uint64_t decided) {
    for (Sym& s : syms_) {
      for (Live& w : s.live) {
        if (w.rec.decided != decided || w.joined) {
          continue;
        }
        w.joined = true;
        const auto own = book_.best(s.locate, w.rec.side);
        const auto opp = book_.best(s.locate, opposite(w.rec.side));
        if (!s.trading || (opp && meets(w.rec.side, w.rec.price, opp->price))) {
          w.rec.end = End::rejected;
          continue;
        }
        w.resting = true;
        w.joined_at = t;
        w.seq = seq_++;
        for (const book::LevelInfo& lv : book_.levels(s.locate, w.rec.side)) {
          if (lv.price == w.rec.price) {
            w.rec.ahead0 = lv.shares;
          }
          if (!before(w.rec.side, lv.price, w.rec.price)) {
            break;
          }
        }
        w.ahead = w.level = static_cast<std::int64_t>(w.rec.ahead0);
        w.rec.at_best = own && own->price == w.rec.price;
        if (w.rec.at_best) {
          w.rec.i0 = imbalance(own->shares, opp ? opp->shares : 0);
        }
        measure(t, w);
        judge(s, t, w);  // the signal may be against it already
      }
    }
  }
  void calm(std::uint64_t t, std::uint64_t decided) {
    for (Sym& s : syms_) {
      for (Live& w : s.live) {
        const auto own = book_.best(s.locate, w.rec.side);
        if (w.rec.decided == decided && w.resting && counted(w) && w.rec.turned[0] == 0 && own &&
            own->price == w.rec.price) {
          follow(s, t, w, kCalm);
        }
      }
    }
  }
  void mark(const Due& d) {
    Sym& s = syms_[d.sym];
    for (Live& w : s.live) {
      if (w.rec.decided == d.decided && w.rec.side == d.side) {
        w.rec.parts[d.part].after[d.k] = bbo(s);
      }
    }
  }
  void leave(std::uint64_t decided) {
    for (Sym& s : syms_) {
      for (Live& w : s.live) {
        if (w.rec.decided == decided) {
          w.resting = false;
          w.rec.at_exit = bbo(s);
        }
      }
    }
  }
  // Every quote the order needed has been read.
  void settle(std::uint64_t decided) {
    for (Sym& s : syms_) {
      for (std::size_t i = 0; i < s.live.size();) {
        if (s.live[i].rec.decided == decided) {
          o_.on_order(s.live[i].rec);
          s.live.erase(s.live.begin() + static_cast<std::ptrdiff_t>(i));
        } else {
          ++i;
        }
      }
    }
  }

  // ---- the signal --------------------------------------------------------------
  [[nodiscard]] static double imbalance(std::uint64_t same, std::uint64_t other) {
    const auto a = static_cast<double>(same);
    const auto b = static_cast<double>(other);
    return (a - b) / (a + b);
  }
  // The orders the study is about: the signal was on their side when they joined.
  [[nodiscard]] static bool counted(const Live& w) {
    return w.rec.at_best && w.rec.i0 > 0 && w.rec.at_decision.ask - w.rec.at_decision.bid == kTick;
  }
  // Read the book of s as it stands at the end of moment t.
  void look(Sym& s, std::uint64_t t) {
    for (Live& w : s.live) {
      if (!w.resting) {
        continue;
      }
      if (2 * w.level >= static_cast<std::int64_t>(w.rec.ahead0)) {
        w.thin = 0;
      } else if (w.thin == 0) {
        w.thin = t;
      }
      measure(t, w);
      judge(s, t, w);
      w.traded = w.withdrawn = false;
    }
  }
  // Is its level below a fraction of its starting size for the first time?
  static void measure(std::uint64_t t, Live& w) {
    for (std::size_t k = 0; k < kEighths.size(); ++k) {
      const bool below = w.level == 0 || 8 * w.level < kEighths[k] * static_cast<std::int64_t>(w.rec.ahead0);
      if (w.rec.low[k] == 0 && below) {
        w.rec.low[k] = t;
      }
    }
  }
  // Has I fallen below a threshold for the first time?
  void judge(Sym& s, std::uint64_t t, Live& w) {
    const auto own = book_.best(s.locate, w.rec.side);
    if (own && before(w.rec.side, own->price, w.rec.price)) {
      return;  // a better price stands on its side
    }
    double i = -1;
    if (own && own->price == w.rec.price) {
      const auto opp = book_.best(s.locate, opposite(w.rec.side));
      i = imbalance(own->shares, opp ? opp->shares : 0);
    }
    for (std::size_t k = 0; k < kThreshold.size(); ++k) {
      if (w.rec.turned[k] == 0 && i < kThreshold[k]) {
        w.rec.turned[k] = t;
        if (k == 0 && counted(w)) {
          follow(s, t, w, w.traded ? kTrade : w.withdrawn ? kCancel : kOther);
        }
      }
    }
  }

  // ---- fills ----------------------------------------------------------------------
  void fill(std::uint64_t ts, const Sym& s, Live& w, std::initializer_list<Rules> rules, Shares n) {
    for (const Rules r : rules) {
      const Shares got = std::min(n, w.rec.shares - w.filled[r]);
      if (got == 0) {
        continue;
      }
      if (r == kChecked && !w.thin_done) {
        w.thin_done = true;
        w.rec.thin_since = w.thin == 0 ? ts : w.thin;
      }
      w.filled[r] += got;
      const auto part = static_cast<std::uint32_t>(w.rec.parts.size());
      w.rec.parts.push_back({r, ts, got, {}});
      for (std::uint32_t k = 0; k < kAfter.size(); ++k) {
        due_.push({ts + kAfter[k], Do::mark, w.rec.decided, static_cast<std::uint32_t>(&s - syms_.data()), w.rec.side,
                   part, k});
      }
    }
  }
  void arrived(std::uint64_t ts, Sym& s, Side side, Shares n, Price p) {
    for (Live& w : s.live) {
      if (!w.resting) {
        continue;
      }
      if (w.rec.side == side) {
        w.level += w.rec.price == p ? n : 0;
      } else if (w.ahead == 0 && meets(w.rec.side, w.rec.price, p)) {
        fill(ts, s, w, {kLock}, n);
      }
    }
  }
  // v shares of x left the book without a print at its price.
  static void left(Sym& s, const Real& x, Shares v, bool trade = false) {
    for (Live& w : s.live) {
      if (w.resting && w.rec.side == x.side && w.rec.price == x.price) {
        w.ahead -= x.seq < w.seq ? v : 0;
        w.level -= v;
        (trade ? w.traded : w.withdrawn) = true;
      }
    }
  }

  // ---- real orders after a moment ----------------------------------------------------
  void follow(Sym& s, std::uint64_t t, const Live& w, Why why) {
    Reaction& r = s.react[why][std::min<std::uint64_t>((t - w.joined_at) / kSec, kAges - 1)];
    ++r.moments;
    const auto own = book_.best(s.locate, w.rec.side);
    if (!own || own->price != w.rec.price) {
      ++r.empty;
      return;
    }
    r.orders += own->orders;
    s.follow.push_back({t, seq_, w.rec.side, w.rec.price, &r});
  }
  template <class F>
  static void each(std::uint64_t ts, Sym& s, const Real& x, F&& count) {
    while (!s.follow.empty() && s.follow.front().at + kWindow.back() < ts) {
      s.follow.pop_front();
    }
    for (const Follow& f : s.follow) {
      if (f.side == x.side && f.price == x.price && x.seq < f.seq) {
        for (std::size_t k = 0; k < kWindow.size(); ++k) {
          if (ts - f.at <= kWindow[k]) {
            count(*f.into, k);
          }
        }
      }
    }
  }
  static void withdrawn(std::uint64_t ts, Sym& s, const Real& x) {
    each(ts, s, x, [](Reaction& r, std::size_t k) { ++r.cancelled[k]; });
  }
  static void taken(std::uint64_t ts, Sym& s, const Real& x, Shares v) {
    if (v == x.shares) {
      each(ts, s, x, [](Reaction& r, std::size_t k) { ++r.executed[k]; });
    }
  }

  // ---- real orders ----------------------------------------------------------------------
  std::uint32_t store(const Real& x) {
    if (free_.empty()) {
      real_.push_back(x);
      return static_cast<std::uint32_t>(real_.size() - 1);
    }
    const std::uint32_t i = free_.back();
    free_.pop_back();
    real_[i] = x;
    return i;
  }
  void drop(std::uint32_t i, OrderRef ref) {
    index_.erase(ref);
    free_.push_back(i);
  }
  void shrink(std::uint32_t i, OrderRef ref, Shares n) {
    if (n >= real_[i].shares) {
      drop(i, ref);
    } else {
      real_[i].shares -= n;
    }
  }

  Options o_;
  book::FastBook book_;
  book::PagedRefIndex index_;
  std::vector<Real> real_;
  std::vector<std::uint32_t> free_;
  std::array<std::int32_t, 65536> slot_{};
  std::vector<Sym> syms_;
  std::priority_queue<Due, std::vector<Due>, std::greater<>> due_;
  std::uint64_t now_ = 0;
  std::uint64_t seq_ = 0;
};

}  // namespace itchbook::m7
