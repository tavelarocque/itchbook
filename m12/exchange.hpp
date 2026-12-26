#pragma once
// An exchange for backtests: replays one stock's day (m12/events.hpp) and lets a
// strategy's orders stand in the real queues (docs/src/m12_simulator.md).
//
// Time. Moment t means: after every message stamped t or earlier, and after
// every order or cancel of ours that arrives at t or earlier. The strategy looks
// at the book as it stands at some moment, and what it sends arrives `delay`
// nanoseconds later. That one number is the whole trip, feed to order, because
// only the sum of the two legs matters to a strategy that reacts to the feed.
//
// Place. Orders only ever join a queue at the back, and events.hpp numbers a
// stock's orders in the order they came. So a real order stands before ours if
// its number is below the one that was next when ours arrived. `ahead` is the
// exact count of such shares. `guess` is what one of M4's models makes of the
// same queue from sizes and prints alone. Options::queue says which of the two
// decides the fills; both are always kept.
//
// Fills are those of M6 to M10 (m8/ghost.hpp), for several orders at a time: a
// print can fill our orders for no more shares than it had, best price first and
// then the older order. Nothing we do changes the replayed book.

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <deque>
#include <map>
#include <span>
#include <vector>

#include "events.hpp"
#include "itchbook/book/types.hpp"
#include "itchbook/queue/models.hpp"

namespace itchbook::m12 {

inline constexpr int kDrawn = static_cast<int>(queue::kModels);

enum class Rule : std::uint8_t { strict, checked, lock };
enum class Status : std::uint8_t { sent, resting, filled, cancelled, rejected, halted };
// What filled an order: a print at its price that got past the queue, a print beyond its price, a hidden trade beyond
// its price, a trade that took the whole level (checked), an order arriving from the other side (lock), or our own
// order that took what was displayed.
enum class Why : std::uint8_t { print, through, hidden, swept, locked, took };

enum Wake : std::uint32_t { kPrice = 1, kSize = 2, kOrders = 4, kTrading = 8 };

// These three are read from Python as they stand.
struct State {
  std::uint64_t now = 0;
  std::int64_t bid_size = 0;
  std::int64_t ask_size = 0;
  std::int64_t position = 0;  // shares
  std::int64_t cash = 0;      // 1/10000 dollar, without fees
  std::uint32_t bid = 0;      // 0 = that side is empty
  std::uint32_t ask = 0;
  std::uint32_t trading = 0;
  std::uint32_t orders = 0;  // how many we ever sent
  std::uint32_t fills = 0;
  std::uint32_t resting = 0;
};
struct Order {
  std::uint64_t sent = 0;
  std::uint64_t arrives = 0;
  std::uint64_t ended = 0;
  std::int64_t ahead = 0;    // exact
  double guess = 0;          // the model's
  std::int64_t ahead0 = 0;   // on arrival
  std::uint32_t behind = 0;  // number of the first real order behind it
  std::uint32_t price = 0;
  std::uint32_t shares = 0;
  std::uint32_t left = 0;
  std::uint8_t side = 0;  // 0 buy, 1 sell
  std::uint8_t take = 0;  // 1 = trade at once with what is displayed, up to the price, and drop the rest
  Status status = Status::sent;
  std::uint8_t cancelling = 0;
  std::uint8_t paused = 0;  // keeps its place and trades with nobody. No exchange offers this: it is a what-if.
  std::uint32_t draws = 0;
};
struct Fill {
  std::uint64_t ts;
  std::uint32_t order;
  std::uint32_t price;
  std::uint32_t shares;
  std::uint32_t
      ahead;  // shares really ahead at that moment: above zero, the guess was wrong and this fill is too early
  std::uint8_t side;
  Why why;
  std::uint16_t zero;
  std::uint32_t none;
};
static_assert(sizeof(State) == 64 && sizeof(Order) == 80 && sizeof(Fill) == 32);

// What left the queues of our orders without a print, by the real share of the queue ahead of the order at the time: as
// price-level data shows it, and what it really moved our order up. A guess that also expects the moves nobody can see
// is fitted to the second over the first.
struct Flow {
  std::array<double, queue::Calibration::kBins> seen{};
  std::array<double, queue::Calibration::kBins> moved{};
};

struct Options {
  int queue = -1;  // -1 = the exact place, otherwise a queue::Model or kDrawn
  Rule rule = Rule::checked;
  std::uint64_t delay = 1'000'000;
  queue::Calibration calibration;
};

class Exchange {
 public:
  Exchange(std::span<const Event> events, std::uint32_t orders, Options o) : ev_(events), o_(o), real_(orders) {}

  // ---- the strategy's side ---------------------------------------------------------------
  // Go on until something in `wake` has happened, but not past `until`. Returns what happened on the way.
  std::uint32_t step(std::uint64_t until, std::uint32_t wake) {
    std::uint32_t all = 0;
    for (;;) {
      std::uint64_t t = UINT64_MAX;
      if (next_ < ev_.size()) {
        t = ev_[next_].ts();
      }
      if (!way_.empty()) {
        t = std::min(t, way_.front().at);
      }
      t = std::max(t, s_.now);
      if (t > until || (next_ == ev_.size() && way_.empty())) {
        s_.now = std::max(s_.now, until);
        return all;
      }
      s_.now = t;
      while (next_ < ev_.size() && ev_[next_].ts() <= t) {
        apply(ev_[next_++]);
      }
      while (!way_.empty() && way_.front().at <= t) {
        const Way w = way_.front();
        way_.pop_front();
        if (w.what == What::order) {
          arrive(w.order);
        } else if (w.what == What::cancel) {
          withdraw(w.order);
        } else {
          orders_[w.order].paused = w.what == What::pause ? 1 : 0;
        }
      }
      all |= look();
      if ((all & wake) != 0) {
        return all;
      }
    }
  }
  std::uint32_t send(unsigned side, std::uint32_t price, std::uint32_t shares, bool take) {
    Order x;
    x.sent = s_.now;
    x.arrives = s_.now + o_.delay;
    x.price = price;
    x.shares = x.left = shares;
    x.side = side == 0 ? 0 : 1;
    x.take = take ? 1 : 0;
    const auto id = static_cast<std::uint32_t>(orders_.size());
    orders_.push_back(x);
    way_.push_back({x.arrives, id, What::order});
    s_.orders = id + 1;
    return id;
  }
  void cancel(std::uint32_t id) {
    if (id < orders_.size() && orders_[id].cancelling == 0) {
      orders_[id].cancelling = 1;
      way_.push_back({s_.now + o_.delay, id, What::cancel});
    }
  }
  void pause(std::uint32_t id, bool on) {
    if (id < orders_.size()) {
      way_.push_back({s_.now + o_.delay, id, on ? What::pause : What::resume});
    }
  }
  [[nodiscard]] const State& state() const noexcept { return s_; }
  [[nodiscard]] const std::vector<Order>& orders() const noexcept { return orders_; }
  [[nodiscard]] const std::vector<Fill>& fills() const noexcept { return fills_; }
  [[nodiscard]] const Flow& flow() const noexcept { return flow_; }
  // The first n prices of a side with their displayed shares; returns how many there are.
  std::size_t depth(unsigned side, std::size_t n, std::uint32_t* price, std::int64_t* shares) const {
    std::size_t k = 0;
    for (const auto& [p, size] : book_[side == 0 ? 0 : 1]) {
      if (k == n) {
        break;
      }
      price[k] = price_of(p);
      shares[k++] = size;
    }
    return k;
  }
  [[nodiscard]] std::int64_t size_at(unsigned side, std::uint32_t price) const {
    const Book& b = book_[side == 0 ? 0 : 1];
    const auto it = b.find(key(side, price));
    return it == b.end() ? 0 : it->second;
  }

 private:
  struct Real {
    std::uint32_t price = 0;
    std::uint32_t shares = 0;
  };
  enum class What : std::uint8_t { order, cancel, pause, resume };
  struct Way {  // something of ours that has not arrived yet
    std::uint64_t at;
    std::uint32_t order;
    What what;
  };
  using Book = std::map<std::int64_t, std::int64_t>;  // best price first -> displayed shares

  [[nodiscard]] static std::int64_t key(unsigned side, std::uint32_t p) {
    return side == 0 ? -static_cast<std::int64_t>(p) : static_cast<std::int64_t>(p);
  }
  [[nodiscard]] static std::uint32_t price_of(std::int64_t k) { return static_cast<std::uint32_t>(k < 0 ? -k : k); }
  // Price a is served before price b on this side.
  [[nodiscard]] static bool better(unsigned side, std::uint32_t a, std::uint32_t b) {
    return side == 0 ? a > b : a < b;
  }

  // ---- messages --------------------------------------------------------------------------
  void apply(const Event& e) {
    const unsigned side = e.side();
    switch (e.kind()) {
      case Kind::add:
        enter(side, e.id, e.price, e.shares);
        reached(side ^ 1U, e.price, e.shares, Why::locked);
        break;
      case Kind::execute: {
        const std::uint32_t p = real_[e.id].price;
        const std::int64_t others = leave(side, e.id, e.shares);
        printed(side, e.id, p, e.shares, others);
        break;
      }
      case Kind::off_price:
      case Kind::cancel: {
        const std::uint32_t p = real_[e.id].price;
        const std::int64_t others = leave(side, e.id, e.shares);
        gone(side, e.id, p, e.shares, others + e.shares, e.shares);
        break;
      }
      case Kind::replace: {
        const Real x = real_[e.id];
        const std::int64_t others = leave(side, e.id, x.shares);
        enter(side, e.next, e.price, e.shares);
        if (e.price == x.price) {  // sizes show only the difference
          gone(side, e.id, x.price, x.shares, others + x.shares, e.shares < x.shares ? x.shares - e.shares : 0);
        } else {
          gone(side, e.id, x.price, x.shares, others + x.shares, x.shares);
          reached(side ^ 1U, e.price, e.shares, Why::locked);
        }
        break;
      }
      case Kind::hidden:
        beyond(0, e.price, e.shares);
        beyond(1, e.price, e.shares);
        break;
      case Kind::state:
        s_.trading = e.shares;
        news_ |= kTrading;
        if (s_.trading == 0) {
          for (std::vector<std::uint32_t>& mine : mine_) {
            for (const std::uint32_t id : mine) {
              end(orders_[id], Status::halted);
            }
            mine.clear();
          }
        }
        break;
    }
  }
  void enter(unsigned side, std::uint32_t id, std::uint32_t p, std::uint32_t n) {
    real_[id] = {p, n};
    book_[side][key(side, p)] += n;
    came_ = id + 1;
  }
  // Take n shares from a real order; returns what is left at its price.
  std::int64_t leave(unsigned side, std::uint32_t id, std::uint32_t n) {
    real_[id].shares -= n;
    const auto it = book_[side].find(key(side, real_[id].price));
    it->second -= n;
    const std::int64_t left = it->second;
    if (left == 0) {
      book_[side].erase(it);
    }
    return left;
  }

  // ---- our orders ------------------------------------------------------------------------
  void arrive(std::uint32_t id) {
    Order& x = orders_[id];
    const Book& opposite = book_[x.side ^ 1U];
    const bool meets = !opposite.empty() && !better(x.side, price_of(opposite.begin()->first), x.price);
    if (s_.trading == 0 || (meets && x.take == 0)) {
      end(x, Status::rejected);
      return;
    }
    if (x.take != 0) {
      for (const auto& [k, size] : opposite) {
        if (x.left == 0 || better(x.side, price_of(k), x.price)) {
          break;
        }
        fill(id, price_of(k), static_cast<std::uint32_t>(std::min<std::int64_t>(size, x.left)), Why::took);
      }
      if (x.left > 0) {
        end(x, Status::cancelled);
      }
      return;
    }
    x.status = Status::resting;
    x.behind = came_;
    x.ahead = x.ahead0 = size_at(x.side, x.price);
    x.guess = static_cast<double>(x.ahead);
    std::vector<std::uint32_t>& mine = mine_[x.side];
    const auto after = std::find_if(mine.begin(), mine.end(),
                                    [&](std::uint32_t k) { return better(x.side, x.price, orders_[k].price); });
    mine.insert(after, id);
    ++s_.resting;
    news_ |= kOrders;
  }
  void withdraw(std::uint32_t id) {
    Order& x = orders_[id];
    if (x.status == Status::resting) {
      std::vector<std::uint32_t>& mine = mine_[x.side];
      mine.erase(std::find(mine.begin(), mine.end(), id));
      end(x, Status::cancelled);
    }
  }
  void end(Order& x, Status s) {
    s_.resting -= x.status == Status::resting ? 1 : 0;
    x.status = s;
    x.ended = s_.now;
    news_ |= kOrders;
  }
  std::uint32_t fill(std::uint32_t id, std::uint32_t price, std::uint32_t n, Why why) {
    Order& x = orders_[id];
    const std::uint32_t got = x.paused != 0 ? 0 : std::min(n, x.left);
    if (got == 0) {
      return 0;
    }
    x.left -= got;
    fills_.push_back({s_.now, id, price, got, static_cast<std::uint32_t>(x.ahead), x.side, why, 0, 0});
    s_.fills = static_cast<std::uint32_t>(fills_.size());
    const std::int64_t sign = x.side == 0 ? 1 : -1;
    s_.position += sign * got;
    s_.cash -= sign * static_cast<std::int64_t>(price) * got;
    news_ |= kOrders;
    if (x.left == 0) {
      end(x, Status::filled);
    }
    return got;
  }
  void tidy(unsigned side) {
    std::erase_if(mine_[side], [&](std::uint32_t k) { return orders_[k].status != Status::resting; });
  }
  // Is there nobody before this order? A guess is a fraction, so less than half a share counts as nobody.
  [[nodiscard]] bool first(const Order& x) const { return o_.queue < 0 ? x.ahead == 0 : x.guess < 0.5; }

  // Real order `id` was executed at price p for n shares, and `others` shares are left there.
  void printed(unsigned side, std::uint32_t id, std::uint32_t p, std::uint32_t n, std::int64_t others) {
    if (mine_[side].empty()) {
      return;
    }
    std::int64_t taken = 0;  // by our orders that are served earlier
    for (const std::uint32_t k : mine_[side]) {
      Order& x = orders_[k];
      if (better(side, p, x.price)) {
        break;
      }
      if (x.price != p) {
        taken += first(x) ? fill(k, x.price, rest(n, taken), Why::through) : 0;
        continue;
      }
      const double past =
          std::max(0.0, static_cast<double>(n) - x.guess);  // the model's: shares that got past the queue
      x.guess = std::max(0.0, x.guess - static_cast<double>(n));
      std::int64_t reach = 0;
      if (id < x.behind) {
        x.ahead -= n;
      } else if (x.ahead == 0) {
        reach = n;
      }
      if (o_.queue >= 0) {
        reach = std::llround(past);
      }
      taken += fill(k, p, rest(reach, taken), Why::print);
      if (others == 0 && o_.rule == Rule::checked) {  // a trade took the whole level, so it would have reached us
        fill(k, p, x.left, Why::swept);
      }
    }
    tidy(side);
  }
  // n shares of real order `id` left price p without a print there. Sizes fell from `others` by `seen`.
  void gone(unsigned side, std::uint32_t id, std::uint32_t p, std::uint32_t n, std::int64_t others,
            std::uint32_t seen) {
    for (const std::uint32_t k : mine_[side]) {
      Order& x = orders_[k];
      if (x.price != p) {
        continue;
      }
      const std::size_t bin = queue::Calibration::bin(static_cast<double>(x.ahead) / static_cast<double>(others));
      flow_.seen[bin] += seen;
      flow_.moved[bin] += id < x.behind ? n : 0;
      x.ahead -= id < x.behind ? n : 0;
      if (seen > 0) {
        x.guess = o_.queue == kDrawn ? drawn(k, x, others, seen) : expected(x, others, seen);
      }
    }
  }
  [[nodiscard]] double expected(const Order& x, std::int64_t others, std::uint32_t seen) const {
    return queue::after_cancel(o_.queue < 0 ? queue::Model::pessimistic : static_cast<queue::Model>(o_.queue), x.guess,
                               static_cast<double>(others), static_cast<double>(seen), o_.calibration);
  }
  // All or nothing: the shares that left were ahead of us with the probability that the curve gives, and behind us
  // otherwise. On average this is the calibrated guess. The number drawn depends only on the order and on how many
  // withdrawals it has seen, so a run can be repeated.
  [[nodiscard]] double drawn(std::uint32_t id, Order& x, std::int64_t others, std::uint32_t seen) const {
    const double u = static_cast<double>(book::splitmix64((std::uint64_t{id} << 32U) + x.draws++) >> 11U) * 0x1p-53;
    const auto all = static_cast<double>(others);
    const double left = u < o_.calibration(x.guess / all) ? x.guess - seen : x.guess;
    return std::clamp(left, 0.0, std::min(x.guess, all - seen));
  }
  // A new order reaches price p from the other side. It would have traded with ours.
  void reached(unsigned side, std::uint32_t p, std::uint32_t n, Why why) {
    if (o_.rule != Rule::lock || mine_[side].empty()) {
      return;
    }
    std::int64_t taken = 0;
    for (const std::uint32_t k : mine_[side]) {
      if (better(side, p, orders_[k].price)) {
        break;
      }
      taken += first(orders_[k]) ? fill(k, orders_[k].price, rest(n, taken), why) : 0;
    }
    tidy(side);
  }
  // A hidden order traded at p. If that is beyond our price, the trade would have met us first.
  void beyond(unsigned side, std::uint32_t p, std::uint32_t n) {
    if (mine_[side].empty()) {
      return;
    }
    std::int64_t taken = 0;
    for (const std::uint32_t k : mine_[side]) {
      if (!better(side, orders_[k].price, p)) {
        break;
      }
      taken += first(orders_[k]) ? fill(k, orders_[k].price, rest(n, taken), Why::hidden) : 0;
    }
    tidy(side);
  }
  [[nodiscard]] static std::uint32_t rest(std::int64_t n, std::int64_t taken) {
    return static_cast<std::uint32_t>(std::max<std::int64_t>(0, n - taken));
  }

  // ---- the end of a moment ---------------------------------------------------------------
  std::uint32_t look() {
    std::uint32_t changed = news_;
    news_ = 0;
    const auto top = [&](const Book& b, std::uint32_t& p, std::int64_t& n) {
      const std::uint32_t price = b.empty() ? 0 : price_of(b.begin()->first);
      const std::int64_t size = b.empty() ? 0 : b.begin()->second;
      changed |= price != p ? kPrice : 0U;
      changed |= size != n ? kSize : 0U;
      p = price;
      n = size;
    };
    top(book_[0], s_.bid, s_.bid_size);
    top(book_[1], s_.ask, s_.ask_size);
    return changed;
  }

  std::span<const Event> ev_;
  std::size_t next_ = 0;
  Options o_;
  std::vector<Real> real_;
  std::array<Book, 2> book_;
  std::uint32_t came_ = 0;  // the number the next real order will have
  std::vector<Order> orders_;
  std::vector<Fill> fills_;
  std::array<std::vector<std::uint32_t>, 2> mine_;  // resting orders of ours, the one served first in front
  std::deque<Way> way_;
  State s_;
  std::uint32_t news_ = 0;
  Flow flow_;
};

}  // namespace itchbook::m12
