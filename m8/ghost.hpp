#pragma once
// Ghosts: hypothetical orders standing at a chosen place in a real queue
// (docs/src/m8_place.md).
//
// A Scene is one moment, side and price. It holds everything about the public
// book that does not depend on the order's place: the imbalance on joining, the
// first time it fell below each threshold, the first time the level fell below
// each fraction of its starting size. A Ghost is an order in that scene behind
// a given part of the queue. It has its own shares ahead and its own fills.
//
// The replayed book does not depend on a ghost. The rules for time, for the
// signal and for fills are M7's (m7/watch.hpp), written again on a book of its
// own that keeps every queue in order: at the back of the queue the two must
// agree exactly.
//
// A place is a gap between two real orders. It is stored as the sequence number
// of the first real order behind the ghost, so whatever is older is ahead.

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <initializer_list>
#include <limits>
#include <map>
#include <queue>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

#include "itchbook/book/ref_index.hpp"
#include "itchbook/book/types.hpp"

namespace itchbook::m8 {

using book::Locate;
using book::OrderRef;
using book::Price;
using book::Shares;
using book::Side;

inline constexpr std::uint64_t kSec = 1'000'000'000ULL;
inline constexpr std::array<double, 4> kThreshold = {0.0, -0.25, -0.5, -0.75};
inline constexpr std::array<std::int64_t, 9> kEighths = {8, 7, 6, 5, 4, 3, 2, 1, 0};
inline constexpr std::array<std::uint64_t, 2> kAfter = {kSec, 5 * kSec};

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

struct Ghost {
  std::uint64_t behind = 0;  // sequence number of the first real order behind it
  std::int64_t ahead0 = 0;   // displayed shares ahead of it on joining
  std::int64_t ahead = 0;
  std::array<Shares, 3> filled{};
  std::uint64_t thin_since = 0;  // when the level last fell below half its start, before the first checked fill
  bool thin_done = false;
  std::vector<Part> parts;
};

struct Scene {
  std::uint32_t sym = 0;
  Locate locate = 0;
  Side side = Side::buy;
  Price price = 0;
  Shares shares = 0;
  std::uint64_t decided = 0;
  std::uint64_t id = 0;
  Bbo at_decision;
  Bbo at_exit;
  End end = End::expired;
  std::int64_t level0 = 0;  // displayed shares at the price on joining
  bool at_best = false;
  double i0 = 0;
  std::array<std::uint64_t, kThreshold.size()> turned{};  // 0 = never
  std::array<std::uint64_t, kEighths.size()> low{};
  std::vector<Ghost> ghosts;
  bool resting = false;
  std::uint64_t thin = 0;  // since when the level has been below half of level0; 0 = it is not
};

struct Options {
  std::vector<std::string> symbols;
  std::uint64_t start_ns = 36'000 * kSec;
  std::uint64_t end_ns = 57'300 * kSec;
  std::uint64_t spacing_ns = 5 * kSec;
  std::uint64_t life_ns = 5 * kSec;
  std::uint64_t latency_ns = 1'000'000;
  Shares shares = 100;
  unsigned places = 4;  // the queue is cut in this many equal parts: places + 1 ghosts, front to back
  bool signal = true;   // read the imbalance and the level's size after every moment; M9 does not need them
  std::function<void(const Scene&)> on_scene;
};

class Ghosts {
 public:
  explicit Ghosts(Options o) : o_(std::move(o)) {
    slot_.fill(-1);
    syms_.resize(o_.symbols.size());
    if (o_.start_ns < o_.end_ns) {
      due_.push({o_.start_ns, Do::decide, 0, 0, 0, 0});
    }
  }
  Ghosts(const Ghosts&) = delete;
  Ghosts& operator=(const Ghosts&) = delete;
  virtual ~Ghosts() = default;

  // ---- messages -------------------------------------------------------------------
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
        for (const std::uint32_t i : s->live) {
          if (pool_[i].resting) {
            pool_[i].resting = false;
            pool_[i].end = End::halted;
          }
        }
      }
    }
  }
  void add(std::uint64_t ts, Locate l, OrderRef ref, char side_c, Shares n, Price p) {
    if (Sym* s = begin(ts, l)) {
      if (n > 0 && (side_c == 'B' || side_c == 'S') && index_.find(ref) == book::kNoSlot) {
        enter(*s, ref, side_c == 'B' ? Side::buy : Side::sell, n, p);
        arrived(ts, *s, side_c == 'B' ? Side::buy : Side::sell, n, p);
      }
    }
  }
  void execute(std::uint64_t ts, Locate l, OrderRef ref, Shares n) {
    Sym* s = begin(ts, l);
    const std::uint32_t i = s != nullptr ? index_.find(ref) : book::kNoSlot;
    if (i == book::kNoSlot) {
      return;
    }
    const Real x = real_[i];
    const Shares v = std::min(n, x.shares);
    const bool emptied = reduce(*s, ref, i, v);
    for (const std::uint32_t k : s->live) {
      Scene& c = pool_[k];
      if (!c.resting || c.side != x.side) {
        continue;
      }
      if (c.price == x.price) {
        for (Ghost& g : c.ghosts) {
          if (x.seq < g.behind) {
            g.ahead -= v;
          } else if (g.ahead == 0) {
            fill(ts, c, g, {kStrict, kChecked, kLock}, v);
          }
          if (emptied) {  // a trade took the whole level, so it would have reached us
            fill(ts, c, g, {kChecked}, c.shares);
          }
        }
      } else if (better(c.side, c.price, x.price)) {  // it traded beyond our price
        for (Ghost& g : c.ghosts) {
          if (g.ahead == 0) {
            fill(ts, c, g, {kStrict, kChecked, kLock}, v);
          }
        }
      }
    }
  }
  // Traded, but not at the displayed price: the shares are gone and no print counts for us.
  void execute_with_price(std::uint64_t ts, Locate l, OrderRef ref, Shares n) { withdraw(ts, l, ref, n, true); }
  void cancel(std::uint64_t ts, Locate l, OrderRef ref, Shares n) { withdraw(ts, l, ref, n, false); }
  void remove(std::uint64_t ts, Locate l, OrderRef ref) {
    withdraw(ts, l, ref, std::numeric_limits<Shares>::max(), false);
  }
  void replace(std::uint64_t ts, Locate l, OrderRef old_ref, OrderRef new_ref, Shares n, Price p) {
    Sym* s = begin(ts, l);
    const std::uint32_t i = s != nullptr ? index_.find(old_ref) : book::kNoSlot;
    if (i == book::kNoSlot || (new_ref != old_ref && index_.find(new_ref) != book::kNoSlot)) {
      return;
    }
    const Real x = real_[i];
    if (p != x.price || n == 0) {
      withdrawing(ts, *s, old_ref, i);
    }
    gone(*s, x, x.shares);
    reduce(*s, old_ref, i, x.shares);
    if (n > 0) {
      enter(*s, new_ref, x.side, n, p);
      if (p != x.price) {
        arrived(ts, *s, x.side, n, p);
      }
    }
  }
  // A hidden order traded at p. If that is beyond our price, the seller would have met us first.
  void hidden(std::uint64_t ts, Locate l, Shares n, Price p) {
    if (Sym* s = begin(ts, l)) {
      for (const std::uint32_t k : s->live) {
        Scene& c = pool_[k];
        if (c.resting && better(c.side, c.price, p)) {
          for (Ghost& g : c.ghosts) {
            if (g.ahead == 0) {
              fill(ts, c, g, {kStrict, kChecked, kLock}, n);
            }
          }
        }
      }
    }
  }
  void finish() { advance(std::numeric_limits<std::uint64_t>::max()); }

  [[nodiscard]] bool seen(std::size_t i) const { return syms_[i].seen; }

 protected:  // M9 opens its own scenes (m9/cancels.hpp)
  static constexpr std::uint32_t kNil = UINT32_MAX;
  struct Real {
    std::uint64_t seq;
    Price price;
    Shares shares;
    Side side;
    std::uint32_t prev;
    std::uint32_t next;
  };
  struct Level {
    std::int64_t shares = 0;
    std::uint32_t head = kNil;
    std::uint32_t tail = kNil;
  };
  // One side of a book, best price first.
  using Book = std::map<std::int64_t, Level>;
  // Things that happen at a set moment. At one moment they happen in this order.
  enum class Do : std::uint8_t { join, mark, leave, settle, decide };
  struct Due {
    std::uint64_t at;
    Do what;
    std::uint64_t id;     // scenes of one moment keep the order they were made in
    std::uint32_t scene;  // slot in pool_
    std::uint32_t ghost;
    std::uint32_t part;  // twice the part's number, plus which quote
    bool operator>(const Due& o) const {
      return at != o.at ? at > o.at : what != o.what ? what > o.what : id > o.id;
    }
  };
  struct Sym {
    Locate locate = 0;
    bool seen = false;
    bool trading = false;
    bool touched = false;  // a message since the signal was last read
    std::array<Book, 2> book;
    std::vector<std::uint32_t> live;
  };

  [[nodiscard]] static std::size_t at(Side s) { return s == Side::buy ? 0 : 1; }
  [[nodiscard]] static std::int64_t key(Side s, Price p) {
    return s == Side::buy ? -static_cast<std::int64_t>(p) : static_cast<std::int64_t>(p);
  }
  [[nodiscard]] static Price price(std::int64_t k) { return static_cast<Price>(k < 0 ? -k : k); }
  // Price a is served before price b on this side.
  [[nodiscard]] static bool better(Side s, Price a, Price b) { return s == Side::buy ? a > b : a < b; }
  [[nodiscard]] static Side opposite(Side s) { return s == Side::buy ? Side::sell : Side::buy; }
  [[nodiscard]] Sym* sym(Locate l) {
    const std::int32_t i = slot_[l];
    return i < 0 ? nullptr : &syms_[static_cast<std::size_t>(i)];
  }
  [[nodiscard]] static const Level* level(const Sym& s, Side side, Price p) {
    const Book& b = s.book[at(side)];
    const auto it = b.find(key(side, p));
    return it == b.end() ? nullptr : &it->second;
  }
  [[nodiscard]] static Bbo bbo(const Sym& s) {
    const Book& bids = s.book[0];
    const Book& asks = s.book[1];
    return {bids.empty() ? 0 : price(bids.begin()->first), asks.empty() ? 0 : price(asks.begin()->first), s.trading};
  }
  // Displayed shares at the best price; 0 for an empty side.
  [[nodiscard]] static std::int64_t best(const Sym& s, Side side) {
    const Book& b = s.book[at(side)];
    return b.empty() ? 0 : b.begin()->second.shares;
  }

  // ---- time -----------------------------------------------------------------------------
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
      if (s.touched && o_.signal) {
        for (const std::uint32_t i : s.live) {
          if (pool_[i].resting) {
            look(s, pool_[i], now_);
          }
        }
      }
      s.touched = false;
    }
    while (!due_.empty() && due_.top().at < ts) {
      const Due d = due_.top();
      due_.pop();
      if (d.what == Do::decide) {
        decide(d.at);
        continue;
      }
      Scene& c = pool_[d.scene];
      if (d.what == Do::join) {
        join(d.at, c);
      } else if (d.what == Do::mark) {
        c.ghosts[d.ghost].parts[d.part / 2].after[d.part % 2] = bbo(syms_[c.sym]);
      } else if (d.what == Do::leave) {
        c.resting = false;
        c.at_exit = bbo(syms_[c.sym]);
      } else {
        settle(d.scene);
      }
    }
    now_ = ts;
  }
  virtual void decide(std::uint64_t t) {
    for (std::size_t i = 0; i < syms_.size(); ++i) {
      const Sym& s = syms_[i];
      const Bbo q = bbo(s);
      if (!s.seen || !q.trading || q.bid == 0 || q.ask <= q.bid) {
        continue;
      }
      for (const Side side : {Side::buy, Side::sell}) {
        const std::uint32_t k = open(static_cast<std::uint32_t>(i), side, side == Side::buy ? q.bid : q.ask, t);
        due_.push({t + o_.latency_ns, Do::join, pool_[k].id, k, 0, 0});
      }
    }
    if (t + o_.spacing_ns < o_.end_ns) {
      due_.push({t + o_.spacing_ns, Do::decide, 0, 0, 0, 0});
    }
  }
  std::uint32_t open(std::uint32_t i, Side side, Price p, std::uint64_t t) {
    std::uint32_t k = 0;
    if (unused_.empty()) {
      k = static_cast<std::uint32_t>(pool_.size());
      pool_.emplace_back();
    } else {
      k = unused_.back();
      unused_.pop_back();
      pool_[k] = Scene{};
    }
    Scene& c = pool_[k];
    c.sym = i;
    c.locate = syms_[i].locate;
    c.side = side;
    c.price = p;
    c.shares = o_.shares;
    c.decided = t;
    c.id = next_id_++;
    c.at_decision = bbo(syms_[i]);
    c.ghosts.resize(o_.places + 1);
    syms_[i].live.push_back(k);
    due_.push({t + o_.life_ns, Do::leave, c.id, k, 0, 0});
    due_.push({t + o_.life_ns + kAfter.back(), Do::settle, c.id, k, 0, 0});
    return k;
  }
  void join(std::uint64_t t, Scene& c) {
    const Sym& s = syms_[c.sym];
    const Book& own = s.book[at(c.side)];
    const Book& opp = s.book[at(opposite(c.side))];
    if (!s.trading || (!opp.empty() && !better(c.side, price(opp.begin()->first), c.price))) {
      c.end = End::rejected;
      return;
    }
    c.resting = true;
    const Level* lv = level(s, c.side, c.price);
    c.level0 = lv != nullptr ? lv->shares : 0;
    c.at_best = !own.empty() && own.begin()->first == key(c.side, c.price);
    if (c.at_best) {
      c.i0 = imbalance(c.level0, best(s, opposite(c.side)));
    }
    // Ghost g stands in the first gap with at least g / places of the queue ahead of it.
    std::uint32_t i = lv != nullptr ? lv->head : kNil;
    std::int64_t passed = 0;
    for (std::size_t g = 0; g < c.ghosts.size(); ++g) {
      while (i != kNil && passed * o_.places < static_cast<std::int64_t>(g) * c.level0) {
        passed += real_[i].shares;
        i = real_[i].next;
      }
      c.ghosts[g].behind = i != kNil ? real_[i].seq : seq_;
      c.ghosts[g].ahead = c.ghosts[g].ahead0 = passed;
    }
    measure(t, c, c.level0);
    judge(s, c, t);
  }
  virtual void done(std::uint32_t k) { o_.on_scene(pool_[k]); }
  void settle(std::uint32_t k) {
    done(k);
    std::vector<std::uint32_t>& live = syms_[pool_[k].sym].live;
    live.erase(std::find(live.begin(), live.end(), k));
    unused_.push_back(k);
  }

  // ---- the signal ------------------------------------------------------------------------
  [[nodiscard]] static double imbalance(std::int64_t same, std::int64_t other) {
    const auto a = static_cast<double>(same);
    const auto b = static_cast<double>(other);
    return (a - b) / (a + b);
  }
  // Read the book as it stands at the end of moment t.
  void look(const Sym& s, Scene& c, std::uint64_t t) {
    const Level* lv = level(s, c.side, c.price);
    const std::int64_t now = lv != nullptr ? lv->shares : 0;
    if (2 * now >= c.level0) {
      c.thin = 0;
    } else if (c.thin == 0) {
      c.thin = t;
    }
    measure(t, c, now);
    judge(s, c, t);
  }
  static void measure(std::uint64_t t, Scene& c, std::int64_t now) {
    for (std::size_t k = 0; k < kEighths.size(); ++k) {
      if (c.low[k] == 0 && (now == 0 || 8 * now < kEighths[k] * c.level0)) {
        c.low[k] = t;
      }
    }
  }
  static void judge(const Sym& s, Scene& c, std::uint64_t t) {
    const Book& own = s.book[at(c.side)];
    const std::int64_t mine = key(c.side, c.price);
    if (!own.empty() && own.begin()->first < mine) {
      return;  // a better price stands on its side
    }
    double i = -1;
    if (!own.empty() && own.begin()->first == mine) {
      i = imbalance(own.begin()->second.shares, best(s, opposite(c.side)));
    }
    for (std::size_t k = 0; k < kThreshold.size(); ++k) {
      if (c.turned[k] == 0 && i < kThreshold[k]) {
        c.turned[k] = t;
      }
    }
  }

  // ---- fills -------------------------------------------------------------------------------
  void fill(std::uint64_t ts, const Scene& c, Ghost& g, std::initializer_list<Rules> rules, Shares n) {
    for (const Rules r : rules) {
      const Shares got = std::min(n, c.shares - g.filled[r]);
      if (got == 0) {
        continue;
      }
      if (r == kChecked && !g.thin_done) {
        g.thin_done = true;
        g.thin_since = c.thin == 0 ? ts : c.thin;
      }
      g.filled[r] += got;
      const auto part = static_cast<std::uint32_t>(g.parts.size());
      g.parts.push_back({r, ts, got, {}});
      const auto scene = static_cast<std::uint32_t>(&c - pool_.data());
      const auto ghost = static_cast<std::uint32_t>(&g - c.ghosts.data());
      for (std::uint32_t k = 0; k < kAfter.size(); ++k) {
        due_.push({ts + kAfter[k], Do::mark, c.id, scene, ghost, 2 * part + k});
      }
    }
  }
  // A new order that reaches our price from the other side would have traded with us.
  void arrived(std::uint64_t ts, Sym& s, Side side, Shares n, Price p) {
    for (const std::uint32_t k : s.live) {
      Scene& c = pool_[k];
      if (c.resting && c.side != side && !better(c.side, p, c.price)) {
        for (Ghost& g : c.ghosts) {
          if (g.ahead == 0) {
            fill(ts, c, g, {kLock}, n);
          }
        }
      }
    }
  }
  // v shares of x left the queue without a print at its price.
  void gone(const Sym& s, const Real& x, Shares v) {
    for (const std::uint32_t k : s.live) {
      Scene& c = pool_[k];
      if (c.resting && c.side == x.side && c.price == x.price) {
        for (Ghost& g : c.ghosts) {
          g.ahead -= x.seq < g.behind ? v : 0;
        }
      }
    }
  }
  void withdraw(std::uint64_t ts, Locate l, OrderRef ref, Shares n, bool traded) {
    Sym* s = begin(ts, l);
    const std::uint32_t i = s != nullptr ? index_.find(ref) : book::kNoSlot;
    if (i == book::kNoSlot) {
      return;
    }
    const Shares v = std::min(n, real_[i].shares);
    if (!traded && v == real_[i].shares) {
      withdrawing(ts, *s, ref, i);
    }
    gone(*s, real_[i], v);
    reduce(*s, ref, i, v);
  }
  // Called just before an owner takes a whole order away from its price. Nothing here; M9 uses it.
  virtual void withdrawing(std::uint64_t /*ts*/, Sym& /*s*/, OrderRef /*ref*/, std::uint32_t /*i*/) {}

  // ---- the book -------------------------------------------------------------------------------
  void enter(Sym& s, OrderRef ref, Side side, Shares n, Price p) {
    std::uint32_t i = 0;
    if (free_.empty()) {
      i = static_cast<std::uint32_t>(real_.size());
      real_.emplace_back();
    } else {
      i = free_.back();
      free_.pop_back();
    }
    Level& lv = s.book[at(side)][key(side, p)];
    real_[i] = {seq_++, p, n, side, lv.tail, kNil};
    (lv.tail == kNil ? lv.head : real_[lv.tail].next) = i;
    lv.tail = i;
    lv.shares += n;
    index_.insert(ref, i);
  }
  // Take v shares from an order; returns whether its level is now empty.
  bool reduce(Sym& s, OrderRef ref, std::uint32_t i, Shares v) {
    Real& x = real_[i];
    Book& b = s.book[at(x.side)];
    const auto it = b.find(key(x.side, x.price));
    it->second.shares -= v;
    x.shares -= v;
    if (x.shares == 0) {
      (x.prev == kNil ? it->second.head : real_[x.prev].next) = x.next;
      (x.next == kNil ? it->second.tail : real_[x.next].prev) = x.prev;
      index_.erase(ref);
      free_.push_back(i);
    }
    if (it->second.shares == 0) {
      b.erase(it);
      return true;
    }
    return false;
  }

  Options o_;
  book::PagedRefIndex index_;
  std::vector<Real> real_;
  std::vector<std::uint32_t> free_;
  std::array<std::int32_t, 65536> slot_{};
  std::vector<Sym> syms_;
  std::vector<Scene> pool_;
  std::vector<std::uint32_t> unused_;
  std::priority_queue<Due, std::vector<Due>, std::greater<>> due_;
  std::uint64_t now_ = 0;
  std::uint64_t seq_ = 0;
  std::uint64_t next_id_ = 0;
};

}  // namespace itchbook::m8
