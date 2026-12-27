// libFuzzer target for everything in M13 that reads bytes from a network. The first byte of the input says which part
// gets the rest. What must hold is checked with __builtin_trap(), so breaking it counts as a crash.
//
//   0: the arbiter gets any packets at any times. It has to hand on every number once and in order, and has to say so
//      when it leaves one out.
//   1: the arbiter gets well-formed packets cut from the input, so that the fuzzer gets behind the first checks.
//   2: the client of the picture gets any bytes in any pieces, and what it accepts goes into a book and a day.
//   3: the server of the picture gets any login. It may only serve the right ones, and always answers.

#include <sys/socket.h>
#include <unistd.h>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <memory>
#include <vector>

#include "arbiter.hpp"
#include "day_state.hpp"
#include "itchbook/book/builder.hpp"
#include "itchbook/itch/dispatch.hpp"
#include "mold.hpp"
#include "soup.hpp"

namespace {

using namespace itchbook;       // NOLINT(google-build-using-namespace)
using namespace itchbook::m13;  // NOLINT(google-build-using-namespace)

void must(bool ok) {
  if (!ok) {
    __builtin_trap();
  }
}

class Input {
 public:
  Input(const std::uint8_t* p, std::size_t n) : rest_(p, n) {}
  [[nodiscard]] bool empty() const { return rest_.empty(); }
  std::uint8_t byte() { return empty() ? std::uint8_t{0} : take(1)[0]; }
  Bytes take(std::size_t n) {
    const Bytes x = rest_.first(std::min(n, rest_.size()));
    rest_ = rest_.subspan(x.size());
    return x;
  }

 private:
  Bytes rest_;
};

constexpr Session kOurs{'S', 'E', 'S', 'S', 'I', 'O', 'N', '0', '0', '1'};
constexpr ArbiterOptions kSmall{.first = 1, .wait = 10, .retry = 100, .tries = 2, .most = 7, .window = 16};

struct Listener {
  bool numbered = false;  // a message starts with its own number
  std::uint64_t expected = 1;
  std::uint64_t handed_on = 0;
  std::uint64_t given_up = 0;
  void message(std::uint64_t s, Bytes m, std::uint64_t /*came*/) {
    must(s == expected && m.size() <= kMaxMessage);
    must(!numbered || m.size() < 8 || get64(m.data()) == s);  // the right message, and not one that lay in its place
    ++expected;
    ++handed_on;
  }
  void lost(std::uint64_t first, std::uint64_t n) {
    must(first == expected && n > 0 && n <= kSmall.most);
    expected += n;
    given_up += n;
  }
  void request(std::uint64_t first, std::uint16_t n) const { must(first == expected && n > 0 && n <= kSmall.most); }
};

void check(const Arbiter<Listener>& a, const Listener& l) {
  must(a.next() == l.expected && a.stats().delivered == l.handed_on && a.stats().lost == l.given_up);
  must(a.stats().held <= a.stats().delivered + kSmall.window);
}

void arbiter(Input in, bool well_made) {
  Listener l;
  l.numbered = well_made;
  Arbiter<Listener> a(l, kSmall);
  std::uint64_t now = 0;
  while (!in.empty()) {
    now += in.byte();
    const unsigned line = in.byte() % 3U;
    if (well_made) {
      const std::uint8_t what = in.byte();
      const std::uint8_t ahead = in.byte();
      const std::uint64_t first = l.expected + (ahead == 255 ? std::uint64_t{1} << 40U : ahead % 24U);
      Writer w(kOurs, first);
      for (unsigned k = 0; k < what % 8U; ++k) {
        const Bytes text = in.take(in.byte() % 80U);  // some are longer than ITCH allows
        std::vector<std::uint8_t> m(text.begin(), text.end());
        if (m.size() >= 8) {
          put64(m.data(), first + k);
        }
        w.add(m);
      }
      std::vector<std::uint8_t> p(w.finish().begin(), w.finish().end());
      if (what >= 250) {
        p.resize(kHeader);
        put16(p.data() + 18, kEnd);
      }
      a.packet(line, p, now);
    } else {
      a.packet(line, in.take(in.byte()), now);
    }
    a.poll(now);
    check(a, l);
  }
  // Left alone, it must come to rest: every hole is asked for and then given up. A number that lies a million ahead
  // would take too long here.
  for (int k = 0; a.deadline() != Arbiter<Listener>::kNever && a.seen() - a.next() < 1'000'000; ++k) {
    must(k < 1'000'000);
    now = std::max(now, a.deadline());
    a.poll(now);
    check(a, l);
  }
}

void picture(Input in) {
  PictureReader r;
  while (!in.empty() && r.state() == PictureReader::State::coming) {
    r.take(in.take(std::size_t{in.byte()} + 1));
  }
  if (r.state() != PictureReader::State::complete) {
    return;
  }
  must(r.next() > 0);
  book::BuilderOptions o;
  const auto b = std::make_unique<book::BookBuilder<book::ReferenceBook>>(o);
  const auto day = std::make_unique<DayState>();
  std::size_t n = 0;
  r.each([&](Bytes m) {
    itch::decode(m.data(), m.size(), *b);
    day->on(m);
    ++n;
  });
  must(n == r.messages());
  std::size_t adds = 0;
  day->write([&](Bytes m) { adds += m[0] == 'A' || m[0] == 'F' ? 1U : 0U; });
  must(adds == day->live_orders());
}

void server(Input in) {
  int ends[2];
  must(::socketpair(AF_UNIX, SOCK_STREAM, 0, ends) == 0);
  std::uint8_t login[kLogin];
  std::memset(login, ' ', sizeof login);
  put16(login, kLogin - 2);
  login[2] = 'L';
  put_number(login + 29, 1);
  // A right login, and the input changes some of it.
  bool changed = false;
  while (!in.empty()) {
    std::uint8_t& where = login[in.byte() % kLogin];
    const std::uint8_t what = in.byte();
    const auto at = static_cast<std::size_t>(&where - login);
    changed = changed || (what != where && (at < 3 || (at >= 19 && at < 29) || at >= 29));
    where = what;
  }
  must(::write(ends[1], login, sizeof login) == static_cast<ssize_t>(sizeof login));
  ::shutdown(ends[1], SHUT_WR);  // the server waits until its client has hung up
  static const DayState day;
  const bool served = PictureServer(ends[0], kOurs).serve(day, 7);
  ::close(ends[0]);
  std::uint8_t answer[256];
  const ssize_t n = ::read(ends[1], answer, sizeof answer);
  ::close(ends[1]);
  must(n >= 4 && answer[2] == (served ? 'A' : 'J') && (served || changed));
  if (served) {
    const char* const session = reinterpret_cast<const char*>(login) + 19;
    must(std::memcmp(session, kOurs.data(), 10) == 0 || std::memcmp(session, "          ", 10) == 0);
    PictureReader r;
    must(r.take({answer, static_cast<std::size_t>(n)}) == PictureReader::State::complete && r.next() == 7);
  }
}

}  // namespace

extern "C" int LLVMFuzzerTestOneInput(const std::uint8_t* data, std::size_t size) {
  if (size == 0) {
    return 0;
  }
  const Input in(data + 1, size - 1);
  switch (data[0] % 4U) {
    case 0: arbiter(in, false); break;
    case 1: arbiter(in, true); break;
    case 2: picture(in); break;
    default: server(in); break;
  }
  return 0;
}
