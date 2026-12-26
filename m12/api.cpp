// The exchange as a C library, for m12/itchsim.py.

#include <cstddef>
#include <cstdint>
#include <exception>
#include <span>
#include <vector>

#include "events.hpp"
#include "exchange.hpp"

using itchbook::m12::Event;
using itchbook::m12::Exchange;
using itchbook::m12::Kind;

extern "C" {

// 0 if the events can be replayed safely: known kinds, times that never go back, orders that exist and have the shares.
int sim_check(const Event* ev, std::uint64_t n, std::uint32_t orders) {
  try {
    std::vector<std::uint32_t> left(orders);
    std::vector<std::uint8_t> side(orders);
    std::uint32_t came = 0;
    std::uint64_t t = 0;
    for (std::uint64_t i = 0; i < n; ++i) {
      const Event& e = ev[i];
      if (e.ts() < t || e.side() > 1 || e.kind() > Kind::state) {
        return 1;
      }
      t = e.ts();
      const bool joins = e.kind() == Kind::add || e.kind() == Kind::replace;
      if (joins) {
        const std::uint32_t id = e.kind() == Kind::add ? e.id : e.next;
        if (id != came || id >= orders || e.shares == 0) {
          return 1;
        }
        if (e.kind() == Kind::replace) {
          if (e.id >= came || left[e.id] == 0 || side[e.id] != e.side()) {
            return 1;
          }
          left[e.id] = 0;
        }
        left[id] = e.shares;
        side[id] = static_cast<std::uint8_t>(e.side());
        ++came;
      } else if (e.kind() != Kind::hidden && e.kind() != Kind::state) {
        if (e.id >= came || e.shares == 0 || e.shares > left[e.id] || side[e.id] != e.side()) {
          return 1;
        }
        left[e.id] -= e.shares;
      }
    }
    return came == orders ? 0 : 1;
  } catch (const std::exception&) {
    return 2;
  }
}

Exchange* sim_new(const Event* ev, std::uint64_t n, std::uint32_t orders, int queue, int rule, std::uint64_t delay,
                  const double* phi) {
  try {
    itchbook::m12::Options o;
    o.queue = queue;
    o.rule = static_cast<itchbook::m12::Rule>(rule);
    o.delay = delay;
    if (phi != nullptr) {
      o.calibration = itchbook::queue::Calibration(std::span<const double>(phi, itchbook::queue::Calibration::kBins));
    }
    return new Exchange(std::span<const Event>(ev, n), orders, o);
  } catch (const std::exception&) {
    return nullptr;
  }
}
void sim_free(Exchange* x) { delete x; }
std::uint32_t sim_step(Exchange* x, std::uint64_t until, std::uint32_t wake) { return x->step(until, wake); }
std::uint32_t sim_send(Exchange* x, unsigned side, std::uint32_t price, std::uint32_t shares, int take) {
  return x->send(side, price, shares, take != 0);
}
void sim_cancel(Exchange* x, std::uint32_t id) { x->cancel(id); }
void sim_pause(Exchange* x, std::uint32_t id, int on) { x->pause(id, on != 0); }
const itchbook::m12::State* sim_state(const Exchange* x) { return &x->state(); }
// These two are only good until the next call.
const itchbook::m12::Order* sim_orders(const Exchange* x) { return x->orders().data(); }
const itchbook::m12::Fill* sim_fills(const Exchange* x) { return x->fills().data(); }
// 40 numbers: seen, then moved.
const double* sim_flow(const Exchange* x) { return x->flow().seen.data(); }
std::uint64_t sim_depth(const Exchange* x, unsigned side, std::uint64_t n, std::uint32_t* price, std::int64_t* shares) {
  return x->depth(side, n, price, shares);
}
std::int64_t sim_size_at(const Exchange* x, unsigned side, std::uint32_t price) { return x->size_at(side, price); }

// The best prices and trading state after every moment that changed them. Call with null to learn how many there are.
struct Quote {
  std::uint64_t ts;
  std::uint32_t bid;
  std::uint32_t ask;
  std::uint32_t trading;
  std::uint32_t zero;
};
std::uint64_t sim_quotes(const Event* ev, std::uint64_t n, std::uint32_t orders, Quote* out) {
  try {
    Exchange x(std::span<const Event>(ev, n), orders, {});
    std::uint64_t k = 0;
    while (x.step(UINT64_MAX, itchbook::m12::kPrice | itchbook::m12::kTrading) != 0) {
      const auto& s = x.state();
      if (s.now == UINT64_MAX) {
        break;
      }
      if (out != nullptr) {
        out[k] = {s.now, s.bid, s.ask, s.trading, 0};
      }
      ++k;
    }
    return k;
  } catch (const std::exception&) {
    return UINT64_MAX;
  }
}

}  // extern "C"
