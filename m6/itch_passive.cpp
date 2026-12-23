// itch-passive: the M6 passive-order simulation on a trading day.
//
// Posts hypothetical orders at the best bid and ask of each symbol at fixed
// times and follows them through the replayed L3 queue (passive/simulator.hpp,
// docs/src/m6_passive.md). Writes one row per simulated order to OUT, gzipped
// TSV. In shadow mode (--shadow N) it follows 1 in N real orders instead, by
// placing a simulated order immediately ahead of each.
//
//   itch-passive --symbols A,B,... [--life-ms N] [--spacing-ms N]
//                [--latency-us N] [--shares N] [--start S] [--end S]
//                [--calibration FILE] [--shadow N] [--max-messages N]
//                [--directory OUT.tsv] --out OUT.tsv.gz FILE|-
//
// --directory writes each symbol's locate code and market category from the
// feed (Q, G and S are NASDAQ listings), which decides its rebate.

#include <algorithm>
#include <charconv>
#include <chrono>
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

#include <zlib.h>

#include "itchbook/io/source.hpp"
#include "itchbook/itch/stream.hpp"
#include "itchbook/passive/simulator.hpp"

namespace {

using namespace itchbook;  // NOLINT(google-build-using-namespace)
using ull = unsigned long long;

class GzOut {
 public:
  explicit GzOut(const std::string& path) : f_(gzopen(path.c_str(), "wb1")) {
    if (f_ == nullptr) {
      throw std::runtime_error("cannot write " + path);
    }
    gzbuffer(f_, 1U << 20U);
  }
  GzOut(const GzOut&) = delete;
  GzOut& operator=(const GzOut&) = delete;
  ~GzOut() {
    if (f_ != nullptr) {
      gzclose(f_);
    }
  }
  void write(std::string_view s) {
    if (!s.empty() && gzwrite(f_, s.data(), static_cast<unsigned>(s.size())) == 0) {
      throw std::runtime_error("gzwrite failed");
    }
  }
  void close() {
    const int rc = gzclose(f_);
    f_ = nullptr;
    if (rc != Z_OK) {
      throw std::runtime_error("gzclose failed");
    }
  }

 private:
  gzFile f_;
};

std::string_view trimmed(std::string_view s) {
  while (!s.empty() && s.back() == ' ') {
    s.remove_suffix(1);
  }
  return s;
}

struct Handler : itch::NullHandler {
  using NullHandler::on;
  passive::PassiveSim sim;
  std::string directory = "locate\tsymbol\tcategory\n";
  std::vector<std::string> wanted;

  explicit Handler(passive::SimOptions o) : sim(o), wanted(std::move(o.symbols)) {}

  void on(const itch::SystemEvent& m) {
    if (m.event_code() == 'Q' || m.event_code() == 'M') {
      sim.set_open(m.timestamp(), m.event_code() == 'Q');
    }
  }
  void on(const itch::StockDirectory& m) {
    const std::string_view s = trimmed(m.stock());
    sim.directory(m.stock_locate(), s);
    if (std::find(wanted.begin(), wanted.end(), s) != wanted.end()) {
      directory += std::to_string(m.stock_locate()) + "\t" + std::string(s) + "\t" + m.market_category() + "\n";
    }
  }
  void on(const itch::StockTradingAction& m) {
    sim.trading_state(m.timestamp(), m.stock_locate(), m.trading_state() == 'T');
  }
  void on(const itch::AddOrder& m) {
    sim.add(m.timestamp(), m.stock_locate(), m.order_ref(), m.side(), m.shares(), m.price());
  }
  void on(const itch::AddOrderMpid& m) {
    sim.add(m.timestamp(), m.stock_locate(), m.order_ref(), m.side(), m.shares(), m.price());
  }
  void on(const itch::OrderExecuted& m) {
    sim.execute(m.timestamp(), m.stock_locate(), m.order_ref(), m.executed_shares());
  }
  void on(const itch::OrderExecutedWithPrice& m) {
    sim.execute_with_price(m.timestamp(), m.stock_locate(), m.order_ref(), m.executed_shares());
  }
  void on(const itch::OrderCancel& m) {
    sim.cancel(m.timestamp(), m.stock_locate(), m.order_ref(), m.cancelled_shares());
  }
  void on(const itch::OrderDelete& m) { sim.remove(m.timestamp(), m.stock_locate(), m.order_ref()); }
  void on(const itch::OrderReplace& m) {
    sim.replace(m.timestamp(), m.stock_locate(), m.original_order_ref(), m.new_order_ref(), m.shares(), m.price());
  }
  void on(const itch::Trade& m) { sim.hidden(m.timestamp(), m.stock_locate(), m.shares(), m.price()); }
};

// The phi column of an itch-queue .cancels.tsv.
queue::Calibration load_calibration(const std::string& path) {
  std::ifstream in(path);
  if (!in) {
    throw std::runtime_error("cannot read " + path);
  }
  std::vector<double> phi;
  std::string line;
  while (std::getline(in, line)) {
    if (line.empty() || line[0] == '#' || line.starts_with("bin")) {
      continue;
    }
    std::istringstream ss(line);
    std::string skip;
    double p = 0;
    for (int i = 0; i < 6; ++i) {
      ss >> skip;
    }
    if (!(ss >> p)) {
      throw std::runtime_error(path + ": bad line");
    }
    phi.push_back(p);
  }
  if (phi.size() != queue::Calibration::kBins) {
    throw std::runtime_error(path + ": expected " + std::to_string(queue::Calibration::kBins) + " bins");
  }
  return queue::Calibration(phi);
}

class Row {
 public:
  template <class T>
  Row& num(T v) {
    char b[32];
    const auto r = std::to_chars(b, b + sizeof b, v);
    sep();
    s_.append(b, r.ptr);
    return *this;
  }
  Row& real(double v) {
    char b[40];
    const int n = std::snprintf(b, sizeof b, "%.9g", v);
    sep();
    s_.append(b, static_cast<std::size_t>(n));
    return *this;
  }
  Row& str(std::string_view v) {
    sep();
    s_ += v;
    return *this;
  }
  Row& quote(const passive::Quote& q) { return num(q.bid).num(q.ask).num(q.trading ? 1 : 0); }
  std::string& end() {
    s_ += '\n';
    first_ = true;
    return s_;
  }

 private:
  void sep() {
    if (!first_) {
      s_ += '\t';
    }
    first_ = false;
  }
  std::string s_;
  bool first_ = true;
};

std::string header() {
  Row h;
  for (const char* c : {"id", "locate", "side", "price", "shares", "decided", "dec_bid", "dec_ask", "dec_trading",
                        "status", "ahead0", "orders0", "ahead_end", "exit_bid", "exit_ask", "exit_trading"}) {
    h.str(c);
  }
  for (const char* v : passive::kVariantName) {
    for (const char* c : {"filled", "ts", "msg", "rule", "bid", "ask", "trading"}) {
      h.str(std::string(v) + "_" + c);
    }
  }
  for (const auto m : queue::kModelName) {
    h.str("l2_" + std::string(m) + "_filled").str("l2_" + std::string(m) + "_ts");
  }
  for (const auto ns : passive::kMarkouts) {
    const std::string p = "m" + std::to_string(ns / 1'000'000) + "ms_";
    h.str(p + "bid").str(p + "ask").str(p + "trading");
  }
  for (const char* c : {"out_of_order", "twin", "twin_filled", "twin_filled_c", "twin_msg", "twin_skipped"}) {
    h.str(c);
  }
  return h.end();
}

void format(Row& w, const passive::Record& r) {
  w.num(r.id).num(r.locate).str(r.side == book::Side::buy ? "B" : "S").num(r.price).num(r.shares).num(r.decided);
  w.quote(r.at_decision).str(passive::kStatusName[static_cast<std::size_t>(r.status)]);
  w.num(r.ahead0).num(r.orders_ahead0).num(r.ahead_end).quote(r.at_exit);
  for (const passive::Fill& f : r.fill) {
    w.num(f.filled).num(f.first_ts).num(f.first_msg).str(passive::kRuleName[static_cast<std::size_t>(f.rule)]);
    w.quote(f.before);
  }
  for (const passive::L2Fill& f : r.l2) {
    w.real(f.filled).num(f.first_ts);
  }
  for (const passive::Quote& q : r.markout) {
    w.quote(q);
  }
  w.num(r.out_of_order).num(r.twin).num(r.twin_filled).num(r.twin_filled_c).num(r.twin_first_msg).num(r.twin_skipped);
}

void usage() {
  std::fprintf(stderr,
               "usage: itch-passive --symbols A,B,... [--life-ms N] [--spacing-ms N] [--latency-us N] [--shares N]\n"
               "                    [--start S] [--end S] [--calibration FILE] [--shadow N] [--max-messages N]\n"
               "                    [--directory OUT.tsv]\n"
               "                    --out OUT.tsv.gz FILE|-\n");
}

bool parse_u64(std::string_view v, std::uint64_t& out) {
  const auto r = std::from_chars(v.data(), v.data() + v.size(), out);
  return r.ec == std::errc{} && r.ptr == v.data() + v.size();
}

}  // namespace

int main(int argc, char** argv) {
  try {
    passive::SimOptions o;
    itch::StreamLimits limits;
    std::string path;
    std::string out;
    std::string cal;
    std::string directory;
    std::uint64_t life_ms = 5000;
    std::uint64_t spacing_ms = 5000;
    std::uint64_t latency_us = 1000;
    std::uint64_t shares = 100;
    std::uint64_t start = 36'000;
    std::uint64_t end = 57'300;
    const std::pair<std::string_view, std::uint64_t*> numbers[] = {
        {"--life-ms", &life_ms},       {"--spacing-ms", &spacing_ms},
        {"--latency-us", &latency_us}, {"--shares", &shares},
        {"--start", &start},           {"--end", &end},
        {"--shadow", &o.shadow},       {"--max-messages", &limits.max_messages},
    };
    for (int i = 1; i < argc; ++i) {
      const std::string_view a = argv[i];
      const bool v = i + 1 < argc;
      std::uint64_t* n = nullptr;
      for (const auto& [name, where] : numbers) {
        n = a == name ? where : n;
      }
      if (n != nullptr && v) {
        if (!parse_u64(argv[++i], *n)) {
          usage();
          return 1;
        }
      } else if (a == "--symbols" && v) {
        std::istringstream ss(argv[++i]);
        for (std::string s; std::getline(ss, s, ',');) {
          o.symbols.push_back(s);
        }
      } else if (a == "--calibration" && v) {
        cal = argv[++i];
      } else if (a == "--directory" && v) {
        directory = argv[++i];
      } else if (a == "--out" && v) {
        out = argv[++i];
      } else if (path.empty() && (a == "-" || !a.starts_with("-"))) {
        path = a;
      } else {
        usage();
        return 1;
      }
    }
    if (path.empty() || out.empty() || o.symbols.empty() || spacing_ms == 0 || life_ms == 0 || shares == 0 ||
        shares > 1'000'000) {
      usage();
      return 1;
    }
    o.life_ns = life_ms * 1'000'000;
    o.spacing_ns = spacing_ms * 1'000'000;
    o.latency_ns = latency_us * 1000;
    o.shares = static_cast<book::Shares>(shares);
    o.start_ns = start * passive::kNsPerSec;
    o.end_ns = end * passive::kNsPerSec;
    if (!cal.empty()) {
      o.calibration = load_calibration(cal);
    }

    GzOut gz(out);
    gz.write(header());
    Row row;
    std::uint64_t n = 0;
    o.on_record = [&](const passive::Record& r) {
      format(row, r);
      std::string& buf = row.end();
      if (buf.size() > (1U << 16U)) {
        gz.write(buf);
        buf.clear();
      }
      ++n;
    };
    const std::vector<std::string> symbols = o.symbols;
    const auto h = std::make_unique<Handler>(std::move(o));
    const auto t0 = std::chrono::steady_clock::now();
    const auto src = io::open_source(path);
    const itch::StreamStats st = itch::parse_stream(*src, *h, limits);
    h->sim.finish();
    std::string& rest = row.end();
    rest.pop_back();  // end() added a newline to an empty row
    gz.write(rest);
    gz.close();
    if (!directory.empty() && !(std::ofstream(directory) << h->directory)) {
      throw std::runtime_error("cannot write " + directory);
    }
    const double secs = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();

    std::uint64_t missing = 0;
    for (std::size_t i = 0; i < symbols.size(); ++i) {
      if (!h->sim.seen(i)) {
        ++missing;
        std::fprintf(stderr, "itch-passive: %s is not in the file\n", symbols[i].c_str());
      }
    }
    std::printf("messages\t%llu\norders\t%llu\nmissing\t%llu\nseconds\t%.1f\n", static_cast<ull>(st.messages),
                static_cast<ull>(n), static_cast<ull>(missing), secs);
    if (!st.clean() && !st.stopped_at_limit) {
      std::fprintf(stderr, "itch-passive: the input is damaged or truncated\n");
      return 2;
    }
    return 0;
  } catch (const std::exception& e) {
    std::fprintf(stderr, "itch-passive: %s\n", e.what());
    return 1;
  }
}
