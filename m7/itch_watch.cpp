// itch-watch: when the book turned against each hypothetical order, and when
// the order was filled (m7/watch.hpp, docs/src/m7_cancel.md).
//
//   itch-watch --symbols A,B,... --out PREFIX [--life-ms N] [--spacing-ms N]
//              [--latency-us N] [--shares N] [--start S] [--end S] FILE|-
//
// Writes PREFIX.orders.tsv.gz, one row per order; PREFIX.fills.tsv.gz, one row
// per partial fill and rule set (S strict, C checked, L lock) with the quotes 1
// and 5 seconds later, where `row` is the order's row number from 0; PREFIX.react.tsv, what real orders did; and
// PREFIX.names.tsv, each symbol's locate code and market category.

#include <zlib.h>

#include <algorithm>
#include <charconv>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

#include "itchbook/io/source.hpp"
#include "itchbook/itch/stream.hpp"
#include "watch.hpp"

namespace {

using namespace itchbook;  // NOLINT(google-build-using-namespace)
using ull = unsigned long long;

class Table {
 public:
  Table(const std::string& path, std::string_view header) : f_(gzopen(path.c_str(), "wb1")) {
    if (f_ == nullptr) {
      throw std::runtime_error("cannot write " + path);
    }
    text_ = header;
  }
  Table(const Table&) = delete;
  Table& operator=(const Table&) = delete;
  ~Table() {
    if (f_ != nullptr) {
      gzclose(f_);
    }
  }
  Table& operator<<(std::uint64_t v) {
    char b[24];
    return *this << std::string_view(b, static_cast<std::size_t>(std::to_chars(b, b + sizeof b, v).ptr - b));
  }
  Table& operator<<(std::string_view v) {
    if (!fresh_) {
      text_ += '\t';
    }
    fresh_ = false;
    text_ += v;
    return *this;
  }
  void end() {
    text_ += '\n';
    fresh_ = true;
    if (text_.size() > (1U << 20U)) {
      flush();
    }
  }
  void close() {
    flush();
    if (gzclose(std::exchange(f_, nullptr)) != Z_OK) {
      throw std::runtime_error("cannot finish a table");
    }
  }

 private:
  void flush() {
    if (!text_.empty() && gzwrite(f_, text_.data(), static_cast<unsigned>(text_.size())) == 0) {
      throw std::runtime_error("cannot write a table");
    }
    text_.clear();
  }
  gzFile f_;
  std::string text_;
  bool fresh_ = true;  // at the start of a row
};

struct Handler : itch::NullHandler {
  using NullHandler::on;
  m7::Watch watch;
  std::vector<std::string> wanted;
  std::string names = "locate\tsymbol\tcategory\n";
  explicit Handler(m7::Options o) : watch(o), wanted(std::move(o.symbols)) {}

  void on(const itch::StockDirectory& m) {
    std::string_view s = m.stock();
    while (!s.empty() && s.back() == ' ') {
      s.remove_suffix(1);
    }
    watch.directory(m.stock_locate(), s);
    if (std::find(wanted.begin(), wanted.end(), s) != wanted.end()) {
      names += std::to_string(m.stock_locate()) + "\t" + std::string(s) + "\t" + m.market_category() + "\n";
    }
  }
  void on(const itch::StockTradingAction& m) {
    watch.trading_state(m.timestamp(), m.stock_locate(), m.trading_state() == 'T');
  }
  void on(const itch::AddOrder& m) {
    watch.add(m.timestamp(), m.stock_locate(), m.order_ref(), m.side(), m.shares(), m.price());
  }
  void on(const itch::AddOrderMpid& m) {
    watch.add(m.timestamp(), m.stock_locate(), m.order_ref(), m.side(), m.shares(), m.price());
  }
  void on(const itch::OrderExecuted& m) {
    watch.execute(m.timestamp(), m.stock_locate(), m.order_ref(), m.executed_shares());
  }
  void on(const itch::OrderExecutedWithPrice& m) {
    watch.execute_with_price(m.timestamp(), m.stock_locate(), m.order_ref(), m.executed_shares());
  }
  void on(const itch::OrderCancel& m) {
    watch.cancel(m.timestamp(), m.stock_locate(), m.order_ref(), m.cancelled_shares());
  }
  void on(const itch::OrderDelete& m) { watch.remove(m.timestamp(), m.stock_locate(), m.order_ref()); }
  void on(const itch::OrderReplace& m) {
    watch.replace(m.timestamp(), m.stock_locate(), m.original_order_ref(), m.new_order_ref(), m.shares(), m.price());
  }
  void on(const itch::Trade& m) { watch.hidden(m.timestamp(), m.stock_locate(), m.shares(), m.price()); }
};

std::string real(double v) {
  char b[40];
  const int n = std::snprintf(b, sizeof b, "%.17g", v);
  return {b, static_cast<std::size_t>(n)};
}

void react(std::ostream& f, const std::string& symbol, const char* why, std::size_t age, const m7::Reaction& r) {
  f << symbol << '\t' << why << '\t' << age << '\t' << r.moments << '\t' << r.empty << '\t' << r.orders;
  for (const auto& a : {r.cancelled, r.executed}) {
    for (const std::uint64_t n : a) {
      f << '\t' << n;
    }
  }
  f << '\n';
}

int usage() {
  std::fprintf(stderr,
               "usage: itch-watch --symbols A,B,... --out PREFIX [--life-ms N] [--spacing-ms N]\n"
               "                  [--latency-us N] [--shares N] [--start S] [--end S] FILE|-\n");
  return 1;
}

}  // namespace

int main(int argc, char** argv) {
  try {
    m7::Options o;
    std::string path;
    std::string out;
    std::uint64_t life_ms = 5000;
    std::uint64_t spacing_ms = 5000;
    std::uint64_t latency_us = 1000;
    std::uint64_t shares = 100;
    std::uint64_t start = 36'000;
    std::uint64_t end = 57'300;
    const std::pair<std::string_view, std::uint64_t*> numbers[] = {
        {"--life-ms", &life_ms}, {"--spacing-ms", &spacing_ms}, {"--latency-us", &latency_us},
        {"--shares", &shares},   {"--start", &start},           {"--end", &end}};
    for (int i = 1; i < argc; ++i) {
      const std::string_view a = argv[i];
      const bool more = i + 1 < argc;
      const auto* n = std::find_if(std::begin(numbers), std::end(numbers), [a](const auto& x) { return x.first == a; });
      if (n != std::end(numbers) && more) {
        const std::string_view v = argv[++i];
        const auto r = std::from_chars(v.data(), v.data() + v.size(), *n->second);
        if (r.ec != std::errc{} || r.ptr != v.data() + v.size()) {
          return usage();
        }
      } else if (a == "--symbols" && more) {
        std::istringstream ss(argv[++i]);
        for (std::string s; std::getline(ss, s, ',');) {
          o.symbols.push_back(s);
        }
      } else if (a == "--out" && more) {
        out = argv[++i];
      } else if (path.empty() && (a == "-" || !a.starts_with("-"))) {
        path = a;
      } else {
        return usage();
      }
    }
    // An order must join before it leaves, and leave before the next one is posted or at that moment.
    if (path.empty() || out.empty() || o.symbols.empty() || shares == 0 || shares > 1'000'000 || life_ms == 0 ||
        spacing_ms == 0 || latency_us >= life_ms * 1000) {
      return usage();
    }
    o.life_ns = life_ms * 1'000'000;
    o.spacing_ns = spacing_ms * 1'000'000;
    o.latency_ns = latency_us * 1000;
    o.shares = static_cast<book::Shares>(shares);
    o.start_ns = start * m7::kSec;
    o.end_ns = end * m7::kSec;

    Table orders(out + ".orders.tsv.gz",
                 "locate\tside\tprice\tshares\tdecided\tdec_bid\tdec_ask\texit_bid\texit_ask\texit_trading\tend\tahead0\t"
                 "at_best\ti0\tturn_0\tturn_25\tturn_50\tturn_75\tlow_8\tlow_7\tlow_6\tlow_5\tlow_4\tlow_3\tlow_2\tlow_1\tlow_0\t"
                 "thin_since\n");
    Table fills(out + ".fills.tsv.gz", "row\trules\tts\tshares\tbid1\task1\ttrading1\tbid5\task5\ttrading5\n");
    std::uint64_t row = 0;
    o.on_order = [&](const m7::Watched& w) {
      orders << w.locate << (w.side == book::Side::buy ? "B" : "S") << w.price << w.shares << w.decided
             << w.at_decision.bid << w.at_decision.ask << w.at_exit.bid << w.at_exit.ask
             << (w.at_exit.trading ? "1" : "0") << m7::kEndName[static_cast<std::size_t>(w.end)] << w.ahead0
             << (w.at_best ? "1" : "0") << real(w.i0);
      for (const std::uint64_t t : w.turned) {
        orders << t;
      }
      for (const std::uint64_t t : w.low) {
        orders << t;
      }
      orders << w.thin_since;
      orders.end();
      for (const m7::Part& p : w.parts) {
        fills << row << std::string_view(&m7::kRulesCode[p.rules], 1) << p.ts << p.shares;
        for (const m7::Bbo& q : p.after) {
          fills << q.bid << q.ask << (q.trading ? "1" : "0");
        }
        fills.end();
      }
      ++row;
    };
    const std::vector<std::string> symbols = o.symbols;
    const auto h = std::make_unique<Handler>(std::move(o));
    const auto src = io::open_source(path);
    const itch::StreamStats st = itch::parse_stream(*src, *h);
    h->watch.finish();
    orders.close();
    fills.close();

    std::ofstream f(out + ".react.tsv");
    f << "symbol\twhy\tage\tmoments\tempty\torders";
    for (const char* what : {"cancelled", "executed"}) {
      for (const std::uint64_t w : m7::kWindow) {
        f << '\t' << what << '_' << w / 1000 << "us";
      }
    }
    f << '\n';
    for (std::size_t i = 0; i < symbols.size(); ++i) {
      for (std::size_t why = 0; why < m7::kWhyName.size(); ++why) {
        for (std::size_t age = 0; age < m7::kAges; ++age) {
          react(f, symbols[i], m7::kWhyName[why], age, h->watch.reactions(i)[why][age]);
        }
      }
      if (!h->watch.seen(i)) {
        std::fprintf(stderr, "itch-watch: %s is not in the file\n", symbols[i].c_str());
      }
    }
    std::ofstream g(out + ".names.tsv");
    g << h->names;
    if (!f.flush() || !g.flush()) {
      throw std::runtime_error("cannot write the small tables");
    }
    std::printf("messages\t%llu\norders\t%llu\n", static_cast<ull>(st.messages), static_cast<ull>(row));
    if (!st.clean()) {
      std::fprintf(stderr, "itch-watch: the input is damaged or truncated\n");
      return 2;
    }
    return 0;
  } catch (const std::exception& e) {
    std::fprintf(stderr, "itch-watch: %s\n", e.what());
    return 1;
  }
}
