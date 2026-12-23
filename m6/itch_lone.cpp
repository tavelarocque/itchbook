// itch-lone: the fate of the last order left at the best price, on a trading
// day (passive/lone.hpp, docs/src/m6_passive.md section 4). One row per
// episode, real or ghost, gzipped TSV.
//
//   itch-lone --symbols A,B,... [--horizon-ms N] [--start S] [--end S]
//             --out OUT.tsv.gz FILE|-

#include <charconv>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>

#include <zlib.h>

#include "itchbook/io/source.hpp"
#include "itchbook/itch/stream.hpp"
#include "itchbook/passive/lone.hpp"

namespace {

using namespace itchbook;  // NOLINT(google-build-using-namespace)
using ull = unsigned long long;

struct Handler : itch::NullHandler {
  using NullHandler::on;
  passive::LoneOrders lone;

  Handler(passive::LoneOptions o, std::function<void(const passive::Episode&)> sink)
      : lone(std::move(o), std::move(sink)) {}

  void on(const itch::StockDirectory& m) {
    std::string_view s = m.stock();
    while (!s.empty() && s.back() == ' ') {
      s.remove_suffix(1);
    }
    lone.directory(m.stock_locate(), s);
  }
  void on(const itch::StockTradingAction& m) {
    lone.trading_state(m.timestamp(), m.stock_locate(), m.trading_state() == 'T');
  }
  void on(const itch::AddOrder& m) {
    lone.add(m.timestamp(), m.stock_locate(), m.order_ref(), m.side(), m.shares(), m.price());
  }
  void on(const itch::AddOrderMpid& m) {
    lone.add(m.timestamp(), m.stock_locate(), m.order_ref(), m.side(), m.shares(), m.price());
  }
  void on(const itch::OrderExecuted& m) {
    lone.execute(m.timestamp(), m.stock_locate(), m.order_ref(), m.executed_shares());
  }
  void on(const itch::OrderExecutedWithPrice& m) {
    lone.execute_with_price(m.timestamp(), m.stock_locate(), m.order_ref(), m.executed_shares());
  }
  void on(const itch::OrderCancel& m) {
    lone.cancel(m.timestamp(), m.stock_locate(), m.order_ref(), m.cancelled_shares());
  }
  void on(const itch::OrderDelete& m) { lone.remove(m.timestamp(), m.stock_locate(), m.order_ref()); }
  void on(const itch::OrderReplace& m) {
    lone.replace(m.timestamp(), m.stock_locate(), m.original_order_ref(), m.new_order_ref(), m.shares(), m.price());
  }
  void on(const itch::Trade& m) { lone.hidden(m.timestamp(), m.stock_locate(), m.shares(), m.price()); }
};

std::string row(const passive::Episode& e) {
  const auto gap = [](std::uint64_t v) {
    return v == passive::Episode::kNever ? std::string("-1") : std::to_string(v);
  };
  std::string s = e.ghost ? "ghost" : "real";
  for (const std::string& f :
       {std::to_string(e.locate), std::string(e.side == book::Side::buy ? "B" : "S"), std::to_string(e.price),
        std::to_string(e.start_ts), std::to_string(e.start_msg), std::string(1, e.cause), std::to_string(e.opposite),
        std::to_string(e.behind), std::to_string(e.shares), std::to_string(e.born_ts),
        std::string(passive::kFateName[static_cast<std::size_t>(e.fate)]), std::to_string(e.end_ts),
        std::to_string(e.end_msg), std::to_string(e.end_shares), gap(e.since_exec), gap(e.msgs_since_exec)}) {
    s += '\t';
    s += f;
  }
  s += '\n';
  return s;
}
constexpr std::string_view kHeader =
    "kind\tlocate\tside\tprice\tstart_ts\tstart_msg\tcause\topposite\tbehind\tshares\tborn_ts\tfate\tend_ts\t"
    "end_msg\tend_shares\tsince_exec\tmsgs_since_exec\n";

void usage() {
  std::fprintf(stderr,
               "usage: itch-lone --symbols A,B,... [--horizon-ms N] [--start S] [--end S] --out OUT.tsv.gz FILE|-\n");
}

bool parse_u64(std::string_view v, std::uint64_t& out) {
  const auto r = std::from_chars(v.data(), v.data() + v.size(), out);
  return r.ec == std::errc{} && r.ptr == v.data() + v.size();
}

void write(gzFile f, std::string_view s) {
  if (!s.empty() && gzwrite(f, s.data(), static_cast<unsigned>(s.size())) == 0) {
    throw std::runtime_error("gzwrite failed");
  }
}

}  // namespace

int main(int argc, char** argv) {
  try {
    passive::LoneOptions o;
    std::string path;
    std::string out;
    std::uint64_t horizon_ms = 5000;
    std::uint64_t start = 36'000;
    std::uint64_t end = 57'300;
    for (int i = 1; i < argc; ++i) {
      const std::string_view a = argv[i];
      const bool v = i + 1 < argc;
      std::uint64_t* n = a == "--horizon-ms" ? &horizon_ms : a == "--start" ? &start : a == "--end" ? &end : nullptr;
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
      } else if (a == "--out" && v) {
        out = argv[++i];
      } else if (path.empty() && (a == "-" || !a.starts_with("-"))) {
        path = a;
      } else {
        usage();
        return 1;
      }
    }
    if (path.empty() || out.empty() || o.symbols.empty() || horizon_ms == 0) {
      usage();
      return 1;
    }
    o.horizon_ns = horizon_ms * 1'000'000;
    o.start_ns = start * 1'000'000'000;
    o.end_ns = end * 1'000'000'000;

    gzFile gz = gzopen(out.c_str(), "wb1");
    if (gz == nullptr) {
      throw std::runtime_error("cannot write " + out);
    }
    std::string buf(kHeader);
    std::uint64_t n = 0;
    const auto h = std::make_unique<Handler>(std::move(o), [&](const passive::Episode& e) {
      buf += row(e);
      ++n;
      if (buf.size() > (1U << 16U)) {
        write(gz, buf);
        buf.clear();
      }
    });
    const auto src = io::open_source(path);
    const itch::StreamStats st = itch::parse_stream(*src, *h, itch::StreamLimits{});
    h->lone.finish();
    write(gz, buf);
    if (gzclose(gz) != Z_OK) {
      throw std::runtime_error("gzclose failed");
    }
    std::printf("messages\t%llu\nepisodes\t%llu\n", static_cast<ull>(st.messages), static_cast<ull>(n));
    if (!st.clean()) {
      std::fprintf(stderr, "itch-lone: the input is damaged or truncated\n");
      return 2;
    }
    return 0;
  } catch (const std::exception& e) {
    std::fprintf(stderr, "itch-lone: %s\n", e.what());
    return 1;
  }
}
