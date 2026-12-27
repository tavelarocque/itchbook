#pragma once
// MoldUDP64, the way NASDAQ puts ITCH messages into UDP packets (specification
// version 1.00). A packet is a header of 20 bytes, then message blocks, each a
// length of two bytes and the message. All numbers are big-endian.
//
//   session   10 bytes, letters and digits
//   sequence   8 bytes, the number of the first message in the packet
//   count      2 bytes, 0 = heartbeat, 0xFFFF = end of session
//
// A heartbeat and an end of session carry no message. Their sequence is the
// number that the next message has or would have. A request for a repeat is a
// header alone: the first number wanted, and how many.

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <span>

namespace itchbook::m13 {

using Bytes = std::span<const std::uint8_t>;
using Session = std::array<char, 10>;

inline constexpr std::size_t kHeader = 20;
inline constexpr std::uint16_t kHeartbeat = 0;
inline constexpr std::uint16_t kEnd = 0xFFFF;
// ITCH 5.0's longest message has 50 bytes. Anything above this is no ITCH.
inline constexpr std::size_t kMaxMessage = 62;
// What fits into one Ethernet frame after the IP and UDP headers, with room for a VLAN tag.
inline constexpr std::size_t kMaxPacket = 1400;

struct Header {
  Session session{};
  std::uint64_t sequence = 0;
  std::uint16_t count = 0;
};

[[nodiscard]] inline std::uint16_t get16(const std::uint8_t* p) noexcept {
  return static_cast<std::uint16_t>((unsigned{p[0]} << 8U) | p[1]);
}
[[nodiscard]] inline std::uint64_t get64(const std::uint8_t* p) noexcept {
  std::uint64_t v = 0;
  for (int i = 0; i < 8; ++i) {
    v = (v << 8U) | p[i];
  }
  return v;
}
inline void put16(std::uint8_t* p, std::uint16_t v) noexcept {
  p[0] = static_cast<std::uint8_t>(v >> 8U);
  p[1] = static_cast<std::uint8_t>(v);
}
inline void put64(std::uint8_t* p, std::uint64_t v) noexcept {
  for (int i = 7; i >= 0; --i, v >>= 8U) {
    p[i] = static_cast<std::uint8_t>(v);
  }
}

// `p` has at least kHeader bytes.
[[nodiscard]] inline Header read_header(const std::uint8_t* p) noexcept {
  Header h;
  std::memcpy(h.session.data(), p, h.session.size());
  h.sequence = get64(p + 10);
  h.count = get16(p + 18);
  return h;
}
inline void write_header(std::uint8_t* p, const Header& h) noexcept {
  std::memcpy(p, h.session.data(), h.session.size());
  put64(p + 10, h.sequence);
  put16(p + 18, h.count);
}

// Do the blocks fill the packet exactly, and is every message short enough? Checked before any message is used, so
// that a damaged packet is dropped whole and never in part.
[[nodiscard]] inline bool well_formed(Bytes packet, std::uint16_t count) noexcept {
  std::size_t at = kHeader;
  for (std::uint32_t i = 0; i < count; ++i) {
    if (packet.size() - at < 2) {
      return false;
    }
    const std::size_t n = get16(packet.data() + at);
    at += 2;
    if (n > kMaxMessage || packet.size() - at < n) {
      return false;
    }
    at += n;
  }
  return at == packet.size();
}

// Fills one packet.
class Writer {
 public:
  Writer(const Session& s, std::uint64_t sequence) { begin(s, sequence); }
  void begin(const Session& s, std::uint64_t sequence) {
    h_ = {s, sequence, 0};
    size_ = kHeader;
  }
  [[nodiscard]] bool fits(std::size_t n) const noexcept { return size_ + 2 + n <= kMaxPacket && h_.count < kEnd - 1; }
  void add(Bytes m) {
    put16(buf_.data() + size_, static_cast<std::uint16_t>(m.size()));
    std::copy(m.begin(), m.end(), buf_.data() + size_ + 2);
    size_ += 2 + m.size();
    ++h_.count;
  }
  [[nodiscard]] std::uint16_t count() const noexcept { return h_.count; }
  [[nodiscard]] Bytes finish() {
    write_header(buf_.data(), h_);
    return {buf_.data(), size_};
  }

 private:
  Header h_;
  std::size_t size_ = kHeader;
  std::array<std::uint8_t, kMaxPacket> buf_{};
};

}  // namespace itchbook::m13
