// itch-slice: copy the messages of a few symbols out of a trading day.
//
// Keeps every message whose stock locate belongs to one of the symbols, plus
// all system events, in the original order and framing. The slow Python
// reference (m6/ref) can then check a real symbol-day in seconds.
//
// --renumber gives the kept orders new reference numbers, 1, 2, 3, ... in order
// of arrival. The books and the simulator use tables as long as the largest
// reference, about 8 bytes per order of the whole market, and only the identity
// of an order matters to them. A reference that no kept order has stays unknown.
//
//   itch-slice [--renumber] --symbols A,B FILE|- > SLICE.itch

#include <algorithm>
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
#include <unordered_map>

#include "itchbook/io/source.hpp"
#include "itchbook/itch/stream.hpp"

namespace {

using namespace itchbook;  // NOLINT(google-build-using-namespace)

struct Slicer {
  std::set<std::string, std::less<>> want;
  std::array<bool, 65536> keep{};
  std::uint64_t written = 0;
  bool renumber = false;

  struct Live {
    std::uint64_t ref;     // the new reference
    std::uint64_t shares;  // what is left; the entry goes when nothing is
  };
  std::unordered_map<std::uint64_t, Live> live;
  std::uint64_t next = 1;

  static void put(std::uint8_t* at, std::uint64_t v) {
    for (int i = 7; i >= 0; --i, v >>= 8U) {
      at[i] = static_cast<std::uint8_t>(v & 0xFFU);
    }
  }

  void enter(std::uint8_t* at, std::uint64_t ref, std::uint64_t shares) {
    const auto [it, fresh] = live.try_emplace(ref, Live{.ref = next, .shares = shares});
    next += fresh ? 1U : 0U;
    put(at, it->second.ref);
  }

  // The new reference of an order that loses shares, or all of them.
  void leave(std::uint8_t* at, std::uint64_t ref, std::uint64_t shares) {
    const auto it = live.find(ref);
    if (it == live.end()) {
      put(at, next++);  // unknown before, unknown after
      return;
    }
    put(at, it->second.ref);
    if (shares >= it->second.shares) {
      live.erase(it);
    } else {
      it->second.shares -= shares;
    }
  }

  // The order reference is at byte 11 in every message that has one, and the new one of a replace at 19.
  template <class M>
  void rewrite(const M& m, std::uint8_t* b) {
    if constexpr (std::is_same_v<M, itch::AddOrder> || std::is_same_v<M, itch::AddOrderMpid>) {
      enter(b + 11, m.order_ref(), m.shares());
    } else if constexpr (std::is_same_v<M, itch::OrderExecuted> || std::is_same_v<M, itch::OrderExecutedWithPrice>) {
      leave(b + 11, m.order_ref(), m.executed_shares());
    } else if constexpr (std::is_same_v<M, itch::OrderCancel>) {
      leave(b + 11, m.order_ref(), m.cancelled_shares());
    } else if constexpr (std::is_same_v<M, itch::OrderDelete>) {
      leave(b + 11, m.order_ref(), UINT64_MAX);
    } else if constexpr (std::is_same_v<M, itch::OrderReplace>) {
      const std::uint64_t from = m.original_order_ref();
      const std::uint64_t to = m.new_order_ref();
      if (from != to && live.contains(from) && live.contains(to)) {  // invalid: the books refuse it, so keep both
        put(b + 11, live.at(from).ref);
        put(b + 19, live.at(to).ref);
        return;
      }
      const bool known = live.contains(from);
      leave(b + 11, from, UINT64_MAX);
      if (known && m.shares() != 0) {
        enter(b + 19, to, m.shares());
      } else {
        put(b + 19, next++);
      }
    }
  }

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
      std::array<std::uint8_t, M::kSize> body{};
      std::copy_n(m.data(), M::kSize, body.data());
      if (renumber) {
        rewrite(m, body.data());
      }
      if (std::fwrite(len.data(), 1, 2, stdout) != 2 || std::fwrite(body.data(), 1, M::kSize, stdout) != M::kSize) {
        throw std::runtime_error("write failed");
      }
      ++written;
    }
  }
};

}  // namespace

int main(int argc, char** argv) {
  try {
    Slicer h;
    if (argc > 1 && std::string_view(argv[1]) == "--renumber") {
      h.renumber = true;
      --argc;
      ++argv;
    }
    if (argc != 4 || std::string_view(argv[1]) != "--symbols") {
      std::fprintf(stderr, "usage: itch-slice [--renumber] --symbols A,B FILE|- > SLICE.itch\n");
      return 1;
    }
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
