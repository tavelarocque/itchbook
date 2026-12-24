#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <map>
#include <stdexcept>
#include <utility>
#include <vector>

#include <gtest/gtest.h>
#include <rapidcheck.h>
#include <rapidcheck/gtest.h>

#include "itchbook/passive/simulator.hpp"

namespace itchbook::passive {
namespace {

constexpr Locate kSym = 1;
constexpr auto kUni = static_cast<std::size_t>(queue::Model::uniform);
constexpr auto kPess = static_cast<std::size_t>(queue::Model::pessimistic);

// One decision at t = 1000, life 1000, no latency unless a test sets it.
SimOptions options(std::uint64_t latency = 0) {
  SimOptions o;
  o.symbols = {"TEST"};
  o.start_ns = 1000;
  o.end_ns = 1001;
  o.spacing_ns = 1000;
  o.life_ns = 1000;
  o.latency_ns = latency;
  o.shares = 100;
  return o;
}

PassiveSim open_sim(SimOptions o) {
  PassiveSim s(std::move(o));
  s.directory(kSym, "TEST");
  s.trading_state(0, kSym, true);
  return s;
}

// Bid 100 x 300 (refs 1, 2), ask 101 x 300 (ref 3), bid below at 99 x 500 (ref 4).
PassiveSim small_book(SimOptions o = options()) {
  PassiveSim s = open_sim(std::move(o));
  s.add(1, kSym, 1, 'B', 200, 100);
  s.add(2, kSym, 2, 'B', 100, 100);
  s.add(3, kSym, 3, 'S', 300, 101);
  s.add(4, kSym, 4, 'B', 500, 99);
  return s;
}

const Record& of(PassiveSim& s, Side side) {
  for (const Record& r : s.records()) {
    if (r.side == side) {
      return r;
    }
  }
  throw std::runtime_error("no record");
}

TEST(Passive, ReachingTheFrontIsNotAFill) {
  PassiveSim s = small_book();
  s.execute(1100, kSym, 1, 200);
  s.remove(1200, kSym, 2);  // everything ahead has gone; the last of it was cancelled
  s.finish();
  const Record& b = of(s, Side::buy);
  EXPECT_EQ(b.price, 100u);
  EXPECT_EQ(b.ahead0, 300u);
  EXPECT_EQ(b.orders_ahead0, 2u);
  EXPECT_EQ(b.ahead_end, 0);
  EXPECT_EQ(b.status, Status::expired);
  for (const Fill& f : b.fill) {
    EXPECT_EQ(f.filled, 0u);
  }
}

TEST(Passive, ATradeThatEmptiesTheLevelFillsOnlyTheCheckedRules) {
  PassiveSim s = small_book();
  s.execute(1100, kSym, 1, 200);
  s.execute(1200, kSym, 2, 60);  // 40 left: not yet
  s.execute(1300, kSym, 2, 40);  // the last share at 100
  s.finish();
  const Record& b = of(s, Side::buy);
  EXPECT_EQ(b.fill[kChecked].filled, 100u);  // all of V, though the last print was 40
  EXPECT_EQ(b.fill[kChecked].first_ts, 1300u);
  EXPECT_EQ(b.fill[kChecked].rule, Rule::sweep);
  EXPECT_EQ(b.fill[kChecked].before, (Quote{100, 101, true}));
  for (const Variant k : {kStrict, kLock, kWide}) {
    EXPECT_EQ(b.fill[k].filled, 0u);
  }
  EXPECT_EQ(of(s, Side::sell).fill[kChecked].filled, 0u);
}

TEST(Passive, ATradeThatStopsAtVIsNoSweep) {
  PassiveSim s = small_book();
  s.add(1050, kSym, 5, 'B', 400, 100);  // behind V
  s.execute(1100, kSym, 1, 200);
  s.execute(1100, kSym, 2, 100);  // reaches V, but the order behind V is not hit
  s.remove(1200, kSym, 5);        // and later leaves by itself
  s.finish();
  EXPECT_EQ(of(s, Side::buy).ahead_end, 0);
  EXPECT_EQ(of(s, Side::buy).fill[kChecked].filled, 0u);
}

TEST(Passive, ASweepTopsUpAPartialFill) {
  PassiveSim s = small_book();
  s.add(1050, kSym, 5, 'B', 30, 100);
  s.remove(1100, kSym, 1);
  s.remove(1101, kSym, 2);
  s.execute(1200, kSym, 5, 30);  // behind V, and the last order there
  s.finish();
  const Record& b = of(s, Side::buy);
  EXPECT_EQ(b.fill[kStrict].filled, 30u);
  EXPECT_EQ(b.fill[kChecked].filled, 100u);
  EXPECT_EQ(b.fill[kChecked].rule, Rule::behind);
}

TEST(Passive, AnExecutionBehindFillsUpToItsSize) {
  PassiveSim s = small_book();
  s.add(1050, kSym, 5, 'B', 400, 100);  // joins behind V
  s.execute(1100, kSym, 1, 200);
  s.cancel(1110, kSym, 5, 50);  // behind: changes nothing for V
  s.remove(1120, kSym, 2);      // ahead: V is at the front
  s.execute(1200, kSym, 5, 30);
  s.execute(1300, kSym, 5, 200);
  s.finish();
  const Record& b = of(s, Side::buy);
  for (const Fill& f : b.fill) {
    EXPECT_EQ(f.filled, 100u);  // 30, then 70 of the 200
    EXPECT_EQ(f.first_ts, 1200u);
    EXPECT_EQ(f.rule, Rule::behind);
  }
  EXPECT_EQ(b.out_of_order, 0u);
}

TEST(Passive, AnExecutionBehindWithSharesAheadIsCountedNotFilled) {
  PassiveSim s = small_book();
  s.add(1050, kSym, 5, 'B', 400, 100);
  s.execute(1100, kSym, 5, 100);  // out of priority order
  s.finish();
  EXPECT_EQ(of(s, Side::buy).fill[kWide].filled, 0u);
  EXPECT_EQ(of(s, Side::buy).out_of_order, 1u);
}

TEST(Passive, TradesThroughThePriceFill) {
  for (const bool hidden : {false, true}) {
    PassiveSim s = small_book();
    s.remove(1100, kSym, 1);
    s.remove(1101, kSym, 2);
    if (hidden) {
      s.hidden(1200, kSym, 60, 99);
    } else {
      s.execute(1200, kSym, 4, 60);
    }
    s.finish();
    for (const Fill& f : of(s, Side::buy).fill) {
      EXPECT_EQ(f.filled, 60u);
      EXPECT_EQ(f.rule, Rule::through);
    }
  }
}

TEST(Passive, ALockingSellFillsLockAndWideOnly) {
  PassiveSim s = small_book();
  s.remove(1100, kSym, 1);
  s.remove(1101, kSym, 2);
  s.add(1200, kSym, 6, 'S', 70, 100);
  s.finish();
  const Record& b = of(s, Side::buy);
  EXPECT_EQ(b.fill[kStrict].filled, 0u);
  EXPECT_EQ(b.fill[kChecked].filled, 0u);  // cancellations emptied the level, so there is no sweep
  EXPECT_EQ(b.fill[kLock].filled, 70u);
  EXPECT_EQ(b.fill[kLock].rule, Rule::lock);
  EXPECT_EQ(b.fill[kWide].filled, 70u);
}

TEST(Passive, AReplaceToALockingPriceIsAnArrival) {
  PassiveSim s = small_book();
  s.remove(1100, kSym, 1);
  s.remove(1101, kSym, 2);
  s.replace(1200, kSym, 3, 7, 80, 100);  // the sell at 101 moves to 100
  s.finish();
  EXPECT_EQ(of(s, Side::buy).fill[kLock].filled, 80u);
}

TEST(Passive, AHiddenTradeAtThePriceFillsWideOnly) {
  PassiveSim s = small_book();
  s.hidden(1050, kSym, 500, 100);  // shares ahead: displayed orders had priority
  s.remove(1100, kSym, 1);
  s.remove(1101, kSym, 2);
  s.hidden(1200, kSym, 40, 100);
  s.finish();
  const Record& b = of(s, Side::buy);
  EXPECT_EQ(b.fill[kStrict].filled, 0u);
  EXPECT_EQ(b.fill[kChecked].filled, 0u);
  EXPECT_EQ(b.fill[kLock].filled, 0u);
  EXPECT_EQ(b.fill[kWide].filled, 40u);
  EXPECT_EQ(b.fill[kWide].first_ts, 1200u);
}

TEST(Passive, CNeverFillsButMovesTheQueue) {
  PassiveSim s = small_book();
  s.add(1050, kSym, 5, 'B', 400, 100);
  s.execute_with_price(1100, kSym, 1, 200);
  s.execute_with_price(1110, kSym, 2, 100);
  s.execute_with_price(1120, kSym, 5, 100);  // behind V, nothing ahead
  s.execute_with_price(1130, kSym, 4, 100);  // below V
  s.finish();
  const Record& b = of(s, Side::buy);
  EXPECT_EQ(b.ahead_end, 0);
  EXPECT_EQ(b.fill[kWide].filled, 0u);
  EXPECT_EQ(b.fill[kChecked].filled, 0u);
}

TEST(Passive, ASamePriceReplaceAheadGoesToTheBack) {
  PassiveSim s = small_book();
  s.replace(1100, kSym, 1, 8, 200, 100);
  s.execute(1200, kSym, 2, 100);  // only this was still ahead
  s.execute(1300, kSym, 8, 10);   // now behind V
  s.finish();
  EXPECT_EQ(of(s, Side::buy).fill[kStrict].filled, 10u);
  EXPECT_EQ(of(s, Side::buy).fill[kStrict].first_ts, 1300u);
}

TEST(Passive, TheOrderJoinsTheQueueAsItStandsOnArrival) {
  PassiveSim s = small_book(options(50));
  s.add(1050, kSym, 5, 'B', 70, 100);  // at the arrival time: counts as already there
  s.add(1051, kSym, 6, 'B', 90, 100);  // after it
  s.finish();
  EXPECT_EQ(of(s, Side::buy).ahead0, 370u);
  EXPECT_EQ(of(s, Side::buy).orders_ahead0, 3u);
}

TEST(Passive, APostOnlyOrderIsRejectedIfTheMarketMovedOverIt) {
  PassiveSim s = small_book(options(50));
  s.remove(1010, kSym, 1);
  s.remove(1011, kSym, 2);
  s.add(1012, kSym, 6, 'S', 10, 100);
  s.finish();
  EXPECT_EQ(of(s, Side::buy).status, Status::rejected);
  EXPECT_EQ(of(s, Side::buy).fill[kWide].filled, 0u);
  EXPECT_EQ(of(s, Side::sell).status, Status::expired);  // the sell at 101 only lost its place at the touch
  EXPECT_EQ(of(s, Side::buy).at_exit, (Quote{99, 100, true}));
}

TEST(Passive, QuotesAreReadAtTheStatedMoments) {
  SimOptions o = options();
  o.life_ns = 2 * kNsPerSec;
  PassiveSim s = open_sim(o);
  s.add(1, kSym, 1, 'B', 100, 100);
  s.add(2, kSym, 3, 'S', 300, 103);
  s.add(3, kSym, 4, 'B', 500, 98);
  s.add(1000, kSym, 9, 'B', 5, 101);  // at the decision time: included
  s.remove(1001, kSym, 9);            // after it
  s.remove(1002, kSym, 1);
  s.execute(5000, kSym, 4, 500);                       // through V's price; the mid before it is (98, 103)
  s.add(5000 + kNsPerSec / 10, kSym, 10, 'B', 5, 97);  // exactly at the first mark-out
  s.add(5001 + kNsPerSec / 10, kSym, 11, 'B', 5, 99);  // just after it
  s.remove(1000 + 2 * kNsPerSec, kSym, 11);            // at the exit
  s.finish();
  const Record& b = of(s, Side::buy);
  EXPECT_EQ(b.price, 101u);
  EXPECT_EQ(b.at_decision, (Quote{101, 103, true}));
  EXPECT_EQ(b.fill[kChecked].before, (Quote{98, 103, true}));
  EXPECT_EQ(b.markout[0], (Quote{97, 103, true}));
  EXPECT_EQ(b.markout[1], (Quote{99, 103, true}));
  EXPECT_EQ(b.at_exit, (Quote{97, 103, true}));
}

TEST(Passive, AFillAfterTheLifeEndsDoesNotCount) {
  for (const std::uint64_t ts : {2000ULL, 2001ULL}) {  // decided at 1000, life 1000
    PassiveSim s = small_book();
    s.remove(1100, kSym, 1);
    s.remove(1101, kSym, 2);
    s.execute(ts, kSym, 4, 100);
    s.finish();
    EXPECT_EQ(of(s, Side::buy).fill[kStrict].filled, ts == 2000 ? 100u : 0u);
  }
}

TEST(Passive, AHaltEndsTheOrder) {
  PassiveSim s = small_book();
  s.remove(1100, kSym, 1);
  s.remove(1101, kSym, 2);
  s.trading_state(1150, kSym, false);
  s.execute(1200, kSym, 4, 100);
  s.finish();
  EXPECT_EQ(of(s, Side::buy).status, Status::halted);
  EXPECT_EQ(of(s, Side::buy).fill[kWide].filled, 0u);
  EXPECT_FALSE(of(s, Side::buy).at_exit.valid());
}

TEST(Passive, TheL2ArmFillsOnItsOwnEstimate) {
  PassiveSim s = small_book();
  s.add(1050, kSym, 5, 'B', 300, 100);
  s.remove(1100, kSym, 5);        // from behind; uniform credits half of it to the front
  s.execute(1200, kSym, 1, 200);  // truth: 100 still ahead
  s.finish();
  const Record& b = of(s, Side::buy);
  EXPECT_EQ(b.fill[kWide].filled, 0u);
  EXPECT_DOUBLE_EQ(b.l2[kUni].filled, 50.0);  // estimate 150, print 200
  EXPECT_EQ(b.l2[kUni].first_ts, 1200u);
  EXPECT_DOUBLE_EQ(b.l2[kPess].filled, 0.0);
}

TEST(Passive, TheShadowFillsWithItsTwin) {
  SimOptions o = options();
  o.shadow = 1;
  PassiveSim s = open_sim(o);
  s.set_open(0, true);
  s.add(1, kSym, 1, 'B', 200, 100);  // starts the level: not shadowed
  s.add(2, kSym, 2, 'B', 100, 100);
  s.execute(3, kSym, 1, 200);
  s.execute(4, kSym, 2, 40);
  s.execute(5, kSym, 2, 60);
  s.finish();
  ASSERT_EQ(s.records().size(), 1u);
  const Record& r = s.records()[0];
  EXPECT_EQ(r.twin, 2u);
  EXPECT_EQ(r.status, Status::twin);
  EXPECT_EQ(r.ahead0, 200u);
  EXPECT_EQ(r.twin_filled, 100u);
  EXPECT_EQ(r.fill[kStrict].filled, 100u);
  EXPECT_EQ(r.fill[kStrict].first_msg, r.twin_first_msg);
}

// ---- properties on random streams --------------------------------------------------

struct Ev {
  std::uint64_t ts;
  char type;  // A E C X D U P
  OrderRef ref;
  OrderRef new_ref;
  char side;
  Shares shares;
  Price price;
};

void apply(PassiveSim& s, const Ev& e) {
  switch (e.type) {
    case 'A': s.add(e.ts, kSym, e.ref, e.side, e.shares, e.price); break;
    case 'E': s.execute(e.ts, kSym, e.ref, e.shares); break;
    case 'C': s.execute_with_price(e.ts, kSym, e.ref, e.shares); break;
    case 'X': s.cancel(e.ts, kSym, e.ref, e.shares); break;
    case 'D': s.remove(e.ts, kSym, e.ref); break;
    case 'U': s.replace(e.ts, kSym, e.ref, e.new_ref, e.shares, e.price); break;
    default: s.hidden(e.ts, kSym, e.shares, e.price); break;
  }
}

// RapidCheck scales inRange with the test size, so early cases would draw almost
// only small numbers. Draw at full size, to get busy streams every time.
template <class T>
T pick(T lo, T hi) {
  return *rc::gen::resize(rc::kNominalSize, rc::gen::inRange<T>(lo, hi));
}

// Bids mostly at 97 to 100 and asks at 101 to 104, with a few orders over the
// middle, so the book is usually valid and sometimes locked or crossed. Most
// executions hit the first order at the best price, as real ones do; the rest
// hit any recent order.
std::vector<Ev> random_events() {
  struct O {
    OrderRef ref;
    char side;
    Price price;
    std::int64_t left;
  };
  std::vector<Ev> out;
  std::vector<O> q;
  OrderRef next = 1;
  std::uint64_t ts = 0;
  const auto price = [](char side) {
    const bool over = pick(0, 25) == 0;
    const Price off = std::min(pick<Price>(0, 4), pick<Price>(0, 4));
    return (side == 'B') != over ? 100 - off : 101 + off;
  };
  const int n = pick(50, 500);
  for (int i = 0; i < n; ++i) {
    ts += pick<std::uint64_t>(0, 60);
    Ev e{ts, 'A', next, 0, pick(0, 2) == 0 ? 'B' : 'S', pick<Shares>(1, 200), 0};
    e.price = price(e.side);
    const int k = i < 12 ? 0 : pick(0, 100);
    if (k >= 36 && !q.empty()) {
      e.type = k < 62 ? 'E' : k < 65 ? 'C' : k < 72 ? 'X' : k < 84 ? 'D' : k < 93 ? 'U' : 'P';
      const std::size_t back = std::min<std::size_t>(q.size(), 20);
      std::size_t j = q.size() - 1 - pick<std::size_t>(0, back);
      if (e.type == 'E' && pick(0, 5) > 0) {
        for (std::size_t m = q.size(); m-- > 0;) {  // first in time at the best price of side e.side
          if (q[m].side == e.side &&
              (q[j].side != e.side || q[m].price == q[j].price || (e.side == 'B') == (q[m].price > q[j].price))) {
            j = m;
          }
        }
      }
      e.ref = q[j].ref;
      e.new_ref = next;
      if (e.type == 'P' && pick(0, 2) == 0) {
        e.price = e.side == 'B' ? pick<Price>(98, 101) : pick<Price>(101, 104);
      }
      const O old = q[j];
      if (e.type == 'E' || e.type == 'C' || e.type == 'X') {
        q[j].left -= e.shares;
      }
      if (e.type == 'U') {
        if (pick(0, 3) == 0) {
          e.price = old.price;
        } else {
          e.price = price(old.side);
        }
      }
      if (e.type == 'D' || e.type == 'U' || (e.type != 'P' && q[j].left <= 0)) {
        q.erase(q.begin() + static_cast<std::ptrdiff_t>(j));
      }
      if (e.type == 'U') {
        q.push_back({next++, old.side, e.price, e.shares});
      }
    } else {
      q.push_back({next++, e.side, e.price, e.shares});
    }
    out.push_back(e);
  }
  return out;
}

SimOptions random_options() {
  SimOptions o;
  o.symbols = {"TEST"};
  o.start_ns = 300;
  o.end_ns = 40'000;
  o.spacing_ns = pick<std::uint64_t>(50, 800);
  o.life_ns = pick<std::uint64_t>(50, 3000);
  o.latency_ns = pick<std::uint64_t>(0, 100);
  o.shares = pick<Shares>(1, 300);
  return o;
}

// The book as a list of orders in arrival order, kept without the simulator.
struct Model {
  struct O {
    OrderRef ref;
    char side;
    Price price;
    Shares shares;
    std::uint64_t born;  // event number
  };
  std::vector<O> q;
  void take(OrderRef ref, Shares n) {
    const auto it = std::find_if(q.begin(), q.end(), [&](const O& o) { return o.ref == ref; });
    if (it != q.end() && (it->shares -= std::min(n, it->shares)) == 0) {
      q.erase(it);
    }
  }
  void apply(const Ev& e, std::uint64_t i) {
    if (e.type == 'A') {
      q.push_back({e.ref, e.side, e.price, e.shares, i});
    } else if (e.type == 'E' || e.type == 'C' || e.type == 'X') {
      take(e.ref, e.shares);
    } else if (e.type == 'D') {
      take(e.ref, std::numeric_limits<Shares>::max());
    } else if (e.type == 'U') {
      const auto it = std::find_if(q.begin(), q.end(), [&](const O& o) { return o.ref == e.ref; });
      if (it != q.end()) {
        const char side = it->side;
        q.erase(it);
        q.push_back({e.new_ref, side, e.price, e.shares, i});
      }
    }
  }
};

RC_GTEST_PROP(PassiveProperties, AheadMatchesADirectCountAfterEveryEvent, ()) {
  const std::vector<Ev> evs = random_events();
  PassiveSim s = open_sim(random_options());
  Model m;
  std::map<std::uint64_t, std::uint64_t> joined;  // order id -> first event number seen after it joined
  std::map<std::uint64_t, std::int64_t> last;
  for (std::uint64_t i = 0; i < evs.size(); ++i) {
    s.advance(evs[i].ts);  // orders due before this message join now, and see the book before it
    for (const auto& v : s.resting()) {
      joined.emplace(v.id, i);
    }
    apply(s, evs[i]);
    m.apply(evs[i], i);
    for (const auto& v : s.resting()) {
      std::int64_t ahead = 0;
      std::uint64_t others = 0;
      for (const auto& o : m.q) {
        if (o.side == book::side_char(v.side) && o.price == v.price) {
          others += o.shares;
          ahead += o.born < joined.at(v.id) ? o.shares : 0;
        }
      }
      RC_ASSERT(v.ahead == ahead);
      RC_ASSERT(v.others == others);
      const auto it = last.find(v.id);
      const bool never_moves_back = it == last.end() || v.ahead <= it->second;
      RC_ASSERT(never_moves_back);
      last[v.id] = v.ahead;
      for (const double e : v.est) {
        RC_ASSERT(e >= 0.0);
        RC_ASSERT(e <= static_cast<double>(others) + 1e-9);
      }
    }
  }
}

RC_GTEST_PROP(PassiveProperties, FillsNestAndNeverExceedTheOrder, ()) {
  const std::vector<Ev> evs = random_events();
  const SimOptions o = random_options();
  PassiveSim s = open_sim(o);
  for (const Ev& e : evs) {
    apply(s, e);
  }
  s.finish();
  for (std::size_t k = 1; k < kRuleName.size(); ++k) {
    RC_CLASSIFY(std::any_of(s.records().begin(), s.records().end(),
                            [&](const Record& r) {
                              return std::any_of(r.fill.begin(), r.fill.end(),
                                                 [&](const Fill& f) { return f.rule == static_cast<Rule>(k); });
                            }),
                kRuleName[k]);
  }
  RC_CLASSIFY(
      std::any_of(s.records().begin(), s.records().end(), [](const Record& r) { return r.status == Status::rejected; }),
      "rejected");
  for (const Record& r : s.records()) {
    RC_ASSERT(r.fill[kStrict].filled <= r.fill[kLock].filled);
    RC_ASSERT(r.fill[kStrict].filled <= r.fill[kChecked].filled);
    RC_ASSERT(r.fill[kChecked].filled <= o.shares);
    RC_ASSERT(r.fill[kLock].filled <= r.fill[kWide].filled);
    RC_ASSERT(r.fill[kWide].filled <= o.shares);
    for (const Fill& f : r.fill) {
      const bool has_time = f.first_ts > 0;
      RC_ASSERT(has_time == (f.filled > 0));
      if (f.filled > 0) {
        RC_ASSERT(f.first_ts >= r.decided + o.latency_ns);
        RC_ASSERT(f.first_ts <= r.decided + o.life_ns);
        RC_ASSERT(r.ahead_end == 0);
      }
    }
    for (const L2Fill& f : r.l2) {
      RC_ASSERT(f.filled <= static_cast<double>(o.shares) + 1e-9);
    }
  }
}

RC_GTEST_PROP(PassiveProperties, TheReplayedBookIsUntouched, ()) {
  const std::vector<Ev> evs = random_events();
  PassiveSim s = open_sim(random_options());
  book::FastBook plain;
  std::size_t n = 0;
  for (const Ev& e : evs) {
    apply(s, e);
    switch (e.type) {
      case 'A': plain.add(kSym, e.ref, e.side, e.shares, e.price); break;
      case 'E':
      case 'C': plain.execute(kSym, e.ref, e.shares); break;
      case 'X': plain.cancel(kSym, e.ref, e.shares); break;
      case 'D': plain.remove(kSym, e.ref); break;
      case 'U': plain.replace(kSym, e.ref, e.new_ref, e.shares, e.price); break;
      default: break;
    }
    if (++n % 32 == 0) {  // a checksum reads the whole book: after every event, the sanitizer build needs minutes
      RC_ASSERT(s.book().checksum() == plain.checksum());
    }
  }
  RC_ASSERT(s.book().checksum() == plain.checksum());
}

RC_GTEST_PROP(PassiveProperties, AnEarlierOrderNeverFillsLater, ()) {
  const std::vector<Ev> evs = random_events();
  SimOptions o = random_options();
  o.latency_ns = 0;
  PassiveSim early = open_sim(o);
  o.latency_ns = pick<std::uint64_t>(1, 100);
  PassiveSim late = open_sim(o);
  for (const Ev& e : evs) {
    apply(early, e);
    apply(late, e);
  }
  early.finish();
  late.finish();
  std::map<std::uint64_t, const Record*> by_id;
  for (const Record& r : early.records()) {
    by_id[r.id] = &r;
  }
  for (const Record& r : late.records()) {
    const Record& a = *by_id.at(r.id);
    for (std::size_t k = 0; k < kVariants; ++k) {
      if (r.fill[k].filled > 0) {
        RC_ASSERT(a.fill[k].filled >= r.fill[k].filled);
        RC_ASSERT(a.fill[k].first_ts <= r.fill[k].first_ts);
      }
    }
  }
}

// Cutting the stream anywhere leaves every order that ended before the cut
// unchanged: nothing reads the future.
RC_GTEST_PROP(PassiveProperties, ThePastDoesNotDependOnTheFuture, ()) {
  const std::vector<Ev> evs = random_events();
  const SimOptions o = random_options();
  const std::size_t cut = pick<std::size_t>(1, evs.size());
  PassiveSim whole = open_sim(o);
  PassiveSim part = open_sim(o);
  for (std::size_t i = 0; i < evs.size(); ++i) {
    apply(whole, evs[i]);
    if (i < cut) {
      apply(part, evs[i]);
    }
  }
  std::map<std::uint64_t, const Record*> by_id;
  for (const Record& r : whole.records()) {
    by_id[r.id] = &r;
  }
  for (const Record& r : part.records()) {
    const Record& w = *by_id.at(r.id);
    RC_ASSERT(r.status == w.status);
    RC_ASSERT(r.fill == w.fill);
    RC_ASSERT(r.at_exit == w.at_exit);
    RC_ASSERT(r.markout == w.markout);
    RC_ASSERT(r.ahead_end == w.ahead_end);
  }
}

// Reflecting prices and swapping sides must swap the buys and the sells.
RC_GTEST_PROP(PassiveProperties, BuysAndSellsAreMirrorImages, ()) {
  const std::vector<Ev> evs = random_events();
  const SimOptions o = random_options();
  PassiveSim a = open_sim(o);
  PassiveSim b = open_sim(o);
  for (const Ev& e : evs) {
    apply(a, e);
    Ev f = e;
    f.side = e.side == 'B' ? 'S' : 'B';
    f.price = 201 - e.price;
    apply(b, f);
  }
  a.finish();
  b.finish();
  std::map<std::pair<std::uint64_t, Side>, const Record*> by;
  for (const Record& r : b.records()) {
    by[{r.decided, r.side}] = &r;
  }
  RC_ASSERT(a.records().size() == b.records().size());
  for (const Record& r : a.records()) {
    const Record& q = *by.at({r.decided, r.side == Side::buy ? Side::sell : Side::buy});
    RC_ASSERT(q.price == (201 - r.price));
    RC_ASSERT(q.status == r.status);
    RC_ASSERT(q.ahead0 == r.ahead0);
    for (std::size_t k = 0; k < kVariants; ++k) {
      RC_ASSERT(q.fill[k].filled == r.fill[k].filled);
      RC_ASSERT(q.fill[k].first_ts == r.fill[k].first_ts);
      RC_ASSERT(q.fill[k].rule == r.fill[k].rule);
    }
  }
}

}  // namespace
}  // namespace itchbook::passive
