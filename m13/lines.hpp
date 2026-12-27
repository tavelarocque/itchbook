#pragma once
// The receiving end of the feed, for itch-live and itch-picture: line A, line B and the socket on which repeats come.

#include <poll.h>

#include <array>
#include <cstdint>
#include <string>

#include "arbiter.hpp"
#include "mold.hpp"
#include "udp.hpp"

namespace itchbook::m13 {

struct Packet {
  std::uint64_t at = 0;     // when the kernel got it
  std::uint64_t asked = 0;  // when we asked for it
  std::uint64_t got = 0;    // when we had it
  std::uint32_t line = 0;
  std::uint32_t size = 0;
  std::array<std::uint8_t, 2048> data;
};

// The three sockets, and the next packet from any of them.
class Lines {
 public:
  Lines(const std::string& a, const std::string& b, const std::string& repeats)
      : a_at_(address(a)), b_at_(address(b)), server_(address(repeats)), a_(&a_at_), b_(&b_at_), r_(nullptr) {}
  bool next(Packet& p) {
    const Udp* const all[3] = {&a_, &b_, &r_};
    for (unsigned k = 0; k < 3; ++k) {
      turn_ = turn_ == 2 ? 0 : turn_ + 1;
      p.asked = now_ns();
      if (const std::size_t n = all[turn_]->receive(p.data, p.at); n != 0) {
        p.got = now_ns();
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

// Are we working through packets that came a while ago? Then more are waiting, and the answer to a request may be among
// them. Whoever looks at the clock in such a moment gives up on messages that he has and has not read yet. So a
// receiver asks and gives up only when it is level with the feed.
[[nodiscard]] inline bool behind(const Packet& p) noexcept { return now_ns() > p.at + 1'000'000U; }

// Have we heard only other sessions for too long? Then ours has ended without a word, or was never the right one.
class Company {
 public:
  explicit Company(double seconds) : limit_(static_cast<std::uint64_t>(seconds * 1e9)) {}
  // Call it after every packet. False = we are alone.
  [[nodiscard]] bool look(const ArbiterStats& s) {
    if (s.packets - s.other_session != ours_) {
      ours_ = s.packets - s.other_session;
      since_ = 0;
    } else if (since_ == 0) {
      since_ = now_ns();
    }
    return since_ == 0 || now_ns() - since_ < limit_;
  }

 private:
  std::uint64_t limit_;
  std::uint64_t ours_ = 0;
  std::uint64_t since_ = 0;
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

}  // namespace itchbook::m13
