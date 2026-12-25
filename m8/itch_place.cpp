// itch-place: M7's orders at five places in the queue (m8/ghost.hpp, docs/src/m8_place.md).
//
//   itch-place --symbols A,B,... --out DIR --day NAME [--places N] [--life-ms N] [--spacing-ms N]
//              [--latency-us N] [--shares N] [--start S] [--end S] FILE|-
//
// For each place g from 0 (front) to N (back, 4 unless given) it writes
// DIR/pg/NAME.orders.tsv.gz and .fills.tsv.gz in the layout of M7's itch-watch,
// so that M7's analysis reads them unchanged. DIR/NAME.ahead.tsv.gz has, for
// the same rows, the displayed shares ahead at each place.

#include <algorithm>
#include <charconv>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

#include "feed.hpp"
#include "ghost.hpp"
#include "itchbook/io/source.hpp"

namespace {

using namespace itchbook;  // NOLINT(google-build-using-namespace)

int usage() {
  std::fprintf(stderr,
               "usage: itch-place --symbols A,B,... --out DIR --day NAME [--places N] [--life-ms N]\n"
               "                  [--spacing-ms N] [--latency-us N] [--shares N] [--start S] [--end S] FILE|-\n");
  return 1;
}

void write(m8::Table& orders, m8::Table& fills, std::uint64_t row, const m8::Scene& c, const m8::Ghost& g) {
  orders << c.locate << (c.side == book::Side::buy ? "B" : "S") << c.price << c.shares << c.decided << c.at_decision.bid
         << c.at_decision.ask << c.at_exit.bid << c.at_exit.ask << (c.at_exit.trading ? "1" : "0")
         << m8::kEndName[static_cast<std::size_t>(c.end)] << static_cast<std::uint64_t>(c.level0)
         << (c.at_best ? "1" : "0");
  orders.real(c.i0);
  for (const std::uint64_t t : c.turned) {
    orders << t;
  }
  for (const std::uint64_t t : c.low) {
    orders << t;
  }
  orders << g.thin_since;
  orders.end();
  for (const m8::Part& p : g.parts) {
    fills << row << std::string_view(&m8::kRulesCode[p.rules], 1) << p.ts << p.shares;
    for (const m8::Bbo& q : p.after) {
      fills << q.bid << q.ask << (q.trading ? "1" : "0");
    }
    fills.end();
  }
}

}  // namespace

int main(int argc, char** argv) {
  try {
    m8::Options o;
    std::string path;
    std::string out;
    std::string day;
    std::uint64_t places = 4;
    std::uint64_t life_ms = 5000;
    std::uint64_t spacing_ms = 5000;
    std::uint64_t latency_us = 1000;
    std::uint64_t shares = 100;
    std::uint64_t start = 36'000;
    std::uint64_t end = 57'300;
    const std::pair<std::string_view, std::uint64_t*> numbers[] = {{"--places", &places},
                                                                   {"--life-ms", &life_ms},
                                                                   {"--spacing-ms", &spacing_ms},
                                                                   {"--latency-us", &latency_us},
                                                                   {"--shares", &shares},
                                                                   {"--start", &start},
                                                                   {"--end", &end}};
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
      } else if (a == "--day" && more) {
        day = argv[++i];
      } else if (path.empty() && (a == "-" || !a.starts_with("-"))) {
        path = a;
      } else {
        return usage();
      }
    }
    if (path.empty() || out.empty() || day.empty() || o.symbols.empty() || places == 0 || places > 100 || shares == 0 ||
        shares > 1'000'000 || life_ms == 0 || spacing_ms == 0 || latency_us >= life_ms * 1000) {
      return usage();
    }
    o.places = static_cast<unsigned>(places);
    o.life_ns = life_ms * 1'000'000;
    o.spacing_ns = spacing_ms * 1'000'000;
    o.latency_ns = latency_us * 1000;
    o.shares = static_cast<book::Shares>(shares);
    o.start_ns = start * m8::kSec;
    o.end_ns = end * m8::kSec;

    std::vector<m8::Table> orders;
    std::vector<m8::Table> fills;
    std::string head = "level0";
    std::vector<std::string> dirs;
    for (std::uint64_t g = 0; g <= places; ++g) {
      dirs.push_back(out + "/p" + std::to_string(g) + "/" + day);
      std::filesystem::create_directories(out + "/p" + std::to_string(g));
      orders.emplace_back(dirs.back() + ".orders.tsv.gz",
                          "locate\tside\tprice\tshares\tdecided\tdec_bid\tdec_ask\texit_bid\texit_ask\texit_trading\t"
                          "end\tahead0\tat_best\ti0\tturn_0\tturn_25\tturn_50\tturn_75\tlow_8\tlow_7\tlow_6\tlow_5\t"
                          "low_4\tlow_3\tlow_2\tlow_1\tlow_0\tthin_since\n");
      fills.emplace_back(dirs.back() + ".fills.tsv.gz",
                         "row\trules\tts\tshares\tbid1\task1\ttrading1\tbid5\task5\ttrading5\n");
      head += "\tp" + std::to_string(g);
    }
    m8::Table ahead(out + "/" + day + ".ahead.tsv.gz", head + "\n");
    std::uint64_t row = 0;
    o.on_scene = [&](const m8::Scene& c) {
      ahead << static_cast<std::uint64_t>(c.level0);
      for (std::size_t g = 0; g < c.ghosts.size(); ++g) {
        write(orders[g], fills[g], row, c, c.ghosts[g]);
        ahead << static_cast<std::uint64_t>(c.ghosts[g].ahead0);
      }
      ahead.end();
      ++row;
    };
    const std::vector<std::string> symbols = o.symbols;
    const auto h = std::make_unique<m8::Feed<m8::Ghosts>>(std::move(o));
    const auto src = io::open_source(path);
    const itch::StreamStats st = itch::parse_stream(*src, *h);
    h->to.finish();
    for (std::size_t g = 0; g <= places; ++g) {
      orders[g].close();
      fills[g].close();
      std::ofstream f(dirs[g] + ".names.tsv");
      f << h->names;
      if (!f.flush()) {
        throw std::runtime_error("cannot write the names");
      }
    }
    ahead.close();
    for (std::size_t i = 0; i < symbols.size(); ++i) {
      if (!h->to.seen(i)) {
        std::fprintf(stderr, "itch-place: %s is not in the file\n", symbols[i].c_str());
      }
    }
    std::printf("messages\t%llu\nscenes\t%llu\n", static_cast<unsigned long long>(st.messages),
                static_cast<unsigned long long>(row));
    if (!st.clean()) {
      std::fprintf(stderr, "itch-place: the input is damaged or truncated\n");
      return 2;
    }
    return 0;
  } catch (const std::exception& e) {
    std::fprintf(stderr, "itch-place: %s\n", e.what());
    return 1;
  }
}
