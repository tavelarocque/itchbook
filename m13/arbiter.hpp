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
// Requests are small and come one after the other. Somebody who has fallen far
// behind and asks for everything at once gets so many packets that he loses
// half of them again, and asks again, and never catches up. So a request names
// `most` messages. While its answer is coming in nothing is asked, and once it
// is complete the next request goes out without waiting.
//
// It has no socket, no clock and no thread. The caller gives it packets and the
// time, and sends the requests it asks for. So a test can play any sequence of
// losses and delays, and the same input always gives the same output.
//
// Handler:
//   void message(std::uint64_t sequence, Bytes m, std::uint64_t came);   // came = when its packet did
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
  std::uint64_t wait = 20'000;       // ns: how long the other line gets before we ask
  std::uint64_t retry = 5'000'000;   // ns without anything new before we ask again
  std::uint32_t tries = 5;           // requests without any answer before giving up
  std::uint16_t most = 1'000;        // messages in one request
  std::uint32_t window = 1U << 16U;  // messages kept behind a hole, a power of two
};

struct ArbiterStats {
  std::uint64_t packets = 0;
  std::uint64_t malformed = 0;      // too short, blocks that do not fill the packet, or an absurd number
  std::uint64_t other_session = 0;  // packets of a session we do not follow
  std::uint64_t delivered = 0;
  std::uint64_t repeated = 0;  // messages that had come before, mostly the slower line
  std::uint64_t held = 0;      // messages that had to wait behind a hole
  std::uint64_t too_far = 0;   // messages beyond the window, dropped and asked for later
  std::uint64_t holes = 0;     // times the stream stopped at a missing message
  std::uint64_t requests = 0;
  std::uint64_t lost = 0;       // messages given up
  std::uint64_t first_by[3]{};  // messages that a line brought first: A, B, repeats

  // For somebody who starts a new arbiter after a loss and wants the whole story.
  void add(const ArbiterStats& o) {
    packets += o.packets;
    malformed += o.malformed;
    other_session += o.other_session;
    delivered += o.delivered;
    repeated += o.repeated;
    held += o.held;
    too_far += o.too_far;
    holes += o.holes;
    requests += o.requests;
    lost += o.lost;
    for (int k = 0; k < 3; ++k) {
      first_by[k] += o.first_by[k];
    }
  }
};

template <class Handler>
class Arbiter {
 public:
  static constexpr std::uint64_t kNever = UINT64_MAX;
  // No day has so many messages. A single packet with such a number would otherwise make us give up everything up to
  // it.
  static constexpr std::uint64_t kFar = std::uint64_t{1} << 32U;

  Arbiter(Handler& h, ArbiterOptions o) : h_(h), o_(o), slots_(o.window), came_(o.window), next_(o.first) {}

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
    if (x.sequence > next_ && x.sequence - next_ > kFar) {
      ++st_.malformed;
      return;
    }
    seen_ = std::max(seen_, x.sequence + n);
    if (x.count == kEnd) {
      end_ = x.sequence;
    }
    std::size_t at = kHeader;
    for (std::uint32_t i = 0; i < n; ++i) {
      const std::size_t size = get16(p.data() + at);
      take(line, x.sequence + i, p.subspan(at + 2, size), now);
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
      hole_ = answer_to_ = want_to_ = 0;
      release();
      watch(now);
      return;
    }
    ++asked_;
    ++st_.requests;
    deadline_ = now + o_.retry;
    const std::uint64_t n = std::min<std::uint64_t>(to - next_, o_.most);
    answer_to_ = next_ + n;
    want_to_ = to;
    h_.request(next_, static_cast<std::uint16_t>(n));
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

  void take(unsigned line, std::uint64_t s, Bytes m, std::uint64_t now) {
    if (s == next_) {
      ++st_.first_by[line];
      deliver(m, now);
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
      came_[s & (o_.window - 1)] = now;
    }
  }
  void deliver(Bytes m, std::uint64_t came) {
    ++st_.delivered;
    h_.message(next_++, m, came);
  }
  // Hand on what was waiting for the message just delivered or given up.
  void release() {
    for (Slot* x = &slot(next_); x->full != 0; x = &slot(next_)) {
      x->full = 0;
      deliver({x->data.data(), x->size}, came_[next_ & (o_.window - 1)]);
    }
  }
  // Where do we stand after something came? Called after every packet.
  void watch(std::uint64_t now) {
    if (next_ >= seen_) {  // no hole
      deadline_ = kNever;
      hole_ = answer_to_ = want_to_ = 0;
      return;
    }
    if (hole_ == next_) {  // the same one, and nothing new
      return;
    }
    hole_ = next_;
    asked_ = 0;
    if (next_ < answer_to_) {  // the answer is coming in
      deadline_ = now + o_.retry;
    } else if (next_ < want_to_) {  // it is complete, and there is more to ask for
      deadline_ = now;
    } else {  // a new hole
      ++st_.holes;
      answer_to_ = want_to_ = 0;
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
  std::vector<std::uint64_t> came_;  // when the message in each slot came
  std::uint64_t next_;               // the number we wait for
  std::uint64_t seen_ = 0;           // one more than the highest number heard of
  std::uint64_t end_ = 0;            // set by the end of session
  std::uint64_t hole_ = 0;           // the missing message that we wait for, 0 = none
  std::uint64_t answer_to_ = 0;      // the last request ends before this number
  std::uint64_t want_to_ = 0;        // and the hole did when it was sent
  std::uint64_t deadline_ = kNever;
  std::uint32_t asked_ = 0;
  bool known_ = false;
  Session session_{};
  ArbiterStats st_;
};

}  // namespace itchbook::m13
