// itch-burst: how fast does a book have to be? The queue in front of it, at the times of a real day.
//
//   itch-burst [--costs 20,50,92,200,315,400,500,700,1000] [--delay NS] [--max-messages N] FILE|-
//
// NASDAQ stamps every message in nanoseconds. Suppose each arrives at its stamp and takes the same time C to handle,
// one after the other. A message that comes while the one before is still being handled has to wait:
//
//   wait(n) = max(0, wait(n-1) + C - (time(n) - time(n-1)))
//
// Messages do not come alone, though, but in packets, and all of a packet come together. With --delay the sender
// collects: a packet leaves when the next message does not fit into it any more (1,400 bytes), or NS nanoseconds after
// its first message. The wait is counted from there. How long the exchange really collects is in no public document.
//
// Regular hours only (09:30 to 16:00), the whole market. stdout: for each C the part of messages that wait at all, how
// long, and the part of the time the book is busy. Then the time between two messages: how many have the stamp of the
// one before, and the quantiles of the others. Then the largest number of messages in windows of several lengths. The
// stamps are the exchange's. On the way the network spreads a burst out, so the real queue is a little shorter.

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <deque>
#include <exception>
#include <memory>
#include <string>
#include <string_view>
#include <vector>

#include "itchbook/bench/histogram.hpp"
#include "itchbook/io/spsc_ring.hpp"
#include "mold.hpp"

namespace {

using namespace itchbook;       // NOLINT(google-build-using-namespace)
using namespace itchbook::m13;  // NOLINT(google-build-using-namespace)
using ull = unsigned long long;

constexpr std::uint64_t kSecond = 1'000'000'000U;
constexpr std::uint64_t kOpen = (9 * 3600 + 30 * 60) * kSecond;
constexpr std::uint64_t kClose = 16 * 3600 * kSecond;

struct Queue {
  explicit Queue(std::uint64_t c) : cost(c) {}
  std::uint64_t cost;
  std::uint64_t free_at = 0;  // when the book has done everything it has
  std::uint64_t waited = 0;   // messages
  bench::Histogram waits;
  void arrive(std::uint64_t t) {
    const std::uint64_t w = free_at > t ? free_at - t : 0;
    waited += w > 0 ? 1U : 0U;
    waits.record(w);
    free_at = t + w + cost;
  }
};
// What the sender has collected.
struct Collected {
  std::uint64_t delay = 0;
  std::uint64_t first = 0;  // stamp of the first message
  std::uint64_t count = 0;
  std::size_t bytes = 0;
  std::uint64_t packets = 0;
  // Calls out(time, messages) if a packet leaves before a message of this time and size can be added, then adds it.
  template <class Out>
  void add(std::uint64_t t, std::size_t size, Out&& out) {
    if (count != 0 && (t > first + delay || bytes + 2 + size > kMaxPacket)) {
      leave(std::min(t, first + delay), out);
    }
    if (count == 0) {
      first = t;
      bytes = kHeader;
    }
    ++count;
    bytes += 2 + size;
  }
  template <class Out>
  void leave(std::uint64_t t, Out&& out) {
    if (count != 0) {
      out(t, count);
      ++packets;
      count = 0;
    }
  }
};
// The most messages in any window of this length: those with t - width < time <= t.
struct Window {
  explicit Window(std::uint64_t w) : width(w) {}
  std::uint64_t width;
  std::deque<std::uint64_t> in;
  std::size_t most = 0;
  std::uint64_t when = 0;
  void arrive(std::uint64_t t) {
    in.push_back(t);
    while (in.front() + width <= t) {
      in.pop_front();
    }
    if (in.size() > most) {
      most = in.size();
      when = t;
    }
  }
};

int run(const std::string& path, const std::vector<std::uint64_t>& costs, std::uint64_t delay,
        std::uint64_t max_messages) {
  io::PrefetchSource src(io::open_source(path));
  std::vector<std::unique_ptr<Queue>> queues;
  for (const std::uint64_t c : costs) {
    queues.push_back(std::make_unique<Queue>(c));
  }
  Collected packet{.delay = delay};
  const auto arrive = [&](std::uint64_t t, std::uint64_t messages) {
    for (auto& q : queues) {
      for (std::uint64_t k = 0; k < messages; ++k) {
        q->arrive(t);
      }
    }
  };
  std::vector<Window> windows;
  for (const std::uint64_t w : {1'000U, 10'000U, 100'000U, 1'000'000U, 10'000'000U, 1'000'000'000U}) {
    windows.emplace_back(w);
  }
  auto gaps = std::make_unique<bench::Histogram>();  // between messages with different stamps
  std::uint64_t same = 0;
  std::uint64_t before = 0;
  std::vector<std::uint8_t> buf(std::size_t{4} << 20U);
  std::size_t end = 0;
  std::uint64_t n = 0;
  std::uint64_t regular = 0;
  for (bool more = true; more && n < max_messages;) {
    const std::size_t got = src.read(buf.data() + end, buf.size() - end);
    more = got != 0;
    end += got;
    std::size_t at = 0;
    while (end - at >= 2 && end - at >= 2U + get16(buf.data() + at) && n < max_messages) {
      const std::size_t size = get16(buf.data() + at);
      const std::uint8_t* m = buf.data() + at + 2;
      at += 2 + size;
      if (size < 11) {
        continue;
      }
      ++n;
      std::uint64_t t = 0;
      for (std::size_t i = 5; i < 11; ++i) {
        t = (t << 8U) | m[i];
      }
      if (t >= kOpen && t < kClose) {
        ++regular;
        if (t == before) {
          ++same;
        } else if (before != 0) {
          gaps->record(t - before);
        }
        before = t;
        packet.add(t, size, arrive);
        for (Window& w : windows) {
          w.arrive(t);
        }
      }
    }
    std::copy(buf.begin() + static_cast<std::ptrdiff_t>(at), buf.begin() + static_cast<std::ptrdiff_t>(end),
              buf.begin());
    end -= at;
  }
  packet.leave(packet.first + delay, arrive);
  std::printf("messages\t%llu\t%llu\n", static_cast<ull>(n), static_cast<ull>(regular));
  if (delay != 0) {
    std::printf("delay_ns\t%llu\tmessages_per_packet\t%.2f\n", static_cast<ull>(delay),
                static_cast<double>(regular) / static_cast<double>(std::max<std::uint64_t>(packet.packets, 1)));
  }
  std::printf("cost_ns\tbusy\twait\tp50\tp90\tp99\tp99.9\tp99.99\tmax\n");
  for (const auto& q : queues) {
    std::printf("%llu\t%.4f\t%.4f", static_cast<ull>(q->cost),
                static_cast<double>(regular * q->cost) / static_cast<double>(kClose - kOpen),
                static_cast<double>(q->waited) / static_cast<double>(regular == 0 ? 1 : regular));
    for (const double p : {0.5, 0.9, 0.99, 0.999, 0.9999}) {
      std::printf("\t%llu", static_cast<ull>(q->waits.quantile(p)));
    }
    std::printf("\t%llu\n", static_cast<ull>(q->waits.max()));
  }
  std::printf("same_stamp\tp0.01\tp0.1\tp1\tp10\tp50\tp90\n%.4f",
              static_cast<double>(same) / static_cast<double>(regular == 0 ? 1 : regular));
  for (const double p : {0.0001, 0.001, 0.01, 0.1, 0.5, 0.9}) {
    std::printf("\t%llu", static_cast<ull>(gaps->quantile(p)));
  }
  std::printf("\n");
  std::printf("window_ns\tmost\tat_ns\n");
  for (const Window& w : windows) {
    std::printf("%llu\t%zu\t%llu\n", static_cast<ull>(w.width), w.most, static_cast<ull>(w.when));
  }
  return 0;
}

}  // namespace

int main(int argc, char** argv) {
  std::vector<std::uint64_t> costs = {20, 50, 92, 200, 315, 400, 500, 700, 1000};
  std::uint64_t delay = 0;
  std::uint64_t max_messages = UINT64_MAX;
  std::string path;
  try {
    for (int i = 1; i < argc; ++i) {
      const std::string_view k = argv[i];
      if (k == "--costs" && i + 1 < argc) {
        costs.clear();
        std::string v = argv[++i];
        for (std::size_t at = 0; at < v.size();) {
          std::size_t used = 0;
          costs.push_back(std::stoull(v.substr(at), &used));
          at += used + 1;
        }
      } else if (k == "--delay" && i + 1 < argc) {
        delay = std::stoull(argv[++i]);
      } else if (k == "--max-messages" && i + 1 < argc) {
        max_messages = std::stoull(argv[++i]);
      } else {
        path = k;
      }
    }
    if (path.empty()) {
      std::fprintf(stderr, "usage: itch-burst [--costs A,B] [--delay NS] [--max-messages N] FILE|-\n");
      return 1;
    }
    return run(path, costs, delay, max_messages);
  } catch (const std::exception& e) {
    std::fprintf(stderr, "itch-burst: %s\n", e.what());
    return 1;
  }
}
