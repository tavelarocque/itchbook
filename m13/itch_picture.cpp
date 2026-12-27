// itch-picture: listens to the live feed like any receiver, and serves a picture of the day over TCP.
//
//   itch-picture [options]
//     --a ADDR --b ADDR    the two lines, multicast groups if somebody else listens too (127.0.0.1:26400 and :26401)
//     --repeats ADDR       where to ask for missing messages (127.0.0.1:26402)
//     --pictures ADDR      where clients come in (127.0.0.1:26403)
//     --linger SECONDS     how long to go on serving after the end of the day (2)
//     --quiet SECONDS      stop when nothing has come for this long (10)
//
// It has to be there from the first message on, or early enough to get the start by repeats. If a message is lost for
// good its picture would be wrong, and a wrong picture spreads to everybody who asks. So it closes the door and ends
// with code 3.
//
// While it copies itself for a client (soup.hpp) it does not listen. The feed goes on, the kernel keeps the packets,
// and what does not fit is asked for again. Its pictures can be a moment older than the feed, and that does no harm:
// a client applies everything from the picture's number on and asks for what it has not heard itself.

#include <cstdint>
#include <cstdio>
#include <exception>
#include <memory>
#include <stdexcept>
#include <string>
#include <string_view>

#include "arbiter.hpp"
#include "day_state.hpp"
#include "lines.hpp"
#include "soup.hpp"
#include "udp.hpp"

namespace {

using namespace itchbook::m13;  // NOLINT(google-build-using-namespace)
using ull = unsigned long long;

struct Options {
  std::string a = "127.0.0.1:26400";
  std::string b = "127.0.0.1:26401";
  std::string repeats = "127.0.0.1:26402";
  std::string pictures = "127.0.0.1:26403";
  double linger = 2;
  double quiet = 10;
};

class Pictures {
 public:
  explicit Pictures(const Options& o)
      : o_(o), lines_(o.a, o.b, o.repeats), door_(address(o.pictures)), arbiter_(*this, {}), company_(o.quiet) {}

  int run() {
    hurry();
    std::fprintf(stderr, "itch-picture: listening, receive buffer %d kB\n", lines_.buffer() / 1024);
    Patience patience(o_.quiet);
    std::uint64_t ended = 0;
    for (std::uint64_t k = 0;; ++k) {
      bool level = true;
      if (lines_.next(packet_)) {
        arbiter_.packet(packet_.line, {packet_.data.data(), packet_.size}, packet_.at);
        if (!company_.look(arbiter_.stats())) {
          std::fprintf(stderr, "itch-picture: the lines carry another session\n");
          return 2;
        }
        level = !behind(packet_);
        patience.busy();
        if (k % 64 == 0) {
          look();
        }
      } else {
        look();
        if (ended == 0 && !patience.idle(lines_, arbiter_.deadline() == Arbiter<Pictures>::kNever)) {
          std::fprintf(stderr, "itch-picture: the feed is silent\n");
          return 2;
        }
        if (ended != 0) {
          lines_.wait(1);
        }
      }
      if (level && arbiter_.deadline() != Arbiter<Pictures>::kNever) {
        arbiter_.poll(now_ns());
      }
      if (lost_) {
        return 3;
      }
      if (arbiter_.finished()) {
        ended = ended == 0 ? now_ns() : ended;
        if (static_cast<double>(now_ns() - ended) > o_.linger * 1e9) {
          std::fprintf(stderr, "itch-picture: the end of the day after %llu messages, %llu pictures served\n",
                       static_cast<ull>(arbiter_.next() - 1), static_cast<ull>(served_));
          return 0;
        }
      }
    }
  }

  // What the arbiter calls.
  void message(std::uint64_t /*sequence*/, Bytes m, std::uint64_t /*came*/) { state_.on(m); }
  void lost(std::uint64_t first, std::uint64_t n) {
    lost_ = true;
    std::fprintf(stderr, "itch-picture: messages %llu to %llu are lost, so there are no more pictures\n",
                 static_cast<ull>(first), static_cast<ull>(first + n - 1));
  }
  void request(std::uint64_t first, std::uint16_t n) { lines_.ask(arbiter_.session(), first, n); }

 private:
  void look() {
    if (arbiter_.seen() == 0) {
      return;  // before the first packet we do not know the session. Whoever comes now has to wait
    }
    if (const auto stood = door_.look(state_, arbiter_.next(), arbiter_.session())) {
      ++served_;
      std::fprintf(stderr, "itch-picture: %zu orders before message %llu, did not listen for %.1f ms\n",
                   state_.live_orders(), static_cast<ull>(arbiter_.next()), static_cast<double>(*stood) / 1e6);
    }
  }

  const Options& o_;
  Lines lines_;
  PictureDoor door_;
  Arbiter<Pictures> arbiter_;
  Company company_;
  DayState state_;
  Packet packet_;
  std::uint64_t served_ = 0;
  bool lost_ = false;
};

Options options(int argc, char** argv) {
  Options o;
  for (int i = 1; i < argc; ++i) {
    const std::string_view k = argv[i];
    if (++i == argc) {
      throw std::runtime_error("a value is missing after " + std::string(k));
    }
    const std::string v = argv[i];
    if (k == "--a") {
      o.a = v;
    } else if (k == "--b") {
      o.b = v;
    } else if (k == "--repeats") {
      o.repeats = v;
    } else if (k == "--pictures") {
      o.pictures = v;
    } else if (k == "--linger") {
      o.linger = std::stod(v);
    } else if (k == "--quiet") {
      o.quiet = std::stod(v);
    } else {
      throw std::runtime_error("unknown option " + std::string(k) + " (see the top of itch_picture.cpp)");
    }
  }
  return o;
}

}  // namespace

int main(int argc, char** argv) {
  try {
    const Options o = options(argc, argv);
    return std::make_unique<Pictures>(o)->run();
  } catch (const std::exception& e) {
    std::fprintf(stderr, "itch-picture: %s\n", e.what());
    return 1;
  }
}
