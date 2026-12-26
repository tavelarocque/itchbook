// itch-cancels: what a place at the best price was worth when its owner gave it
// up, and at ordinary moments (m9/cancels.hpp, docs/src/m9_cancels.md).
//
//   itch-cancels --symbols A,B,... --out PREFIX [--one-in N] [--life-ms N] [--spacing-ms N]
//                [--shares N] [--start S] [--offset-ms N] [--end S] [--quiet-ms N] [--light-under N] FILE|-
//
// Writes PREFIX.scenes.tsv.gz, one row per ghost; PREFIX.fills.tsv.gz, one row
// per partial fill, where `row` counts the scenes from 0 and rules are 0 strict,
// 1 checked, 2 lock; and PREFIX.names.tsv. Every column is a number: side is 0
// for buy, how 0 for an ordinary moment, 1 for a withdrawal and 2 for its twin
// across the book, in the next row, and 3 for a neighbour in the same queue, in the
// row after that, if there is one; end 0 for a ghost that stood its whole life and
// 2 for one that a halt ended.

#include <algorithm>
#include <charconv>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <iterator>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>

#include "cancels.hpp"
#include "feed.hpp"
#include "itchbook/io/source.hpp"

namespace {

using namespace itchbook;  // NOLINT(google-build-using-namespace)

int usage() {
  std::fprintf(
      stderr,
      "usage: itch-cancels --symbols A,B,... --out PREFIX [--one-in N] [--life-ms N]\n"
      "                    [--spacing-ms N] [--shares N] [--start S] [--offset-ms N] [--end S] [--quiet-ms N]\n"
      "                    [--light-under N] [--pairs 0|1] FILE|-\n");
  return 1;
}

}  // namespace

int main(int argc, char** argv) {
  try {
    m9::Options o;
    std::string path;
    std::string out;
    std::uint64_t life_ms = 5000;
    std::uint64_t spacing_ms = 250;
    std::uint64_t shares = 100;
    std::uint64_t start = 36'000;
    std::uint64_t offset_ms = 0;  // moves every moment that is set by the clock
    std::uint64_t end = 57'300;
    std::uint64_t quiet_ms = 0;
    const std::pair<std::string_view, std::uint64_t*> numbers[] = {
        {"--one-in", &o.one_in}, {"--life-ms", &life_ms},   {"--spacing-ms", &spacing_ms},
        {"--shares", &shares},   {"--start", &start},       {"--offset-ms", &offset_ms},
        {"--end", &end},         {"--quiet-ms", &quiet_ms}, {"--light-under", &o.light_under},
        {"--pairs", &o.pairs}};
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
    if (path.empty() || out.empty() || o.symbols.empty() || o.one_in == 0 || shares == 0 || shares > 1'000'000 ||
        life_ms == 0 || spacing_ms == 0) {
      return usage();
    }
    o.life_ns = life_ms * 1'000'000;
    o.spacing_ns = spacing_ms * 1'000'000;
    o.quiet_ns = quiet_ms * 1'000'000;
    o.shares = static_cast<book::Shares>(shares);
    o.start_ns = start * m8::kSec + offset_ms * 1'000'000;
    o.end_ns = end * m8::kSec;

    m8::Table scenes(
        out + ".scenes.tsv.gz",
        "locate\tside\tprice\tts\thow\tsize\tlevel\topposite\tahead\tquiet\tbusy\tend\texit_bid\texit_ask\t"
        "exit_trading\n");
    m8::Table fills(out + ".fills.tsv.gz", "row\trules\tts\tshares\tbid1\task1\ttrading1\tbid5\task5\ttrading5\n");
    std::uint64_t row = 0;
    o.on_place = [&](const m8::Scene& c, const m9::State& a) {
      scenes << c.locate << (c.side == book::Side::buy ? "0" : "1") << c.price << c.decided
             << static_cast<std::uint64_t>(a.how) << a.size << static_cast<std::uint64_t>(a.level)
             << static_cast<std::uint64_t>(a.opposite) << static_cast<std::uint64_t>(a.ahead) << a.quiet << a.busy
             << static_cast<std::uint64_t>(c.end) << c.at_exit.bid << c.at_exit.ask << (c.at_exit.trading ? "1" : "0");
      scenes.end();
      for (const m8::Part& p : c.ghosts[0].parts) {
        fills << row << static_cast<std::uint64_t>(p.rules) << p.ts << p.shares;
        for (const m8::Bbo& q : p.after) {
          fills << q.bid << q.ask << (q.trading ? "1" : "0");
        }
        fills.end();
      }
      ++row;
    };
    const auto h = std::make_unique<m8::Feed<m9::Cancels>>(o);
    const auto src = io::open_source(path);
    const itch::StreamStats st = itch::parse_stream(*src, *h);
    h->to.finish();
    scenes.close();
    fills.close();
    std::ofstream f(out + ".names.tsv");
    f << h->names;
    if (!f.flush()) {
      throw std::runtime_error("cannot write the names");
    }
    for (std::size_t i = 0; i < o.symbols.size(); ++i) {
      if (!h->to.seen(i)) {
        std::fprintf(stderr, "itch-cancels: %s is not in the file\n", o.symbols[i].c_str());
      }
    }
    std::printf("messages\t%llu\nwithdrawals\t%llu\nscenes\t%llu\n", static_cast<unsigned long long>(st.messages),
                static_cast<unsigned long long>(h->to.withdrawals()), static_cast<unsigned long long>(row));
    if (!st.clean()) {
      std::fprintf(stderr, "itch-cancels: the input is damaged or truncated\n");
      return 2;
    }
    return 0;
  } catch (const std::exception& e) {
    std::fprintf(stderr, "itch-cancels: %s\n", e.what());
    return 1;
  }
}
