#pragma once
// From packets on two lines to one stream of messages without holes.
//
// NASDAQ sends the same packets twice, on line A and line B, and UDP may lose,
// repeat or reorder any of them. The arbiter hands every message on exactly
// once and in order, whichever line brings it first. If a message is missing it
// keeps what came after it, waits a moment for the other line, then asks for a
// repeat, and asks again. Only when that fails several times does it give up,
// says which messages are lost, and goes on.
//
// It has no socket, no clock and no thread. The caller gives it packets and the
// time, and sends the requests it asks for. So a test can play any sequence of
// losses and delays, and the same input always gives the same output.
//
// Handler:
//   void message(std::uint64_t sequence, Bytes m);
//   void lost(std::uint64_t first, std::uint64_t n);          // the book is wrong from here on
//   void request(std::uint64_t first, std::uint16_t n);       // to the repeat server

#include <algorithm>
#include <array>
#include <cstdint>
#include <cstring>
#include <vector>

#include "mold.hpp"

namespace itchbook::m13 {

struct ArbiterOptions {
  std::uint64_t first = 1;           // number of the first message; 0 = wherever the first packet starts
  std::uint64_t wait = 500'000;      // ns: how long the other line gets before we ask
  std::uint64_t retry = 5'000'000;   // ns between two requests for the same hole
  std::uint32_t tries = 5;           // requests before giving up
  std::uint32_t window = 1U << 16U;  // messages kept behind a hole, a power of two
};

struct ArbiterStats {
  std::uint64_t packets = 0;
  std::uint64_t malformed = 0;      // too short, or blocks that do not fill the packet
  std::uint64_t other_session = 0;  // packets of a session we do not follow
  std::uint64_t delivered = 0;
  std::uint64_t repeated = 0;  // messages that had come before, mostly the slower line
  std::uint64_t held = 0;      // messages that had to wait behind a hole
  std::uint64_t too_far = 0;   // messages beyond the window, dropped and asked for later
  std::uint64_t holes = 0;     // times the stream stopped at a missing message
  std::uint64_t requests = 0;
  std::uint64_t lost = 0;       // messages given up
  std::uint64_t first_by[3]{};  // messages that a line brought first: A, B, repeats
};

template <class Handler>
class Arbiter {
 public:
  static constexpr std::uint64_t kNever = UINT64_MAX;

  Arbiter(Handler& h, ArbiterOptions o) : h_(h), o_(o), slots_(o.window), next_(o.first) {}

  // A packet came on `line` (0 = A, 1 = B, 2 = repeats) at time `now`.
  void packet(unsigned line, Bytes p, std::uint64_t now) {
    ++st_.packets;
    if (p.size() < kHeader) {
      ++st_.malformed;
      return;
    }
    const Header x = read_header(p.data());
    const std::uint16_t n = x.count == kEnd ? 0 : x.count;
    if (!well_formed(p, n)) {
      ++st_.malformed;
      return;
    }
    if (!known_) {
      session_ = x.session;
      known_ = true;
    } else if (session_ != x.session) {
      ++st_.other_session;
      return;
    }
    if (next_ == 0) {
      next_ = x.sequence;
    }
    seen_ = std::max(seen_, x.sequence + n);
    if (x.count == kEnd) {
      end_ = x.sequence;
    }
    std::size_t at = kHeader;
    for (std::uint32_t i = 0; i < n; ++i) {
      const std::size_t size = get16(p.data() + at);
      take(line, x.sequence + i, p.subspan(at + 2, size));
      at += 2 + size;
    }
    watch(now);
  }

  // Call this at deadline() or later. Does nothing before it.
  void poll(std::uint64_t now) {
    if (now < deadline_) {
      return;
    }
    const std::uint64_t to = hole_end();
    if (asked_ == o_.tries) {
      st_.lost += to - next_;
      h_.lost(next_, to - next_);
      next_ = to;
      release();
      watch(now);
      return;
    }
    ++asked_;
    ++st_.requests;
    deadline_ = now + o_.retry;
    h_.request(next_, static_cast<std::uint16_t>(std::min<std::uint64_t>(to - next_, kEnd - 1)));
  }

  [[nodiscard]] std::uint64_t deadline() const noexcept { return deadline_; }
  [[nodiscard]] std::uint64_t next() const noexcept { return next_; }
  [[nodiscard]] bool finished() const noexcept { return end_ != 0 && next_ >= end_; }
  [[nodiscard]] const ArbiterStats& stats() const noexcept { return st_; }
  [[nodiscard]] const Session& session() const noexcept { return session_; }

 private:
  struct Slot {
    std::uint8_t size = 0;
    std::uint8_t full = 0;
    std::array<std::uint8_t, kMaxMessage> data;
  };
  static_assert(sizeof(Slot) == 64);

  [[nodiscard]] Slot& slot(std::uint64_t sequence) { return slots_[sequence & (o_.window - 1)]; }

  void take(unsigned line, std::uint64_t s, Bytes m) {
    if (s == next_) {
      ++st_.first_by[line];
      deliver(m);
      release();
    } else if (s < next_) {
      ++st_.repeated;
    } else if (s - next_ >= o_.window) {
      ++st_.too_far;
    } else if (Slot& x = slot(s); x.full != 0) {
      ++st_.repeated;
    } else {
      ++st_.first_by[line];
      ++st_.held;
      x.full = 1;
      x.size = static_cast<std::uint8_t>(m.size());
      std::memcpy(x.data.data(), m.data(), m.size());
    }
  }
  void deliver(Bytes m) {
    ++st_.delivered;
    h_.message(next_++, m);
  }
  // Hand on what was waiting for the message just delivered or given up.
  void release() {
    for (Slot* x = &slot(next_); x->full != 0; x = &slot(next_)) {
      x->full = 0;
      deliver({x->data.data(), x->size});
    }
  }
  // Is there a hole now, and is it a new one? A hole that is partly filled counts as new, so that the wait starts
  // again while repeats are coming in.
  void watch(std::uint64_t now) {
    if (next_ >= seen_) {
      deadline_ = kNever;
      hole_ = 0;
    } else if (hole_ != next_) {
      hole_ = next_;
      asked_ = 0;
      ++st_.holes;
      deadline_ = now + o_.wait;
    }
  }
  // The first message after next_ that we have or have never heard of.
  [[nodiscard]] std::uint64_t hole_end() {
    const std::uint64_t last = std::min(seen_, next_ + o_.window);
    std::uint64_t s = next_ + 1;
    while (s < last && slot(s).full == 0) {
      ++s;
    }
    return s < last ? s : seen_;
  }

  Handler& h_;
  ArbiterOptions o_;
  std::vector<Slot> slots_;
  std::uint64_t next_;      // the number we wait for
  std::uint64_t seen_ = 0;  // one more than the highest number heard of
  std::uint64_t end_ = 0;   // set by the end of session
  std::uint64_t hole_ = 0;
  std::uint64_t deadline_ = kNever;
  std::uint32_t asked_ = 0;
  bool known_ = false;
  Session session_{};
  ArbiterStats st_;
};

}  // namespace itchbook::m13
