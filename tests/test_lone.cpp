#include <cstdint>
#include <vector>

#include <gtest/gtest.h>

#include "itchbook/passive/lone.hpp"

namespace itchbook::passive {
namespace {

constexpr Locate kSym = 1;

// Bids 100: refs 1, 2 and 99: ref 4. Ask 101: ref 3. Horizon 1000 ns.
LoneOrders small_book() {
  LoneOptions o;
  o.symbols = {"TEST"};
  o.start_ns = 1000;
  o.end_ns = 100'000;
  o.horizon_ns = 1000;
  LoneOrders s(o);
  s.directory(kSym, "TEST");
  s.trading_state(0, kSym, true);
  s.add(1, kSym, 1, 'B', 200, 100);
  s.add(2, kSym, 2, 'B', 100, 100);
  s.add(3, kSym, 3, 'S', 300, 101);
  s.add(4, kSym, 4, 'B', 500, 99);
  return s;
}

const Episode& only(const LoneOrders& s) {
  EXPECT_EQ(s.episodes().size(), 1U);
  return s.episodes().at(0);
}

TEST(Lone, AnOrderLeftAloneIsFollowedUntilItTrades) {
  LoneOrders s = small_book();
  s.remove(1100, kSym, 1);
  s.execute(1300, kSym, 2, 40);
  const Episode& e = only(s);
  EXPECT_FALSE(e.ghost);
  EXPECT_EQ(e.fate, Fate::executed);
  EXPECT_EQ(e.price, 100U);
  EXPECT_EQ(e.cause, 'D');
  EXPECT_EQ(e.shares, 100U);
  EXPECT_EQ(e.born_ts, 2U);
  EXPECT_EQ(e.opposite, 101U);
  EXPECT_EQ(e.behind, 99U);
  EXPECT_EQ(e.start_ts, 1100U);
  EXPECT_EQ(e.start_msg, 5U);
  EXPECT_EQ(e.end_ts, 1300U);
  EXPECT_EQ(e.end_msg, 6U);
  EXPECT_EQ(e.end_shares, 40U);
}

TEST(Lone, ASweepLeavesAGhostAndItsRemainderLocks) {
  LoneOrders s = small_book();
  s.execute(1100, kSym, 1, 200);  // ref 2 alone
  s.execute(1100, kSym, 2, 100);  // level empty
  s.add(1100, kSym, 5, 'S', 70, 100);
  ASSERT_EQ(s.episodes().size(), 2U);
  EXPECT_EQ(s.episodes()[0].fate, Fate::executed);
  const Episode& g = s.episodes()[1];
  EXPECT_TRUE(g.ghost);
  EXPECT_EQ(g.cause, 'E');
  EXPECT_EQ(g.fate, Fate::lock);
  EXPECT_EQ(g.end_shares, 70U);
  EXPECT_EQ(g.since_exec, 0U);
  EXPECT_EQ(g.msgs_since_exec, 0U);
}

TEST(Lone, ALaterSellIsALockWithItsDelay) {
  LoneOrders s = small_book();
  s.execute(1100, kSym, 1, 200);
  s.remove(1150, kSym, 2);             // withdrawn, ghost starts
  s.add(1160, kSym, 6, 'S', 10, 102);  // not at the ghost's price
  s.add(1400, kSym, 5, 'S', 70, 100);
  ASSERT_EQ(s.episodes().size(), 2U);
  EXPECT_EQ(s.episodes()[0].fate, Fate::withdrawn);
  const Episode& g = s.episodes()[1];
  EXPECT_EQ(g.cause, 'D');
  EXPECT_EQ(g.start_ts, 1150U);
  EXPECT_EQ(g.fate, Fate::lock);
  EXPECT_EQ(g.since_exec, 300U);
  EXPECT_EQ(g.msgs_since_exec, 2U);
}

TEST(Lone, TradesBelowEndAGhostButNotAtItsPrice) {
  for (const bool hidden : {false, true}) {
    LoneOrders s = small_book();
    s.remove(1100, kSym, 1);
    s.remove(1101, kSym, 2);
    s.hidden(1150, kSym, 10, 100);
    if (hidden) {
      s.hidden(1200, kSym, 60, 99);
    } else {
      s.execute(1200, kSym, 4, 60);
    }
    ASSERT_EQ(s.episodes().size(), 2U);
    EXPECT_EQ(s.episodes()[1].fate, Fate::through);
    EXPECT_EQ(s.episodes()[1].end_ts, 1200U);
  }
}

TEST(Lone, CompanyEndsBothKinds) {
  for (const Price p : {100U, 101U}) {
    const Fate want = p == 100 ? Fate::joined : Fate::improved;
    LoneOrders r = small_book();
    r.remove(1100, kSym, 3);  // the ask goes, so a bid at 101 is possible; leaves a ghost ask
    r.remove(1100, kSym, 1);
    r.add(1200, kSym, 7, 'B', 5, p);
    bool found = false;
    for (const Episode& e : r.episodes()) {
      if (!e.ghost) {
        found = true;
        EXPECT_EQ(e.fate, want);
      }
    }
    EXPECT_TRUE(found);
    LoneOrders g = small_book();
    g.remove(1100, kSym, 1);
    g.remove(1100, kSym, 2);
    g.add(1200, kSym, 7, 'B', 5, p);
    ASSERT_EQ(g.episodes().size(), 2U);
    EXPECT_EQ(g.episodes()[1].fate, want);
  }
}

TEST(Lone, AResizeAtTheSamePriceIsStillTheSameOrder) {
  LoneOrders s = small_book();
  s.remove(1100, kSym, 1);
  s.replace(1150, kSym, 2, 9, 30, 100);
  s.cancel(1160, kSym, 9, 10);
  s.execute(1200, kSym, 9, 20);
  EXPECT_EQ(only(s).fate, Fate::executed);
  EXPECT_EQ(only(s).end_ts, 1200U);
}

TEST(Lone, AMoveToAnotherPriceIsAWithdrawal) {
  LoneOrders s = small_book();
  s.remove(1100, kSym, 1);
  s.replace(1150, kSym, 2, 9, 100, 99);
  s.finish();
  ASSERT_EQ(s.episodes().size(), 2U);
  EXPECT_EQ(s.episodes()[0].fate, Fate::withdrawn);
  EXPECT_TRUE(s.episodes()[1].ghost);
  EXPECT_EQ(s.episodes()[1].cause, 'U');
  EXPECT_EQ(s.episodes()[1].fate, Fate::timeout);
}

TEST(Lone, ARealOrderIsJudgedOnlyByWhatHappensToIt) {
  LoneOrders s = small_book();
  s.add(5, kSym, 8, 'B', 10, 100);
  s.remove(1050, kSym, 8);  // two are left: nothing starts
  s.remove(1100, kSym, 1);
  s.add(1150, kSym, 9, 'S', 50, 100);        // a locked book does not end it
  s.hidden(1160, kSym, 50, 99);              // nor does a trade below
  s.execute_with_price(1200, kSym, 2, 100);  // a C message is kept apart
  ASSERT_GE(s.episodes().size(), 1U);
  EXPECT_EQ(s.episodes()[0].start_ts, 1100U);
  EXPECT_EQ(s.episodes()[0].fate, Fate::executed_c);
  EXPECT_EQ(s.episodes()[0].end_ts, 1200U);
}

TEST(Lone, TheHorizonIsInclusive) {
  for (const std::uint64_t late : {0ULL, 1ULL}) {
    LoneOrders s = small_book();
    s.remove(1100, kSym, 1);
    s.execute(2100 + late, kSym, 2, 10);
    EXPECT_EQ(only(s).fate, late == 0 ? Fate::executed : Fate::timeout);
    EXPECT_EQ(only(s).end_ts, 2100U);
  }
}

TEST(Lone, OnlyTheBestLevelInTheWindowWhileTrading) {
  LoneOrders s = small_book();
  s.add(5, kSym, 8, 'B', 10, 99);
  s.remove(900, kSym, 8);   // before the window, and not the best level
  s.remove(1200, kSym, 4);  // empties 99 behind the best
  s.trading_state(1300, kSym, false);
  s.remove(1400, kSym, 1);  // halted
  s.finish();
  EXPECT_TRUE(s.episodes().empty());
  LoneOrders t = small_book();
  t.remove(1100, kSym, 1);
  t.trading_state(1300, kSym, false);
  EXPECT_EQ(only(t).fate, Fate::halted);
}

TEST(Lone, AsksAreTheMirrorImage) {
  LoneOptions o;
  o.symbols = {"TEST"};
  o.start_ns = 0;
  LoneOrders s(o);
  s.directory(kSym, "TEST");
  s.trading_state(0, kSym, true);
  s.add(1, kSym, 1, 'S', 100, 101);
  s.add(2, kSym, 2, 'S', 100, 102);
  s.add(3, kSym, 3, 'B', 100, 100);
  s.execute(10, kSym, 1, 100);       // ghost ask at 101
  s.add(10, kSym, 4, 'B', 50, 101);  // the buyer's remainder
  const Episode& e = only(s);
  EXPECT_EQ(e.side, Side::sell);
  EXPECT_EQ(e.fate, Fate::lock);
  EXPECT_EQ(e.since_exec, 0U);
  EXPECT_EQ(e.opposite, 100U);
  EXPECT_EQ(e.behind, 102U);
}

}  // namespace
}  // namespace itchbook::passive
