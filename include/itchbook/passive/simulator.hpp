#pragma once
// PassiveSim: hypothetical limit orders in an L3 replay (M6; the rules and
// the reasons for them are in docs/src/m6_passive.md, section 4).
//
// At every decision time, for every symbol of the universe, the simulator
// posts one buy at the best bid and one sell at the best ask. The orders exist
// only in the simulator: the replayed book never changes because of them. Each
// one joins its price level `latency` after the decision, behind everything
// displayed there, and rests until it is filled or its life ends.
//
// Below, V is a simulated BUY at price p; sells are the mirror image.
//
// Position. Every real order carries an arrival number, so any order at p is
// known to be ahead of V or behind it. Only orders ahead change `ahead`.
//
// Fills. Reaching the front is not a fill. With nothing ahead of it, V is
// filled by evidence that a seller reached it:
//   behind   an order behind V at p is executed (E message);
//   through  a trade prints below p, displayed (E) or hidden (P);
//   sweep    a trade (E) takes the last displayed order at p. V was next;
//            the rest of V is filled;
//   lock     a sell order arrives at p or below (A, F or U);
//   hidden   a hidden trade prints at exactly p.
// Four rule sets. strict = behind + through, which the feed proves. checked
// adds sweep and is the main one: of real orders left in that place, about 98%
// traded (m6/lone_fates.py). lock adds lock to strict instead, and wide adds
// hidden to lock; both are sensitivity runs. If orders behind V are left when
// a trade reaches it, that is no sweep: the trade stopped, or it would have
// hit them. A C message ("executed with price") moves V up when it hits an
// order ahead, and never fills V, because C does not follow queue order.
//
// The L2 arms follow the same order with the same starting queue, but learn
// about the queue only from level sizes and trade prints, through the M4
// models (queue/models.hpp). They use the lock rule set, with their own
// estimate in place of the true count. An L2 observer sees a C message as size
// leaving the level without a print at that price, so it is handled as a
// cancellation.
//
// Time. A quantity "at time t" is the state after every message with
// timestamp <= t, the convention of itch-book's snapshots and LobRecorder.
// Fills are detected before the triggering message is applied to the book, so
// the mid recorded with a fill is the one that stood before it.

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <limits>
#include <optional>
#include <queue>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <vector>

#include "itchbook/book/fast_book.hpp"
#include "itchbook/book/ref_index.hpp"
#include "itchbook/book/types.hpp"
#include "itchbook/queue/models.hpp"

namespace itchbook::passive {

using book::Locate;
using book::OrderRef;
using book::Price;
using book::Shares;
using book::Side;

inline constexpr std::uint64_t kNsPerSec = 1'000'000'000ULL;

enum class Rule : std::uint8_t { none, behind, through, sweep, lock, hidden };
inline constexpr std::array<const char*, 6> kRuleName = {"none", "behind", "through", "sweep", "lock", "hidden"};

enum Variant : std::uint8_t { kStrict, kChecked, kLock, kWide };
inline constexpr std::size_t kVariants = 4;
inline constexpr std::array<const char*, kVariants> kVariantName = {"strict", "checked", "lock", "wide"};

enum class Status : std::uint8_t {
  pending,   // decided, not yet at the exchange
  resting,   // in the queue
  expired,   // life ended (possibly after a fill)
  rejected,  // would have crossed or locked the other side on arrival (post-only), or the symbol was not trading
  halted,    // the symbol stopped trading while the order rested
  twin,      // shadow mode: the real order it shadowed left the book
};
inline constexpr std::array<const char*, 6> kStatusName = {"pending",  "resting", "expired",
                                                           "rejected", "halted",  "twin"};

// Best bid and ask at one moment; zero means that side was empty.
struct Quote {
  Price bid = 0;
  Price ask = 0;
  bool trading = false;
  [[nodiscard]] bool valid() const noexcept { return trading && bid > 0 && ask > bid; }
  friend bool operator==(const Quote&, const Quote&) = default;
};

struct Fill {
  Shares filled = 0;
  std::uint64_t first_ts = 0;   // 0 = never filled
  std::uint64_t first_msg = 0;  // index of the message that caused the first fill
  Rule rule = Rule::none;       // rule of the first fill
  Quote before;                 // quote just before the first fill's message
  friend bool operator==(const Fill&, const Fill&) = default;
};

struct L2Fill {
  double filled = 0;
  std::uint64_t first_ts = 0;
};

inline constexpr std::array<std::uint64_t, 4> kMarkouts = {kNsPerSec / 10, kNsPerSec, 5 * kNsPerSec, 30 * kNsPerSec};

struct Record {
  std::uint64_t id = 0;
  Locate locate = 0;
  Side side = Side::buy;
  Price price = 0;
  Shares shares = 0;
  std::uint64_t decided = 0;
  Quote at_decision;
  Status status = Status::pending;
  std::uint64_t ahead0 = 0;         // shares ahead on arrival
  std::uint32_t orders_ahead0 = 0;  // orders ahead on arrival
  std::int64_t ahead_end = 0;       // shares still ahead when the order ended
  Quote at_exit;                    // quote at decided + life
  std::array<Fill, kVariants> fill;
  std::array<L2Fill, queue::kModels> l2;
  std::array<Quote, kMarkouts.size()> markout;  // quotes after the first fill of the checked rules
  std::uint32_t out_of_order = 0;  // executions that would have filled V while shares were still ahead of it
  // Shadow mode only.
  OrderRef twin = 0;
  Shares twin_filled = 0;            // shares of the real order executed by E messages
  Shares twin_filled_c = 0;          // and by C messages
  std::uint64_t twin_first_msg = 0;  // message index of its first E execution
  std::uint32_t twin_skipped = 0;    // E executions of the real order while shares were ahead of it
};

struct SimOptions {
  std::vector<std::string> symbols;
  std::uint64_t start_ns = 36'000 * kNsPerSec;  // first decision, 10:00:00
  std::uint64_t end_ns = 57'300 * kNsPerSec;    // no decision at or after 15:55:00
  std::uint64_t spacing_ns = 5 * kNsPerSec;
  std::uint64_t life_ns = 5 * kNsPerSec;
  std::uint64_t latency_ns = kNsPerSec / 1000;
  Shares shares = 100;
  queue::Calibration calibration;
  // Shadow mode: instead of decisions, place V immediately ahead of 1 in
  // `shadow` real orders that join the best price behind others while the
  // market is open, and follow it until the real order leaves. 0 = off.
  std::uint64_t shadow = 0;
  // Sink. When unset, records are kept in memory (for tests).
  std::function<void(const Record&)> on_record;
};

class PassiveSim {
 public:
  explicit PassiveSim(SimOptions o) : o_(std::move(o)), next_decision_(o_.start_ns) {
    slot_of_.fill(-1);
    syms_.resize(o_.symbols.size());
    for (std::size_t i = 0; i < o_.symbols.size(); ++i) {
      want_.emplace(o_.symbols[i], i);
    }
  }

  // ---- session ----------------------------------------------------------------
  void directory(Locate l, std::string_view symbol) {
    const auto it = want_.find(std::string(symbol));
    if (it != want_.end()) {
      slot_of_[l] = static_cast<std::int32_t>(it->second);
      syms_[it->second].locate = l;
      syms_[it->second].seen = true;
    }
  }
  void trading_state(std::uint64_t ts, Locate l, bool trading) {
    advance(ts);
    Sym* s = sym(l);
    if (s == nullptr) {
      return;
    }
    s->trading = trading;
    if (!trading) {
      while (!s->active.empty()) {
        end(*s, s->active.size() - 1, Status::halted);
      }
    }
  }
  // Regular hours, for shadow mode (decisions have their own window).
  void set_open(std::uint64_t ts, bool open) {
    advance(ts);
    open_ = open;
  }

  // Run every scheduled action due strictly before a message at `ts`. Each
  // message method calls it; call finish() after the last message.
  void advance(std::uint64_t ts) {
    for (;;) {
      const bool decide = o_.shadow == 0 && next_decision_ < o_.end_ns && next_decision_ < ts;
      const bool timer = !timers_.empty() && timers_.top().at < ts;
      if (timer && (!decide || timers_.top().at <= next_decision_)) {
        const Timer t = timers_.top();
        timers_.pop();
        fire(t);
      } else if (decide) {
        decide_all(next_decision_);
        next_decision_ += o_.spacing_ns;
      } else {
        return;
      }
    }
  }
  void finish() {
    advance(std::numeric_limits<std::uint64_t>::max());
    for (Sym& s : syms_) {
      while (!s.active.empty()) {
        end(s, s.active.size() - 1, Status::expired);
      }
    }
  }

  // ---- messages ---------------------------------------------------------------
  void add(std::uint64_t ts, Locate l, OrderRef ref, char side_c, Shares n, Price p) {
    advance(ts);
    ++msg_;
    Sym* s = sym(l);
    if (s == nullptr) {
      return;
    }
    if ((side_c == 'B' || side_c == 'S') && index_.find(ref) == book::kNoSlot) {
      const Side side = side_c == 'B' ? Side::buy : Side::sell;
      arrive(ts, *s, side, n, p);
      if (shadowed(*s, ref, side, p)) {
        shadow(ts, *s, ref, side, n, p);
      }
      index_.insert(ref, alloc({next_seq_++, p, n, l, side}));
    }
    book_.add(l, ref, side_c, n, p);
  }

  // E: executed at the resting order's own price.
  void execute(std::uint64_t ts, Locate l, OrderRef ref, Shares n) {
    advance(ts);
    ++msg_;
    Sym* s = sym(l);
    if (s == nullptr) {
      return;
    }
    if (const std::uint32_t i = index_.find(ref); i != book::kNoSlot) {
      const Ord x = ords_[i];
      const Shares v = std::min(n, x.shares);
      for (Live& w : s->active) {
        const Record& r = w.rec;
        if (r.side != x.side) {
          continue;
        }
        if (r.price == x.price) {
          printed_at_level(ts, *s, w, x, ref, v);
        } else if (better(r.side, r.price, x.price)) {
          reached(ts, *s, w, Rule::through, v);
        }
      }
      reduce(*s, i, ref, v);
    }
    book_.execute(l, ref, n);
  }

  // C: executed at another price. Never a fill; to an L2 observer, size that
  // left the level without a print there.
  void execute_with_price(std::uint64_t ts, Locate l, OrderRef ref, Shares n) {
    advance(ts);
    ++msg_;
    Sym* s = sym(l);
    if (s == nullptr) {
      return;
    }
    if (const std::uint32_t i = index_.find(ref); i != book::kNoSlot) {
      const Shares v = std::min(n, ords_[i].shares);
      for (Live& w : s->active) {
        if (w.rec.twin == ref && w.rec.twin != 0) {
          w.rec.twin_filled_c += v;
        }
      }
      left_level(*s, ords_[i], v);
      reduce(*s, i, ref, v);
    }
    book_.execute(l, ref, n);
  }

  void cancel(std::uint64_t ts, Locate l, OrderRef ref, Shares n) {
    advance(ts);
    ++msg_;
    Sym* s = sym(l);
    if (s == nullptr) {
      return;
    }
    if (const std::uint32_t i = index_.find(ref); i != book::kNoSlot) {
      const Shares c = std::min(n, ords_[i].shares);
      left_level(*s, ords_[i], c);
      reduce(*s, i, ref, c);
    }
    book_.cancel(l, ref, n);
  }

  void remove(std::uint64_t ts, Locate l, OrderRef ref) {
    advance(ts);
    ++msg_;
    Sym* s = sym(l);
    if (s == nullptr) {
      return;
    }
    if (const std::uint32_t i = index_.find(ref); i != book::kNoSlot) {
      left_level(*s, ords_[i], ords_[i].shares);
      erase(*s, i, ref);
    }
    book_.remove(l, ref);
  }

  void replace(std::uint64_t ts, Locate l, OrderRef old_ref, OrderRef new_ref, Shares n, Price p) {
    advance(ts);
    ++msg_;
    Sym* s = sym(l);
    if (s == nullptr) {
      return;
    }
    const std::uint32_t i = index_.find(old_ref);
    if (i != book::kNoSlot && (new_ref == old_ref || index_.find(new_ref) == book::kNoSlot)) {
      const Ord x = ords_[i];
      if (p == x.price) {
        replaced_in_place(*s, x, n);
      } else {
        left_level(*s, x, x.shares);
      }
      erase(*s, i, old_ref);
      if (n > 0) {
        if (p != x.price) {
          arrive(ts, *s, x.side, n, p);
        }
        index_.insert(new_ref, alloc({next_seq_++, p, n, x.locate, x.side}));
      }
    }
    book_.replace(l, old_ref, new_ref, n, p);
  }

  // P: a hidden order executed. Its side is not reported.
  void hidden(std::uint64_t ts, Locate l, Shares n, Price p) {
    advance(ts);
    ++msg_;
    Sym* s = sym(l);
    if (s == nullptr) {
      return;
    }
    for (Live& w : s->active) {
      if (better(w.rec.side, w.rec.price, p)) {
        reached(ts, *s, w, Rule::through, n);
      } else if (w.rec.price == p && w.ahead == 0) {
        take(ts, *s, w, kWide, Rule::hidden, n);
      }
    }
  }

  // ---- results ----------------------------------------------------------------
  [[nodiscard]] std::vector<Record>& records() noexcept { return records_; }
  [[nodiscard]] const book::FastBook& book() const noexcept { return book_; }
  [[nodiscard]] std::uint64_t messages() const noexcept { return msg_; }
  [[nodiscard]] bool seen(std::size_t i) const noexcept { return syms_[i].seen; }

  // A resting simulated order, for tests.
  struct View {
    std::uint64_t id;
    Side side;
    Price price;
    std::int64_t ahead;
    std::uint64_t others;
    std::uint64_t seq;
    std::array<double, queue::kModels> est;
  };
  [[nodiscard]] std::vector<View> resting() const {
    std::vector<View> out;
    for (const Sym& s : syms_) {
      for (const Live& w : s.active) {
        out.push_back({w.rec.id, w.rec.side, w.rec.price, w.ahead, w.others, w.seq, w.est});
      }
    }
    return out;
  }
  [[nodiscard]] std::uint64_t next_seq() const noexcept { return next_seq_; }

 private:
  struct Ord {
    std::uint64_t seq;
    Price price;
    Shares shares;
    Locate locate;
    Side side;
  };
  struct Live {
    Record rec;
    std::uint64_t seq = 0;     // real orders with a smaller number are ahead
    std::int64_t ahead = 0;    // true shares ahead
    std::uint64_t others = 0;  // displayed shares at the price
    std::array<double, queue::kModels> est{};
  };
  struct Sym {
    Locate locate = 0;
    bool seen = false;
    bool trading = false;
    std::vector<Live> active;  // resting orders; only a few at a time
  };
  enum class Do : std::uint8_t { join, exit, markout };
  struct Timer {
    std::uint64_t at;
    std::uint64_t order;  // ties fire in the order they were set
    Do what;
    std::uint64_t id;
    std::uint32_t sym;
    std::uint8_t k;
    bool operator>(const Timer& o) const noexcept { return at != o.at ? at > o.at : order > o.order; }
  };
  // Orders not in the queue: before joining, or after it, waiting for the last quote they need.
  struct Parked {
    Record rec;
    int waiting = 0;  // timers still to fire
  };

  // For a buy a higher price has priority; for a sell a lower one.
  [[nodiscard]] static bool better(Side side, Price a, Price b) noexcept { return side == Side::buy ? a > b : a < b; }
  // An order on `side` at price a would trade with an opposite order at price b.
  [[nodiscard]] static bool crosses(Side side, Price a, Price b) noexcept { return a == b || better(side, a, b); }
  [[nodiscard]] static Side other(Side s) noexcept { return s == Side::buy ? Side::sell : Side::buy; }

  [[nodiscard]] Sym* sym(Locate l) noexcept {
    const std::int32_t i = slot_of_[l];
    return i < 0 ? nullptr : &syms_[static_cast<std::size_t>(i)];
  }
  [[nodiscard]] Quote quote(const Sym& s) const {
    Quote q;
    if (const auto b = book_.best(s.locate, Side::buy)) {
      q.bid = b->price;
    }
    if (const auto a = book_.best(s.locate, Side::sell)) {
      q.ask = a->price;
    }
    q.trading = s.trading;
    return q;
  }
  void timer(std::uint64_t at, Do what, std::uint64_t id, const Sym& s, std::uint8_t k = 0) {
    timers_.push({at, timer_no_++, what, id, static_cast<std::uint32_t>(&s - syms_.data()), k});
  }

  // ---- life of a simulated order ------------------------------------------------
  void decide_all(std::uint64_t t) {
    for (const Sym& s : syms_) {
      if (!s.seen) {
        continue;
      }
      const Quote q = quote(s);
      if (!q.valid()) {
        continue;
      }
      for (const Side side : {Side::buy, Side::sell}) {
        Parked p;
        p.rec.id = next_id_++;
        p.rec.locate = s.locate;
        p.rec.side = side;
        p.rec.price = side == Side::buy ? q.bid : q.ask;
        p.rec.shares = o_.shares;
        p.rec.decided = t;
        p.rec.at_decision = q;
        p.waiting = 1;  // the exit quote
        const std::uint64_t id = p.rec.id;
        parked_.emplace(id, p);
        timer(t + o_.latency_ns, Do::join, id, s);
        timer(t + o_.life_ns, Do::exit, id, s);
      }
    }
  }

  void fire(const Timer& t) {
    Sym& s = syms_[t.sym];
    if (t.what == Do::join) {
      join(s, t.id);
      return;
    }
    if (t.what == Do::exit) {
      for (std::size_t i = 0; i < s.active.size(); ++i) {
        if (s.active[i].rec.id == t.id) {
          end(s, i, Status::expired);
          break;
        }
      }
    }
    Parked& p = parked_.at(t.id);
    (t.what == Do::exit ? p.rec.at_exit : p.rec.markout[t.k]) = quote(s);
    --p.waiting;
    settle(t.id);
  }

  void join(Sym& s, std::uint64_t id) {
    const auto it = parked_.find(id);
    if (it == parked_.end()) {
      return;
    }
    Record& r = it->second.rec;
    const auto opp = book_.best(s.locate, other(r.side));
    const bool marketable = opp && crosses(r.side, r.price, opp->price);
    if (!s.trading || marketable) {
      r.status = Status::rejected;
      settle(id);
      return;
    }
    Live w;
    w.rec = r;
    place(s, w);
    s.active.push_back(w);
  }

  // Put V at the back of its level as it stands now.
  void place(const Sym& s, Live& w) {
    w.rec.status = Status::resting;
    w.seq = next_seq_++;
    for (const book::LevelInfo& lv : book_.levels(s.locate, w.rec.side)) {
      if (lv.price == w.rec.price) {
        w.rec.ahead0 = lv.shares;
        w.rec.orders_ahead0 = lv.orders;
        break;
      }
      if (better(w.rec.side, w.rec.price, lv.price)) {
        break;  // sorted best first: past where the level would be
      }
    }
    w.ahead = static_cast<std::int64_t>(w.rec.ahead0);
    w.others = w.rec.ahead0;
    w.est.fill(static_cast<double>(w.rec.ahead0));
  }

  // Take the order at position i out of the queue. Its record is delivered
  // once every quote it still needs has been read.
  void end(Sym& s, std::size_t i, Status why) {
    Live w = s.active[i];
    s.active.erase(s.active.begin() + static_cast<std::ptrdiff_t>(i));
    w.rec.status = why;
    w.rec.ahead_end = w.ahead;
    if (w.rec.twin != 0) {
      deliver(w.rec);
      return;
    }
    Parked& p = parked_.at(w.rec.id);
    const auto quotes = p.rec.markout;  // may already hold quotes read while V was resting
    p.rec = w.rec;
    p.rec.markout = quotes;
  }

  void settle(std::uint64_t id) {
    const auto it = parked_.find(id);
    if (it == parked_.end() || it->second.waiting > 0) {
      return;
    }
    deliver(it->second.rec);
    parked_.erase(it);
  }
  void deliver(const Record& r) {
    if (o_.on_record) {
      o_.on_record(r);
    } else {
      records_.push_back(r);
    }
  }

  // ---- fills ------------------------------------------------------------------
  void take(std::uint64_t ts, const Sym& s, Live& w, Variant k, Rule rule, Shares n) {
    Fill& f = w.rec.fill[k];
    const Shares got = std::min<Shares>(n, w.rec.shares - f.filled);
    if (got == 0) {
      return;
    }
    if (f.first_ts == 0) {
      f.first_ts = ts;
      f.first_msg = msg_;
      f.rule = rule;
      f.before = quote(s);
      if (k == kChecked && w.rec.twin == 0) {
        for (std::size_t m = 0; m < kMarkouts.size(); ++m) {
          timer(ts + kMarkouts[m], Do::markout, w.rec.id, s, static_cast<std::uint8_t>(m));
          ++parked_.at(w.rec.id).waiting;
        }
      }
    }
    f.filled += got;
  }
  static void take_l2(std::uint64_t ts, Live& w, std::size_t k, double n) {
    L2Fill& f = w.rec.l2[k];
    const double got = std::min(n, static_cast<double>(w.rec.shares) - f.filled);
    if (got <= 0) {
      return;
    }
    if (f.first_ts == 0) {
      f.first_ts = ts;
    }
    f.filled += got;
  }

  // Evidence, other than a print at V's own level, that n shares reached V's price.
  void reached(std::uint64_t ts, const Sym& s, Live& w, Rule rule, Shares n) {
    if (w.ahead == 0) {
      if (rule != Rule::lock) {
        take(ts, s, w, kStrict, rule, n);
        take(ts, s, w, kChecked, rule, n);
      }
      take(ts, s, w, kLock, rule, n);
      take(ts, s, w, kWide, rule, n);
    } else {
      ++w.rec.out_of_order;
    }
    for (std::size_t k = 0; k < queue::kModels; ++k) {
      if (w.est[k] <= 0.0) {
        take_l2(ts, w, k, n);
      }
    }
  }

  // Order x at V's level was executed for v shares.
  void printed_at_level(std::uint64_t ts, const Sym& s, Live& w, const Ord& x, OrderRef ref, Shares v) {
    if (w.rec.twin == ref && w.rec.twin != 0) {
      if (w.rec.twin_first_msg == 0) {
        w.rec.twin_first_msg = msg_;
      }
      w.rec.twin_filled += v;
      w.rec.twin_skipped += w.ahead > 0 ? 1 : 0;
    }
    if (x.seq < w.seq) {
      w.ahead -= v;
    } else if (w.ahead == 0) {
      for (const Variant k : {kStrict, kChecked, kLock, kWide}) {
        take(ts, s, w, k, Rule::behind, v);
      }
    } else {
      ++w.rec.out_of_order;
    }
    for (std::size_t k = 0; k < queue::kModels; ++k) {
      const double excess = static_cast<double>(v) - w.est[k];
      w.est[k] = std::max(0.0, -excess);
      if (excess > 0.0) {
        take_l2(ts, w, k, excess);
      }
    }
    w.others -= v;
    if (w.others == 0) {
      take(ts, s, w, kChecked, Rule::sweep, w.rec.shares);
    }
    clamp(w);
  }

  // A new order (or a replaced one at a new price) reaches the book.
  void arrive(std::uint64_t ts, Sym& s, Side side, Shares n, Price p) {
    for (Live& w : s.active) {
      if (w.rec.side == side) {
        if (w.rec.price == p) {
          w.others += n;
        }
      } else if (crosses(w.rec.side, w.rec.price, p)) {
        reached(ts, s, w, Rule::lock, n);
      }
    }
  }

  // c shares of x left its level without a print there.
  void left_level(Sym& s, const Ord& x, Shares c) {
    for (Live& w : s.active) {
      if (w.rec.side != x.side || w.rec.price != x.price) {
        continue;
      }
      if (x.seq < w.seq) {
        w.ahead -= c;
      }
      cancel_l2(w, c);
      w.others -= c;
      clamp(w);
    }
  }
  // Same-price replace: x goes to the back with n shares; L2 sees the net change.
  void replaced_in_place(Sym& s, const Ord& x, Shares n) {
    for (Live& w : s.active) {
      if (w.rec.side != x.side || w.rec.price != x.price) {
        continue;
      }
      if (x.seq < w.seq) {
        w.ahead -= x.shares;
      }
      if (n < x.shares) {
        cancel_l2(w, x.shares - n);
      }
      w.others = w.others - x.shares + n;
      clamp(w);
    }
  }
  void cancel_l2(Live& w, Shares c) {
    for (std::size_t k = 0; k < queue::kModels; ++k) {
      w.est[k] = queue::after_cancel(static_cast<queue::Model>(k), w.est[k], static_cast<double>(w.others),
                                     static_cast<double>(c), o_.calibration);
    }
  }
  static void clamp(Live& w) {
    for (double& e : w.est) {
      e = std::clamp(e, 0.0, static_cast<double>(w.others));
    }
  }

  // ---- shadow mode --------------------------------------------------------------
  [[nodiscard]] bool shadowed(const Sym& s, OrderRef ref, Side side, Price p) const {
    if (o_.shadow == 0 || !open_ || !s.trading || book::splitmix64(ref) % o_.shadow != 0) {
      return false;
    }
    const auto b = book_.best(s.locate, side);
    return b && b->price == p;
  }
  // V takes the place in line the real order is about to get; the real order,
  // added right after, is the first one behind V.
  void shadow(std::uint64_t ts, Sym& s, OrderRef ref, Side side, Shares n, Price p) {
    Live w;
    w.rec.id = next_id_++;
    w.rec.locate = s.locate;
    w.rec.side = side;
    w.rec.price = p;
    w.rec.shares = n;
    w.rec.decided = ts;
    w.rec.at_decision = quote(s);
    w.rec.twin = ref;
    place(s, w);
    w.others += n;  // the real order itself
    s.active.push_back(w);
  }

  // ---- real orders ----------------------------------------------------------------
  std::uint32_t alloc(const Ord& x) {
    if (!free_.empty()) {
      const std::uint32_t i = free_.back();
      free_.pop_back();
      ords_[i] = x;
      return i;
    }
    ords_.push_back(x);
    return static_cast<std::uint32_t>(ords_.size() - 1);
  }
  void reduce(Sym& s, std::uint32_t i, OrderRef ref, Shares n) {
    if (n >= ords_[i].shares) {
      erase(s, i, ref);
    } else {
      ords_[i].shares -= n;
    }
  }
  void erase(Sym& s, std::uint32_t i, OrderRef ref) {
    index_.erase(ref);
    free_.push_back(i);
    if (o_.shadow != 0) {
      for (std::size_t j = 0; j < s.active.size(); ++j) {
        if (s.active[j].rec.twin == ref) {
          end(s, j, Status::twin);
          break;
        }
      }
    }
  }

  SimOptions o_;
  book::FastBook book_;
  book::PagedRefIndex index_;
  std::vector<Ord> ords_;
  std::vector<std::uint32_t> free_;
  std::unordered_map<std::string, std::size_t> want_;
  std::array<std::int32_t, 65536> slot_of_{};
  std::vector<Sym> syms_;
  std::priority_queue<Timer, std::vector<Timer>, std::greater<>> timers_;
  std::unordered_map<std::uint64_t, Parked> parked_;
  std::vector<Record> records_;
  std::uint64_t next_decision_;
  std::uint64_t timer_no_ = 0;
  std::uint64_t next_id_ = 1;
  std::uint64_t next_seq_ = 0;
  std::uint64_t msg_ = 0;
  bool open_ = false;
};

}  // namespace itchbook::passive
