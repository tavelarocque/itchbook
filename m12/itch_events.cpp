// itch-events: one day of ITCH to one file of events per stock (m12/events.hpp).
//
//   itch-events --symbols A,B,... --out DIR FILE|-        writes DIR/A.ev, DIR/B.ev, ...

#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <exception>
#include <filesystem>
#include <fstream>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

#include "events.hpp"
#include "itchbook/book/ref_index.hpp"
#include "itchbook/io/source.hpp"
#include "itchbook/itch/stream.hpp"

namespace {

using namespace itchbook;  // NOLINT(google-build-using-namespace)
using m12::Kind;

struct Stock {
  std::string symbol;
  char category = ' ';
  bool seen = false;
  std::ofstream file;
  std::vector<m12::Event> pending;
  std::uint64_t events = 0;
  std::vector<std::uint32_t> left;   // shares left of each order
  std::vector<std::uint8_t> side;    // 0 buy, 1 sell

  void put(const m12::Event& e) {
    pending.push_back(e);
    ++events;
    if (pending.size() == 1U << 16U) {
      flush();
    }
  }
  void flush() {
    file.write(reinterpret_cast<const char*>(pending.data()),
               static_cast<std::streamsize>(pending.size() * sizeof(m12::Event)));
    pending.clear();
  }
  void head() {
    m12::Head h{};
    std::memcpy(h.magic, "ITCHEV1", 8);
    std::memcpy(h.symbol, symbol.data(), std::min<std::size_t>(symbol.size(), 8));
    h.orders = static_cast<std::uint32_t>(left.size());
    h.category = category;
    h.events = events;
    file.seekp(0);
    file.write(reinterpret_cast<const char*>(&h), sizeof h);
  }
};

struct Writer : itch::NullHandler {
  using NullHandler::on;
  std::vector<Stock> stocks;
  std::array<std::int16_t, 65536> slot{};
  book::PagedRefIndex index;  // order reference -> number within its stock

  Writer() { slot.fill(-1); }

  [[nodiscard]] Stock* find(book::Locate l) {
    const int i = slot[l];
    return i < 0 ? nullptr : &stocks[static_cast<std::size_t>(i)];
  }
  void on(const itch::StockDirectory& m) {
    std::string_view s = m.stock();
    while (!s.empty() && s.back() == ' ') {
      s.remove_suffix(1);
    }
    for (std::size_t i = 0; i < stocks.size(); ++i) {
      if (stocks[i].symbol == s) {
        slot[m.stock_locate()] = static_cast<std::int16_t>(i);
        stocks[i].category = m.market_category();
        stocks[i].seen = true;
      }
    }
  }
  void on(const itch::StockTradingAction& m) {
    if (Stock* s = find(m.stock_locate())) {
      s->put(m12::event(m.timestamp(), Kind::state, 0, 0, 0, 0, m.trading_state() == 'T' ? 1 : 0));
    }
  }
  template <class Add>
  void added(const Add& m) {
    Stock* s = find(m.stock_locate());
    if (s == nullptr || m.shares() == 0 || (m.side() != 'B' && m.side() != 'S') ||
        index.find(m.order_ref()) != book::kNoSlot) {
      return;
    }
    const unsigned side = m.side() == 'B' ? 0 : 1;
    s->put(m12::event(m.timestamp(), Kind::add, side, enter(*s, m.order_ref(), side, m.shares()), 0, m.price(),
                      m.shares()));
  }
  void on(const itch::AddOrder& m) { added(m); }
  void on(const itch::AddOrderMpid& m) { added(m); }
  void on(const itch::OrderExecuted& m) {
    reduce(m.timestamp(), m.stock_locate(), m.order_ref(), m.executed_shares(), Kind::execute);
  }
  void on(const itch::OrderExecutedWithPrice& m) {
    reduce(m.timestamp(), m.stock_locate(), m.order_ref(), m.executed_shares(), Kind::off_price);
  }
  void on(const itch::OrderCancel& m) {
    reduce(m.timestamp(), m.stock_locate(), m.order_ref(), m.cancelled_shares(), Kind::cancel);
  }
  void on(const itch::OrderDelete& m) {
    reduce(m.timestamp(), m.stock_locate(), m.order_ref(), UINT32_MAX, Kind::cancel);
  }
  void on(const itch::OrderReplace& m) {
    Stock* s = find(m.stock_locate());
    const std::uint32_t i = s != nullptr ? index.find(m.original_order_ref()) : book::kNoSlot;
    if (i == book::kNoSlot ||
        (m.new_order_ref() != m.original_order_ref() && index.find(m.new_order_ref()) != book::kNoSlot)) {
      return;
    }
    if (m.shares() == 0) {
      reduce(m.timestamp(), m.stock_locate(), m.original_order_ref(), UINT32_MAX, Kind::cancel);
      return;
    }
    index.erase(m.original_order_ref());
    s->left[i] = 0;
    const unsigned side = s->side[i];
    const std::uint32_t k = enter(*s, m.new_order_ref(), side, m.shares());
    s->put(m12::event(m.timestamp(), Kind::replace, side, i, k, m.price(), m.shares()));
  }
  void on(const itch::Trade& m) {
    if (Stock* s = find(m.stock_locate())) {
      s->put(m12::event(m.timestamp(), Kind::hidden, 0, 0, 0, m.price(), m.shares()));
    }
  }

 private:
  std::uint32_t enter(Stock& s, book::OrderRef ref, unsigned side, std::uint32_t shares) {
    const auto k = static_cast<std::uint32_t>(s.left.size());
    s.left.push_back(shares);
    s.side.push_back(static_cast<std::uint8_t>(side));
    index.insert(ref, k);
    return k;
  }
  void reduce(std::uint64_t ts, book::Locate l, book::OrderRef ref, std::uint32_t shares, Kind k) {
    Stock* s = find(l);
    const std::uint32_t i = s != nullptr ? index.find(ref) : book::kNoSlot;
    if (i == book::kNoSlot) {
      return;
    }
    const std::uint32_t v = std::min(shares, s->left[i]);
    if (v == 0) {
      return;
    }
    s->left[i] -= v;
    if (s->left[i] == 0) {
      index.erase(ref);
    }
    s->put(m12::event(ts, k, s->side[i], i, 0, 0, v));
  }
};

int usage() {
  std::fprintf(stderr, "usage: itch-events --symbols A,B,... --out DIR FILE|-\n");
  return 1;
}

}  // namespace

int main(int argc, char** argv) {
  try {
    std::string path;
    std::string out;
    const auto h = std::make_unique<Writer>();
    for (int i = 1; i < argc; ++i) {
      const std::string_view a = argv[i];
      const bool more = i + 1 < argc;
      if (a == "--symbols" && more) {
        std::istringstream ss(argv[++i]);
        for (std::string s; std::getline(ss, s, ',');) {
          h->stocks.emplace_back().symbol = s;
        }
      } else if (a == "--out" && more) {
        out = argv[++i];
      } else if (path.empty() && (a == "-" || !a.starts_with("-"))) {
        path = a;
      } else {
        return usage();
      }
    }
    if (path.empty() || out.empty() || h->stocks.empty() || h->stocks.size() > 10'000) {
      return usage();
    }
    std::filesystem::create_directories(out);
    for (Stock& s : h->stocks) {
      s.file.open(out + "/" + s.symbol + ".ev.part", std::ios::binary | std::ios::trunc);
      s.head();
    }
    const auto src = io::open_source(path);
    const itch::StreamStats st = itch::parse_stream(*src, *h);
    int bad = st.clean() ? 0 : 2;
    if (bad != 0) {
      std::fprintf(stderr, "itch-events: the input is damaged or truncated\n");
    }
    for (Stock& s : h->stocks) {
      s.flush();
      s.head();
      s.file.close();
      if (!s.file) {
        throw std::runtime_error("cannot write " + s.symbol);
      }
      if (!s.seen) {
        std::fprintf(stderr, "itch-events: %s is not in the file\n", s.symbol.c_str());
      }
      if (bad == 0) {  // a file without .part is a whole day
        std::filesystem::rename(out + "/" + s.symbol + ".ev.part", out + "/" + s.symbol + ".ev");
      }
      std::printf("%s\t%llu\n", s.symbol.c_str(), static_cast<unsigned long long>(s.events));
    }
    return bad;
  } catch (const std::exception& e) {
    std::fprintf(stderr, "itch-events: %s\n", e.what());
    return 1;
  }
}
