// itch-state: the picture of the day after so many messages, as a file.
//
//   itch-state MESSAGES FILE|- > picture.itch
//
// For m13/ref/stateref.py, which works out the same picture on its own. The messages are framed as in NASDAQ's files, a
// length of two bytes before each.

#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <vector>

#include "day_state.hpp"
#include "itchbook/io/source.hpp"

int main(int argc, char** argv) {
  using namespace itchbook;  // NOLINT(google-build-using-namespace)
  if (argc != 3) {
    std::fprintf(stderr, "usage: itch-state MESSAGES FILE|-\n");
    return 1;
  }
  try {
    std::uint64_t left = std::stoull(argv[1]);
    const auto src = io::open_source(argv[2]);
    m13::DayState state;
    std::vector<std::uint8_t> buf(std::size_t{4} << 20U);
    std::size_t end = 0;
    for (std::size_t got = 1; got != 0 && left > 0;) {
      got = src->read(buf.data() + end, buf.size() - end);
      end += got;
      std::size_t at = 0;
      while (left > 0 && end - at >= 2 && end - at >= 2U + m13::get16(buf.data() + at)) {
        const std::size_t size = m13::get16(buf.data() + at);
        if (size > 0) {
          state.on(m13::Bytes{buf.data() + at + 2, size});
          --left;
        }
        at += 2 + size;
      }
      std::copy(buf.begin() + static_cast<std::ptrdiff_t>(at), buf.begin() + static_cast<std::ptrdiff_t>(end),
                buf.begin());
      end -= at;
    }
    state.write([](m13::Bytes m) {
      std::uint8_t head[2];
      m13::put16(head, static_cast<std::uint16_t>(m.size()));
      std::fwrite(head, 1, 2, stdout);
      std::fwrite(m.data(), 1, m.size(), stdout);
    });
    return 0;
  } catch (const std::exception& e) {
    std::fprintf(stderr, "itch-state: %s\n", e.what());
    return 1;
  }
}
