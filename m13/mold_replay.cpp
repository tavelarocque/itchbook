// mold-replay: the arbiter on a written list of packets and times, for m13/ref/moldref.py.
//
//   mold-replay FIRST WAIT RETRY TRIES WINDOW MOST < events > log
//
// Events, one a line:   P <time> <line> <packet in hex>     T <time>
// Log:   D <sequence> <when its packet came> <message in hex>    L <first> <n>    R <time> <first> <n>    then the
// counters.

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

#include "arbiter.hpp"

namespace {

using namespace itchbook::m13;  // NOLINT(google-build-using-namespace)
using ull = unsigned long long;

struct Log {
  std::uint64_t now = 0;
  void message(std::uint64_t s, Bytes m, std::uint64_t came) {
    std::printf("D %llu %llu ", static_cast<ull>(s), static_cast<ull>(came));
    for (const std::uint8_t b : m) {
      std::printf("%02x", b);
    }
    std::printf("\n");
  }
  void lost(std::uint64_t first, std::uint64_t n) {
    std::printf("L %llu %llu\n", static_cast<ull>(first), static_cast<ull>(n));
  }
  void request(std::uint64_t first, std::uint16_t n) {
    std::printf("R %llu %llu %u\n", static_cast<ull>(now), static_cast<ull>(first), unsigned{n});
  }
};

std::vector<std::uint8_t> bytes(const std::string& hex) {
  std::vector<std::uint8_t> out;
  for (std::size_t i = 0; i + 1 < hex.size(); i += 2) {
    out.push_back(static_cast<std::uint8_t>(std::stoul(hex.substr(i, 2), nullptr, 16)));
  }
  return out;
}

}  // namespace

int main(int argc, char** argv) {
  if (argc != 7) {
    std::fprintf(stderr, "usage: mold-replay FIRST WAIT RETRY TRIES WINDOW MOST < events\n");
    return 1;
  }
  ArbiterOptions o;
  o.first = std::strtoull(argv[1], nullptr, 10);
  o.wait = std::strtoull(argv[2], nullptr, 10);
  o.retry = std::strtoull(argv[3], nullptr, 10);
  o.tries = static_cast<std::uint32_t>(std::strtoul(argv[4], nullptr, 10));
  o.window = static_cast<std::uint32_t>(std::strtoul(argv[5], nullptr, 10));
  o.most = static_cast<std::uint16_t>(std::strtoul(argv[6], nullptr, 10));
  Log log;
  Arbiter<Log> a(log, o);
  std::string line;
  while (std::getline(std::cin, line)) {
    std::istringstream in(line);
    char what = 0;
    in >> what >> log.now;
    if (what == 'P') {
      unsigned from = 0;
      std::string hex;
      in >> from >> hex;
      a.packet(from, bytes(hex), log.now);
    } else {
      a.poll(log.now);
    }
  }
  const ArbiterStats& s = a.stats();
  std::printf(
      "packets %llu malformed %llu other_session %llu delivered %llu repeated %llu held %llu too_far %llu "
      "holes %llu requests %llu lost %llu a %llu b %llu r %llu next %llu finished %d\n",
      static_cast<ull>(s.packets), static_cast<ull>(s.malformed), static_cast<ull>(s.other_session),
      static_cast<ull>(s.delivered), static_cast<ull>(s.repeated), static_cast<ull>(s.held),
      static_cast<ull>(s.too_far), static_cast<ull>(s.holes), static_cast<ull>(s.requests), static_cast<ull>(s.lost),
      static_cast<ull>(s.first_by[0]), static_cast<ull>(s.first_by[1]), static_cast<ull>(s.first_by[2]),
      static_cast<ull>(a.next()), a.finished() ? 1 : 0);
  return 0;
}
