// itch-send: play a day of ITCH as a live feed, in MoldUDP64 packets on two lines, and answer requests for repeats.
//
//   itch-send [options] FILE|-
//     --a ADDR --b ADDR    the two lines (127.0.0.1:26400 and :26401; multicast groups work too)
//     --repeats ADDR       where requests come in (127.0.0.1:26402)
//     --pictures ADDR      serve a picture of the day over TCP there, for receivers that come late (off)
//     --speed X            1 = as it happened, 10 = ten times as fast. Without it: as fast as possible
//     --rate N             at most N messages a second
//     --from HH:MM:SS      everything before this time goes out at --rate (or 2 million a second), --speed counts after
//     --until HH:MM:SS     stop there
//     --max-messages N
//     --loss P --both P --twice P --swap P --seed N     a bad network: packets lost on one line, on both, sent twice,
//                          or sent after the next one
//     --keep N             messages kept for repeats, a power of two (1048576)
//     --most N             messages in the answer to one request (2000), however many it names
//     --linger SECONDS     how long to go on answering after the end (2)
//
// Packets are filled the way a server does it: whatever is due when a packet leaves goes into it, up to 1,400 bytes.

#include <sys/wait.h>

#include <chrono>
#include <csignal>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <memory>
#include <optional>
#include <random>
#include <string>
#include <string_view>
#include <vector>

#include "day_state.hpp"
#include "itchbook/io/source.hpp"
#include "itchbook/io/spsc_ring.hpp"
#include "mold.hpp"
#include "soup.hpp"
#include "udp.hpp"

namespace {

using namespace itchbook;       // NOLINT(google-build-using-namespace)
using namespace itchbook::m13;  // NOLINT(google-build-using-namespace)
using ull = unsigned long long;

struct Options {
  std::string a = "127.0.0.1:26400";
  std::string b = "127.0.0.1:26401";
  std::string repeats = "127.0.0.1:26402";
  std::string pictures;
  std::string file;
  double speed = 0;
  double rate = 0;
  std::uint64_t from = 0;
  std::uint64_t until = UINT64_MAX;
  std::uint64_t max_messages = UINT64_MAX;
  double loss = 0;
  double both = 0;
  double twice = 0;
  double swap = 0;
  std::uint64_t seed = 1;
  std::uint64_t keep = 1U << 20U;
  std::uint64_t most = 2000;
  double linger = 2;
};

// The messages of a file, one after the other.
class Messages {
 public:
  explicit Messages(const std::string& path) : src_(io::open_source(path)), buf_(std::size_t{4} << 20U) {}
  // The next message, or an empty span at the end. Good until the next call.
  Bytes next() {
    for (;;) {
      if (end_ - at_ >= 2) {
        const std::size_t n = get16(buf_.data() + at_);
        if (end_ - at_ >= 2 + n) {
          const Bytes m{buf_.data() + at_ + 2, n};
          at_ += 2 + n;
          if (n == 0) {  // the file's own end of session
            continue;
          }
          return m;
        }
      }
      std::memmove(buf_.data(), buf_.data() + at_, end_ - at_);
      end_ -= at_;
      at_ = 0;
      const std::size_t n = src_.read(buf_.data() + end_, buf_.size() - end_);
      if (n == 0) {
        return {};
      }
      end_ += n;
    }
  }

 private:
  io::PrefetchSource src_;
  std::vector<std::uint8_t> buf_;
  std::size_t at_ = 0;
  std::size_t end_ = 0;
};

// ITCH puts the time into bytes 5 to 10 of every message.
std::uint64_t time_of(Bytes m) {
  std::uint64_t t = 0;
  for (std::size_t i = 5; i < 11; ++i) {
    t = (t << 8U) | m[i];
  }
  return t;
}

class Server {
 public:
  explicit Server(const Options& o)
      : o_(o),
        a_(address(o.a)),
        b_(address(o.b)),
        ears_at_(address(o.repeats)),
        out_(nullptr),
        ears_(&ears_at_),
        kept_(o.keep),
        random_(o.seed) {
    std::memcpy(session_.data(), "ITCHBOOK13", session_.size());
    if (!o.pictures.empty()) {
      const sockaddr_in at = address(o.pictures);
      door_.emplace(::socket(AF_INET, SOCK_STREAM, 0));
      const int on = 1;
      setsockopt(door_->fd(), SOL_SOCKET, SO_REUSEADDR, &on, sizeof on);
      if (::bind(door_->fd(), reinterpret_cast<const sockaddr*>(&at), sizeof at) != 0 ||
          ::listen(door_->fd(), 8) != 0) {
        throw failed("the address for pictures");
      }
      fcntl(door_->fd(), F_SETFL, fcntl(door_->fd(), F_GETFL) | O_NONBLOCK);
      std::signal(SIGCHLD, SIG_IGN);  // nobody has to wait for the processes that serve pictures
    }
  }

  void run() {
    hurry();
    Messages in(o_.file);
    const std::uint64_t start = now_ns();
    std::uint64_t began = 0;  // when --speed started to count
    std::uint64_t sent_before = 0;
    const double rate = o_.rate > 0 ? o_.rate : (o_.speed > 0 ? 2e6 : 0);
    Bytes m = in.next();
    while (!m.empty() && next_ <= o_.max_messages) {
      const std::uint64_t t = time_of(m);
      if (t >= o_.until) {
        break;
      }
      // When is this message due?
      std::uint64_t due = 0;
      if (o_.speed > 0 && t >= o_.from) {
        if (began == 0) {
          began = now_ns();
          first_time_ = t;
        }
        due = began + static_cast<std::uint64_t>(static_cast<double>(t - first_time_) / o_.speed);
      } else if (rate > 0) {
        due = start + static_cast<std::uint64_t>(static_cast<double>(next_ - 1) / rate * 1e9);
      }
      if (due > now_ns()) {
        flush();  // nothing else is due yet, so what we have goes out
        while (due > now_ns()) {
          idle();
        }
      }
      add(m);
      m = in.next();
      sent_before = next_;
    }
    flush();
    const double seconds = static_cast<double>(now_ns() - start) / 1e9;
    std::fprintf(stderr, "itch-send: %llu messages in %llu packets a line, %.1f s, %.2f million a second\n",
                 static_cast<ull>(next_ - 1), static_cast<ull>(packets_), seconds,
                 static_cast<double>(sent_before) / seconds / 1e6);
    finish();
    std::fprintf(stderr,
                 "  lost on purpose: %llu packets on one line, %llu on both. Requests %llu, messages repeated %llu, "
                 "too old to repeat %llu\n",
                 static_cast<ull>(lost_one_), static_cast<ull>(lost_both_), static_cast<ull>(requests_),
                 static_cast<ull>(repeated_), static_cast<ull>(too_old_));
  }

 private:
  struct Kept {
    std::uint8_t size = 0;
    std::array<std::uint8_t, kMaxMessage> data;
  };

  void add(Bytes m) {
    if (m.size() > kMaxMessage) {
      throw std::runtime_error("a message is longer than any in ITCH 5.0");
    }
    if (!packet_.fits(m.size())) {
      flush();
    }
    packet_.add(m);
    Kept& k = kept_[next_ & (o_.keep - 1)];
    k.size = static_cast<std::uint8_t>(m.size());
    std::memcpy(k.data.data(), m.data(), m.size());
    if (door_) {
      state_.on(m);
    }
    ++next_;
  }
  void flush() {
    if (packet_.count() == 0) {
      return;
    }
    const Bytes p = packet_.finish();
    ++packets_;
    if (o_.both > 0 && chance(o_.both)) {
      ++lost_both_;
    } else {
      put(p, a_, 0);
      put(p, b_, 1);
    }
    packet_.begin(session_, next_);
    last_sent_ = now_ns();
    if (packets_ % 8 == 0) {
      answer();
    }
    if (packets_ % 64 == 0) {
      picture();
    }
  }
  bool chance(double p) { return std::uniform_real_distribution<>(0, 1)(random_) < p; }
  // One line of a network that may be bad.
  void put(Bytes p, const sockaddr_in& to, std::size_t line) {
    if (o_.loss > 0 && chance(o_.loss)) {
      ++lost_one_;
      return;
    }
    if (o_.swap > 0 && late_[line].empty() && chance(o_.swap)) {
      late_[line].assign(p.begin(), p.end());
      return;
    }
    out_.send(p, to);
    if (o_.twice > 0 && chance(o_.twice)) {
      out_.send(p, to);
    }
    if (!late_[line].empty()) {
      out_.send(late_[line], to);
      late_[line].clear();
    }
  }
  void say(std::uint16_t what) {  // a heartbeat or the end of the session
    std::uint8_t h[kHeader];
    write_header(h, {session_, next_, what});
    out_.send(h, a_);
    out_.send(h, b_);
    last_sent_ = now_ns();
  }
  void idle() {
    picture();
    if (!answer() && now_ns() - last_sent_ > 1'000'000'000U) {
      say(kHeartbeat);
    }
  }
  // Somebody wants a picture. The feed cannot stop for as long as it takes to write out a million orders, and the
  // picture must not change meanwhile. So a copy of this process does it: fork() gives it the memory as it is now, and
  // the system copies a page only when one of the two writes to it.
  // The copy has this thread alone and not the one that reads the file. It needs neither the file nor the feed's
  // sockets, and it leaves with _exit(), so that nothing is cleaned up twice.
  void picture() {
    if (!door_) {
      return;
    }
    const int fd = ::accept(door_->fd(), nullptr, nullptr);
    if (fd < 0) {
      return;
    }
    const std::uint64_t before = now_ns();
    const pid_t child = ::fork();
    if (child == 0) {
      fcntl(fd, F_SETFL, fcntl(fd, F_GETFL) & ~O_NONBLOCK);
      const timeval patience{5, 0};
      setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &patience, sizeof patience);
      std::signal(SIGPIPE, SIG_IGN);
      const bool good = PictureServer(fd, session_).serve(state_, next_);
      ::_exit(good ? 0 : 1);
    }
    ::close(fd);
    if (child < 0) {
      throw failed("fork");
    }
    ++pictures_;
    std::fprintf(stderr, "itch-send: a picture with %zu orders before message %llu, the feed stood still for %.1f ms\n",
                 state_.live_orders(), static_cast<ull>(next_), static_cast<double>(now_ns() - before) / 1e6);
  }
  // Answer one request, if there is one.
  bool answer() {
    std::uint8_t q[64];
    std::uint64_t at = 0;
    sockaddr_in who{};
    if (ears_.receive(q, at, &who) != kHeader) {
      return false;
    }
    const Header h = read_header(q);
    ++requests_;
    std::uint64_t s = h.sequence;
    const std::uint64_t to = std::min(s + std::min<std::uint64_t>(h.count, o_.most), next_ - packet_.count());
    if (h.session != session_ || s == 0 || s >= to) {
      return true;
    }
    if (next_ - s > o_.keep) {
      ++too_old_;
      return true;
    }
    Writer w(session_, s);
    for (; s < to; ++s) {
      const Kept& k = kept_[s & (o_.keep - 1)];
      if (!w.fits(k.size)) {
        ears_.send(w.finish(), who);
        w.begin(session_, s);
      }
      w.add({k.data.data(), k.size});
      ++repeated_;
    }
    ears_.send(w.finish(), who);
    return true;
  }
  void finish() {
    for (std::size_t line = 0; line < 2; ++line) {
      if (!late_[line].empty()) {
        out_.send(late_[line], line == 0 ? a_ : b_);
      }
    }
    std::uint64_t quiet = now_ns();
    std::uint64_t said = 0;
    while (static_cast<double>(now_ns() - quiet) < o_.linger * 1e9) {
      if (now_ns() - said > 20'000'000U) {
        say(kEnd);
        said = now_ns();
      }
      const std::uint64_t before = pictures_;
      picture();
      if (answer() || pictures_ != before) {
        quiet = now_ns();
      }
    }
  }

  const Options& o_;
  sockaddr_in a_;
  sockaddr_in b_;
  sockaddr_in ears_at_;
  Udp out_;
  Udp ears_;
  Session session_{};
  std::vector<Kept> kept_;
  std::optional<Tcp> door_;
  DayState state_;  // only kept if somebody may ask for a picture
  std::uint64_t pictures_ = 0;
  std::uint64_t next_ = 1;  // number of the next message
  Writer packet_{Session{'I', 'T', 'C', 'H', 'B', 'O', 'O', 'K', '1', '3'}, 1};
  std::mt19937_64 random_;
  std::vector<std::uint8_t> late_[2];
  std::uint64_t first_time_ = 0;
  std::uint64_t last_sent_ = now_ns();
  std::uint64_t packets_ = 0;
  std::uint64_t lost_one_ = 0;
  std::uint64_t lost_both_ = 0;
  std::uint64_t requests_ = 0;
  std::uint64_t repeated_ = 0;
  std::uint64_t too_old_ = 0;
};

std::uint64_t clock_time(const std::string& s) {
  unsigned h = 0;
  unsigned m = 0;
  unsigned x = 0;
  if (std::sscanf(s.c_str(), "%u:%u:%u", &h, &m, &x) != 3) {
    throw std::runtime_error("not a time: " + s);
  }
  return (std::uint64_t{h} * 3600 + std::uint64_t{m} * 60 + x) * 1'000'000'000U;
}

Options options(int argc, char** argv) {
  Options o;
  for (int i = 1; i < argc; ++i) {
    const std::string_view k = argv[i];
    if (k == "-" || !k.starts_with("--")) {
      o.file = k;
      continue;
    }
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
    } else if (k == "--speed") {
      o.speed = std::stod(v);
    } else if (k == "--rate") {
      o.rate = std::stod(v);
    } else if (k == "--from") {
      o.from = clock_time(v);
    } else if (k == "--until") {
      o.until = clock_time(v);
    } else if (k == "--max-messages") {
      o.max_messages = std::stoull(v);
    } else if (k == "--loss") {
      o.loss = std::stod(v);
    } else if (k == "--both") {
      o.both = std::stod(v);
    } else if (k == "--twice") {
      o.twice = std::stod(v);
    } else if (k == "--swap") {
      o.swap = std::stod(v);
    } else if (k == "--seed") {
      o.seed = std::stoull(v);
    } else if (k == "--keep") {
      o.keep = std::stoull(v);
    } else if (k == "--most") {
      o.most = std::stoull(v);
    } else if (k == "--linger") {
      o.linger = std::stod(v);
    } else {
      throw std::runtime_error("unknown option " + std::string(k));
    }
  }
  if (o.file.empty() || o.keep == 0 || (o.keep & (o.keep - 1)) != 0) {
    throw std::runtime_error("usage: itch-send [--speed X] [--loss P] ... FILE (see the top of itch_send.cpp)");
  }
  return o;
}

}  // namespace

int main(int argc, char** argv) {
  try {
    const Options o = options(argc, argv);
    Server(o).run();
    return 0;
  } catch (const std::exception& e) {
    std::fprintf(stderr, "itch-send: %s\n", e.what());
    return 1;
  }
}
