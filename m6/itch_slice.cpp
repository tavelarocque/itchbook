// itch-slice: copy the messages of a few symbols out of a trading day.
//
// Keeps every message whose stock locate belongs to one of the symbols, plus
// all system events, in the original order and framing. The slow Python
// reference (m6/ref) can then check a real symbol-day in seconds.
//
//   itch-slice --symbols A,B FILE|- > SLICE.itch

#include <array>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <functional>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <type_traits>

#include "itchbook/io/source.hpp"
#include "itchbook/itch/stream.hpp"

namespace {

using namespace itchbook;  // NOLINT(google-build-using-namespace)

struct Slicer {
  std::set<std::string, std::less<>> want;
  std::array<bool, 65536> keep{};
  std::uint64_t written = 0;

  template <class M>
  void on(const M& m) {
    if constexpr (std::is_same_v<M, itch::StockDirectory>) {
      std::string_view s = m.stock();
      while (!s.empty() && s.back() == ' ') {
        s.remove_suffix(1);
      }
      if (want.contains(s)) {
        keep[m.stock_locate()] = true;
      }
    }
    if (std::is_same_v<M, itch::SystemEvent> || keep[m.stock_locate()]) {
      const std::array<std::uint8_t, 2> len = {static_cast<std::uint8_t>(M::kSize >> 8U),
                                               static_cast<std::uint8_t>(M::kSize & 0xFFU)};
      if (std::fwrite(len.data(), 1, 2, stdout) != 2 || std::fwrite(m.data(), 1, M::kSize, stdout) != M::kSize) {
        throw std::runtime_error("write failed");
      }
      ++written;
    }
  }
};

}  // namespace

int main(int argc, char** argv) {
  try {
    if (argc != 4 || std::string_view(argv[1]) != "--symbols") {
      std::fprintf(stderr, "usage: itch-slice --symbols A,B FILE|- > SLICE.itch\n");
      return 1;
    }
    Slicer h;
    std::istringstream ss(argv[2]);
    for (std::string s; std::getline(ss, s, ',');) {
      h.want.insert(s);
    }
    const auto src = io::open_source(argv[3]);
    const itch::StreamStats st = itch::parse_stream(*src, h);
    std::fprintf(stderr, "read %llu messages, wrote %llu\n", static_cast<unsigned long long>(st.messages),
                 static_cast<unsigned long long>(h.written));
    return st.clean() ? 0 : 2;
  } catch (const std::exception& e) {
    std::fprintf(stderr, "itch-slice: %s\n", e.what());
    return 1;
  }
}
