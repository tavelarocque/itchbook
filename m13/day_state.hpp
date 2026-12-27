#pragma once
// What a server has to remember to tell somebody who comes late where the day
// stands: the system events, every stock with its trading state and short sale
// rule, and every order that is still there.
//
// It is written out in ITCH's own messages, as NASDAQ's GLIMPSE does it. An
// order that has been executed or cancelled in part is an ordinary new order
// with the shares it has left. An order that was replaced has the number, the
// price and the time of its last replacement. The orders are written in the
// order in which they joined the book, so whoever adds them one after the other
// gets every queue in the right order without being told about places.

#include <algorithm>
#include <array>
#include <cstdint>
#include <cstring>
#include <limits>
#include <vector>

#include "itchbook/book/ref_index.hpp"
#include "itchbook/itch/dispatch.hpp"
#include "itchbook/itch/messages.hpp"
#include "mold.hpp"

namespace itchbook::m13 {

class DayState {
 public:
  void on(Bytes m) { itch::decode(m.data(), m.size(), *this); }
  [[nodiscard]] std::size_t live_orders() const noexcept { return live_; }

  // Calls out(Bytes) for every message of the picture.
  template <class Out>
  void write(Out&& out) const {
    for (const auto& s : events_) {
      out(Bytes{s});
    }
    for (const std::uint16_t l : seen_) {
      out(Bytes{stocks_[l].directory});
    }
    for (const std::uint16_t l : seen_) {
      if (stocks_[l].action[0] != 0) {
        out(Bytes{stocks_[l].action});
      }
    }
    for (const std::uint16_t l : seen_) {
      if (stocks_[l].short_sale[0] != 0) {
        out(Bytes{stocks_[l].short_sale});
      }
    }
    for (const std::uint16_t l : seen_) {
      for (const auto& halt : stocks_[l].halts) {
        if (halt[0] != 0) {
          out(Bytes{halt});
        }
      }
    }
    std::vector<std::uint32_t> order;
    order.reserve(live_);
    for (std::uint32_t k = 0; k < orders_.size(); ++k) {
      if (orders_[k].joined != 0) {
        order.push_back(k);
      }
    }
    std::sort(order.begin(), order.end(),
              [&](std::uint32_t a, std::uint32_t b) { return orders_[a].joined < orders_[b].joined; });
    for (const std::uint32_t k : order) {
      const Order& o = orders_[k];
      std::array<std::uint8_t, 40> b{};
      const bool named = o.owner[0] != 0;
      b[0] = named ? 'F' : 'A';
      put16(b.data() + 1, o.locate);
      put16(b.data() + 3, o.tracking);
      std::array<std::uint8_t, 8> t{};
      put64(t.data(), o.time);
      std::memcpy(b.data() + 5, t.data() + 2, 6);
      put64(b.data() + 11, o.ref);
      b[19] = o.side;
      put32(b.data() + 20, o.shares);
      std::memcpy(b.data() + 24, stocks_[o.locate].directory.data() + 11, 8);
      put32(b.data() + 32, o.price);
      std::memcpy(b.data() + 36, o.owner.data(), 4);
      out(Bytes{b.data(), named ? 40U : 36U});
    }
  }

  // The ITCH messages that matter. Everything else leaves the picture as it is.
  void on(const itch::SystemEvent& m) { keep(events_.emplace_back(), m.data()); }
  void on(const itch::StockDirectory& m) {
    Stock& s = stocks_[m.stock_locate()];
    if (s.directory[0] == 0) {
      seen_.push_back(m.stock_locate());
    }
    keep(s.directory, m.data());
  }
  void on(const itch::StockTradingAction& m) { keep(stocks_[m.stock_locate()].action, m.data()); }
  void on(const itch::RegShoRestriction& m) { keep(stocks_[m.stock_locate()].short_sale, m.data()); }
  // A halt of one of NASDAQ's three markets. Each has a state of its own.
  void on(const itch::OperationalHalt& m) {
    const char market = m.market_code();
    keep(stocks_[m.stock_locate()].halts[market == 'Q' ? 0 : market == 'B' ? 1 : 2], m.data());
  }
  void on(const itch::AddOrder& m) { add(m, {}); }
  void on(const itch::AddOrderMpid& m) {
    std::array<std::uint8_t, 4> owner{};
    std::memcpy(owner.data(), m.data() + 36, 4);
    add(m, owner);
  }
  void on(const itch::OrderExecuted& m) { reduce(m.order_ref(), m.executed_shares()); }
  void on(const itch::OrderExecutedWithPrice& m) { reduce(m.order_ref(), m.executed_shares()); }
  void on(const itch::OrderCancel& m) { reduce(m.order_ref(), m.cancelled_shares()); }
  void on(const itch::OrderDelete& m) { reduce(m.order_ref(), std::numeric_limits<std::uint32_t>::max()); }
  void on(const itch::OrderReplace& m) {
    const std::uint32_t k = index_.find(m.original_order_ref());
    if (k == book::kNoSlot) {
      return;
    }
    Order o = orders_[k];
    drop(k);
    if (m.shares() == 0) {
      return;
    }
    o.ref = m.new_order_ref();
    o.shares = m.shares();
    o.price = m.price();
    o.time = m.timestamp();
    o.tracking = m.tracking_number();
    insert(o);
  }
  template <class M>
  void on(const M& /*m*/) {}

 private:
  struct Stock {
    std::array<std::uint8_t, 39> directory{};
    std::array<std::uint8_t, 25> action{};
    std::array<std::uint8_t, 20> short_sale{};
    std::array<std::array<std::uint8_t, 21>, 3> halts{};
  };
  struct Order {
    std::uint64_t ref = 0;
    std::uint64_t joined = 0;  // counts the orders of the day, 0 = this place is free
    std::uint64_t time = 0;
    std::uint32_t shares = 0;
    std::uint32_t price = 0;
    std::array<std::uint8_t, 4> owner{};
    std::uint16_t locate = 0;
    std::uint16_t tracking = 0;
    std::uint8_t side = 0;
  };

  static void put32(std::uint8_t* p, std::uint32_t v) noexcept {
    put16(p, static_cast<std::uint16_t>(v >> 16U));
    put16(p + 2, static_cast<std::uint16_t>(v));
  }
  template <std::size_t N>
  static void keep(std::array<std::uint8_t, N>& where, const std::uint8_t* m) {
    std::memcpy(where.data(), m, N);
  }
  template <class M>
  void add(const M& m, std::array<std::uint8_t, 4> owner) {
    if (index_.find(m.order_ref()) != book::kNoSlot) {
      return;
    }
    Order o;
    o.ref = m.order_ref();
    o.time = m.timestamp();
    o.shares = m.shares();
    o.price = m.price();
    o.owner = owner;
    o.locate = m.stock_locate();
    o.tracking = m.tracking_number();
    o.side = static_cast<std::uint8_t>(m.side());
    insert(o);
  }
  void insert(Order o) {
    o.joined = ++count_;
    std::uint32_t k = 0;
    if (free_.empty()) {
      k = static_cast<std::uint32_t>(orders_.size());
      orders_.push_back(o);
    } else {
      k = free_.back();
      free_.pop_back();
      orders_[k] = o;
    }
    index_.insert(o.ref, k);
    ++live_;
  }
  void drop(std::uint32_t k) {
    index_.erase(orders_[k].ref);
    orders_[k].joined = 0;
    free_.push_back(k);
    --live_;
  }
  void reduce(std::uint64_t ref, std::uint32_t n) {
    const std::uint32_t k = index_.find(ref);
    if (k == book::kNoSlot) {
      return;
    }
    if (n >= orders_[k].shares) {
      drop(k);
    } else {
      orders_[k].shares -= n;
    }
  }

  std::vector<std::array<std::uint8_t, 12>> events_;
  std::vector<Stock> stocks_ = std::vector<Stock>(65536);
  std::vector<std::uint16_t> seen_;  // stocks in the order of their first directory message
  std::vector<Order> orders_;
  std::vector<std::uint32_t> free_;
  book::PagedRefIndex index_;
  std::uint64_t count_ = 0;
  std::size_t live_ = 0;
};

}  // namespace itchbook::m13
