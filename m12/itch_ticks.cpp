// itch-ticks: which stocks trade at a one-tick spread on a day, for the rule that picks M12's stocks.
//
//   itch-ticks FILE|-        one line for each stock of the directory
//
// Between 10:00 and 15:55, while the stock trades and both sides have a price: the seconds, the share of them at a
// spread of one cent, the average mid in dollars, and the displayed shares that were executed. No order of ours exists
// here, and nothing says what one would have earned.

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <memory>
#include <string>
#include <string_view>
#include <vector>

#include "itchbook/book/fast_book.hpp"
#include "itchbook/io/source.hpp"
#include "itchbook/itch/stream.hpp"

namespace {

using namespace itchbook;  // NOLINT(google-build-using-namespace)

constexpr std::uint64_t kSecond = 1'000'000'000U;
constexpr std::uint64_t kStart = 36'000U * kSecond;
constexpr std::uint64_t kEnd = 57'300U * kSecond;
constexpr std::uint32_t kTick = 100;  // prices are in 1/10000 dollar

struct Stock {
  std::string symbol;
  char category = ' ';
  char etp = ' ';
  char kind = ' ';  // common stock, unit, warrant, note and so on
  char real = ' ';  // P, or T for a test symbol
  bool trading = false;
  std::uint32_t bid = 0;
  std::uint32_t ask = 0;
  std::uint64_t since = 0;
  std::uint64_t valid = 0;  // nanoseconds
  std::uint64_t one = 0;
  double mids = 0;  // nanoseconds times mid
  std::uint64_t shares = 0;
};

struct Ticks : itch::NullHandler {
  using NullHandler::on;
  std::vector<Stock> stocks = std::vector<Stock>(65536);
  book::FastBook book;
  bool ended = false;

  // What stood there until t counts.
  static void count(Stock& s, std::uint64_t t) {
    const std::uint64_t from = std::max(s.since, kStart);
    const std::uint64_t to = std::min(t, kEnd);
    if (to > from && s.trading && s.bid > 0 && s.ask > s.bid) {
      const std::uint64_t n = to - from;
      s.valid += n;
      s.one += s.ask - s.bid == kTick ? n : 0;
      s.mids += static_cast<double>(n) * (static_cast<double>(s.bid) + s.ask) / 2;
    }
    s.since = t;
  }
  void look(book::Locate l, std::uint64_t t) {
    const auto b = book.best(l, book::Side::buy);
    const auto a = book.best(l, book::Side::sell);
    const std::uint32_t bid = b ? b->price : 0;
    const std::uint32_t ask = a ? a->price : 0;
    Stock& s = stocks[l];
    if (bid != s.bid || ask != s.ask) {
      count(s, t);
      s.bid = bid;
      s.ask = ask;
    }
  }
  void on(const itch::SystemEvent& m) { ended = ended || m.event_code() == 'C'; }
  void on(const itch::StockDirectory& m) {
    Stock& s = stocks[m.stock_locate()];
    s.symbol = m.stock();
    while (!s.symbol.empty() && s.symbol.back() == ' ') {
      s.symbol.pop_back();
    }
    s.category = m.market_category();
    s.etp = m.etp_flag();
    s.kind = m.issue_classification();
    s.real = m.authenticity();
  }
  void on(const itch::StockTradingAction& m) {
    Stock& s = stocks[m.stock_locate()];
    count(s, m.timestamp());
    s.trading = m.trading_state() == 'T';
  }
  template <class Add>
  void added(const Add& m) {
    book.add(m.stock_locate(), m.order_ref(), m.side(), m.shares(), m.price());
    look(m.stock_locate(), m.timestamp());
  }
  void on(const itch::AddOrder& m) { added(m); }
  void on(const itch::AddOrderMpid& m) { added(m); }
  void on(const itch::OrderExecuted& m) {
    if (m.timestamp() >= kStart && m.timestamp() < kEnd) {
      stocks[m.stock_locate()].shares += m.executed_shares();
    }
    book.execute(m.stock_locate(), m.order_ref(), m.executed_shares());
    look(m.stock_locate(), m.timestamp());
  }
  void on(const itch::OrderExecutedWithPrice& m) {
    book.execute(m.stock_locate(), m.order_ref(), m.executed_shares());
    look(m.stock_locate(), m.timestamp());
  }
  void on(const itch::OrderCancel& m) {
    book.cancel(m.stock_locate(), m.order_ref(), m.cancelled_shares());
    look(m.stock_locate(), m.timestamp());
  }
  void on(const itch::OrderDelete& m) {
    book.remove(m.stock_locate(), m.order_ref());
    look(m.stock_locate(), m.timestamp());
  }
  void on(const itch::OrderReplace& m) {
    book.replace(m.stock_locate(), m.original_order_ref(), m.new_order_ref(), m.shares(), m.price());
    look(m.stock_locate(), m.timestamp());
  }
};

}  // namespace

int main(int argc, char** argv) {
  try {
    if (argc != 2) {
      std::fprintf(stderr, "usage: itch-ticks FILE|-\n");
      return 1;
    }
    const auto h = std::make_unique<Ticks>();
    const auto src = io::open_source(argv[1]);
    if (!itch::parse_stream(*src, *h).clean()) {
      std::fprintf(stderr, "itch-ticks: the input is damaged or truncated\n");
      return 2;
    }
    // The last quote is held until the end of the hours, so a file that was cut between two messages would do harm.
    if (!h->ended) {
      std::fprintf(stderr, "itch-ticks: the input has no end of messages\n");
      return 2;
    }
    std::printf("symbol\tcategory\tetp\tclass\tauthenticity\tseconds\tone_tick\tmid\tshares\n");
    for (Stock& s : h->stocks) {
      if (s.symbol.empty()) {
        continue;
      }
      Ticks::count(s, kEnd);
      const auto valid = static_cast<double>(s.valid);
      std::printf("%s\t%c\t%c\t%c\t%c\t%.3f\t%.6f\t%.4f\t%llu\n", s.symbol.c_str(), s.category, s.etp, s.kind, s.real,
                  valid / 1e9, s.valid == 0 ? 0.0 : static_cast<double>(s.one) / valid,
                  s.valid == 0 ? 0.0 : s.mids / valid / 1e4, static_cast<unsigned long long>(s.shares));
    }
    return 0;
  } catch (const std::exception& e) {
    std::fprintf(stderr, "itch-ticks: %s\n", e.what());
    return 1;
  }
}
