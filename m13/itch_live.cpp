// itch-live: the book of a whole market from a live feed.
//
//   itch-live [options]
//     --a ADDR --b ADDR    the two lines (127.0.0.1:26400 and :26401)
//     --repeats ADDR       where to ask for missing messages (127.0.0.1:26402)
//     --threads 1|2        2 = one thread only receives, the other keeps the book
//     --wait US --retry US --tries N     how long the other line gets, and how often to ask
//     --every MINUTES      a checksum of the whole market this often (30)
//     --quiet SECONDS      stop when nothing has come for this long (10)
//
// stdout has the same lines as itch-book's for the number of messages, the checksums and what is left at the end, so
// the two can be compared. stderr says what the network did and how long a packet took from the kernel to the book.
// Exit 3 means that messages were lost for good, so the book is wrong.

#include <array>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <memory>
#include <stdexcept>
#include <string>
#include <string_view>
#include <thread>
#include <vector>

#include "arbiter.hpp"
#include "itchbook/bench/histogram.hpp"
#include "itchbook/book/builder.hpp"
#include "itchbook/io/spsc_ring.hpp"
#include "itchbook/itch/dispatch.hpp"
#include "udp.hpp"

namespace {

using namespace itchbook;       // NOLINT(google-build-using-namespace)
using namespace itchbook::m13;  // NOLINT(google-build-using-namespace)
using ull = unsigned long long;

struct Options {
  std::string a = "127.0.0.1:26400";
  std::string b = "127.0.0.1:26401";
  std::string repeats = "127.0.0.1:26402";
  unsigned threads = 1;
  double quiet = 10;
  std::uint64_t every_min = 30;
  ArbiterOptions arbiter;
};

struct Packet {
  std::uint64_t at = 0;  // when the kernel got it
  std::uint32_t line = 0;
  std::uint32_t size = 0;
  std::array<std::uint8_t, 2048> data;
};

// The three sockets, and the next packet from any of them.
class Lines {
 public:
  explicit Lines(const Options& o)
      : a_at_(address(o.a)), b_at_(address(o.b)), server_(address(o.repeats)), a_(&a_at_), b_(&b_at_), r_(nullptr) {}
  bool next(Packet& p) {
    const Udp* const all[3] = {&a_, &b_, &r_};
    for (unsigned k = 0; k < 3; ++k) {
      turn_ = turn_ == 2 ? 0 : turn_ + 1;
      if (const std::size_t n = all[turn_]->receive(p.data, p.at); n != 0) {
        p.line = turn_;
        p.size = static_cast<std::uint32_t>(n);
        return true;
      }
    }
    return false;
  }
  // Sleep until something comes, but not for longer than `ms`.
  void wait(int ms) const {
    pollfd f[3] = {{a_.fd(), POLLIN, 0}, {b_.fd(), POLLIN, 0}, {r_.fd(), POLLIN, 0}};
    ::poll(f, 3, ms);
  }
  void ask(const Session& s, std::uint64_t first, std::uint16_t n) const {
    std::uint8_t h[kHeader];
    write_header(h, {s, first, n});
    r_.send(h, server_);
  }
  [[nodiscard]] int buffer() const { return a_.receive_buffer(); }

 private:
  sockaddr_in a_at_;
  sockaddr_in b_at_;
  sockaddr_in server_;
  Udp a_;
  Udp b_;
  Udp r_;
  unsigned turn_ = 2;
};

class Live {
 public:
  Live(const Options& o, Lines& lines) : lines_(lines), book_(snapshots(o.every_min)), arbiter_(*this, o.arbiter) {}

  // What the arbiter calls.
  void message(std::uint64_t /*sequence*/, Bytes m, std::uint64_t came) {
    if (done_.empty() || done_.back() != came) {
      done_.push_back(came);
    }
    if (!m.empty() && itch::decode(m.data(), m.size(), book_) == itch::DecodeStatus::ok) {
      ++messages_;
    } else {
      ++unreadable_;
    }
  }
  void lost(std::uint64_t first, std::uint64_t n) {
    std::fprintf(stderr, "itch-live: messages %llu to %llu are lost, the book is wrong from here on\n",
                 static_cast<ull>(first), static_cast<ull>(first + n - 1));
  }
  void request(std::uint64_t first, std::uint16_t n) { lines_.ask(arbiter_.session(), first, n); }

  void packet(const Packet& p) {
    arbiter_.packet(p.line, {p.data.data(), p.size}, p.at);
    applied();
  }
  void tick() {
    if (arbiter_.deadline() != Arbiter<Live>::kNever) {
      arbiter_.poll(now_ns());
      applied();
    }
  }
  [[nodiscard]] bool finished() const { return arbiter_.finished(); }
  [[nodiscard]] bool hole() const { return arbiter_.deadline() != Arbiter<Live>::kNever; }

  int report() {
    book_.finish();
    const auto& b = book_.book();
    std::printf("messages\t%llu\n", static_cast<ull>(messages_));
    std::printf("end_live_orders\t%llu\n", static_cast<ull>(b.live_orders()));
    std::printf("end_levels\t%llu\n", static_cast<ull>(b.level_count()));
    for (const auto& s : book_.snapshots()) {
      const std::uint64_t t = s.at_ns / 1'000'000'000U;
      std::printf("snap\t%02llu:%02llu:%02llu\t%llu\t%llu\t%llu\n", static_cast<ull>(t / 3600),
                  static_cast<ull>(t / 60 % 60), static_cast<ull>(t % 60), static_cast<ull>(s.checksum),
                  static_cast<ull>(s.live_orders), static_cast<ull>(s.levels));
    }
    const ArbiterStats& s = arbiter_.stats();
    std::fprintf(stderr,
                 "itch-live: %llu packets, %llu messages. First by line A %llu, by B %llu, by a repeat %llu\n"
                 "  holes %llu, requests %llu, messages held behind a hole %llu, lost %llu, malformed packets %llu\n",
                 static_cast<ull>(s.packets), static_cast<ull>(s.delivered), static_cast<ull>(s.first_by[0]),
                 static_cast<ull>(s.first_by[1]), static_cast<ull>(s.first_by[2]), static_cast<ull>(s.holes),
                 static_cast<ull>(s.requests), static_cast<ull>(s.held), static_cast<ull>(s.lost),
                 static_cast<ull>(s.malformed));
    std::fprintf(stderr, "  kernel to book, us a packet: p50 %.1f  p90 %.1f  p99 %.1f  p99.9 %.1f  max %.1f\n", us(0.5),
                 us(0.9), us(0.99), us(0.999), static_cast<double>(latency_.max()) / 1e3);
    if (s.lost > 0) {
      return 3;
    }
    return unreadable_ == 0 && finished() ? 0 : 2;
  }

 private:
  // Every packet that brought something new counts once, from the kernel to the book, the time behind a hole included.
  void applied() {
    if (!done_.empty()) {
      const std::uint64_t now = now_ns();
      for (const std::uint64_t came : done_) {
        latency_.record(now > came ? now - came : 0);
      }
      done_.clear();
    }
  }
  static book::BuilderOptions snapshots(std::uint64_t every_min) {
    book::BuilderOptions o;
    constexpr std::uint64_t kMin = 60'000'000'000U;
    for (std::uint64_t t = 210 * kMin; t <= 1230 * kMin; t += every_min * kMin) {
      o.snapshot_times_ns.push_back(t);
    }
    return o;
  }
  [[nodiscard]] double us(double q) const { return static_cast<double>(latency_.quantile(q)) / 1e3; }

  Lines& lines_;
  book::BookBuilder<book::FastBook> book_;
  Arbiter<Live> arbiter_;
  bench::Histogram latency_;
  std::vector<std::uint64_t> done_;  // when the packets came whose messages are in the book now
  std::uint64_t messages_ = 0;
  std::uint64_t unreadable_ = 0;
};

// Has nothing come for too long? And spin a while before going to sleep.
class Patience {
 public:
  explicit Patience(double seconds) : limit_(static_cast<std::uint64_t>(seconds * 1e9)) {}
  void busy() { idle_ = 0; }
  // Returns false when it is time to give up.
  bool idle(const Lines& lines, bool may_sleep) {
    if (++idle_ < 20'000) {
      return true;
    }
    if (idle_ == 20'000) {
      since_ = now_ns();
    }
    if (may_sleep) {
      lines.wait(1);
    }
    return now_ns() - since_ < limit_;
  }

 private:
  std::uint64_t limit_;
  std::uint64_t idle_ = 0;
  std::uint64_t since_ = 0;
};

int one_thread(const Options& o) {
  hurry();
  Lines lines(o);
  auto live = std::make_unique<Live>(o, lines);
  auto p = std::make_unique<Packet>();
  std::fprintf(stderr, "itch-live: listening, receive buffer %d kB\n", lines.buffer() / 1024);
  Patience patience(o.quiet);
  while (!live->finished()) {
    if (lines.next(*p)) {
      live->packet(*p);
      patience.busy();
    } else if (!patience.idle(lines, !live->hole())) {
      std::fprintf(stderr, "itch-live: the feed is silent\n");
      break;
    }
    live->tick();
  }
  return live->report();
}

// One thread empties the sockets into a ring. The kernel's buffer is small, and a slow moment of the book then costs
// room in the ring and no packets.
int two_threads(const Options& o) {
  hurry();
  Lines lines(o);
  auto live = std::make_unique<Live>(o, lines);
  io::SpscBlockRing ring(1U << 15U, sizeof(Packet));
  std::atomic<bool> stop{false};
  std::atomic<bool> silent{false};
  std::fprintf(stderr, "itch-live: listening on a thread of its own, receive buffer %d kB\n", lines.buffer() / 1024);
  std::thread receiver([&] {
    hurry();
    Patience patience(o.quiet);
    while (!stop.load(std::memory_order_relaxed)) {
      auto* p = reinterpret_cast<Packet*>(ring.begin_write().data());
      if (lines.next(*p)) {
        ring.commit_write(sizeof(Packet));
        patience.busy();
      } else if (!patience.idle(lines, true)) {
        silent.store(true, std::memory_order_release);
        break;
      }
    }
  });
  io::SpscBlockRing::Block b{};
  while (!live->finished()) {
    if (ring.try_read(b)) {
      live->packet(*reinterpret_cast<const Packet*>(b.data));
      ring.release_read();
    } else if (silent.load(std::memory_order_acquire) && !ring.try_read(b)) {
      std::fprintf(stderr, "itch-live: the feed is silent\n");
      break;
    }
    live->tick();
  }
  stop.store(true, std::memory_order_relaxed);
  while (ring.try_read(b)) {  // the receiver may be waiting for room
    ring.release_read();
  }
  receiver.join();
  return live->report();
}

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
    } else if (k == "--threads") {
      o.threads = static_cast<unsigned>(std::stoul(v));
    } else if (k == "--quiet") {
      o.quiet = std::stod(v);
    } else if (k == "--every") {
      o.every_min = std::stoull(v);
    } else if (k == "--wait") {
      o.arbiter.wait = std::stoull(v) * 1000;
    } else if (k == "--retry") {
      o.arbiter.retry = std::stoull(v) * 1000;
    } else if (k == "--tries") {
      o.arbiter.tries = static_cast<std::uint32_t>(std::stoul(v));
    } else {
      throw std::runtime_error("unknown option " + std::string(k) + " (see the top of itch_live.cpp)");
    }
  }
  if (o.threads < 1 || o.threads > 2 || o.every_min == 0) {
    throw std::runtime_error("--threads is 1 or 2, and --every at least a minute");
  }
  return o;
}

}  // namespace

int main(int argc, char** argv) {
  try {
    const Options o = options(argc, argv);
    return o.threads == 1 ? one_thread(o) : two_threads(o);
  } catch (const std::exception& e) {
    std::fprintf(stderr, "itch-live: %s\n", e.what());
    return 1;
  }
}
