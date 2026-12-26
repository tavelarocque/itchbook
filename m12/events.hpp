#pragma once
// One stock's day as a flat file of events, small enough to replay many times.
//
// A backtest reads the same day again and again. Reading 5 GB of compressed
// messages for every run would make that hopeless, so itch-events reads the day
// once and writes one file per stock: a 32 byte head and then 24 bytes for each
// message that changes the book, prints a trade or halts the stock. Every event
// names its order by a number that counts up from 0 within the stock, so the
// replay finds an order in a plain array. Messages about unknown orders are
// already left out and shares are never more than the order has.
//
// The numbers are little-endian, as on every machine this runs on.

#include <cstddef>
#include <cstdint>

namespace itchbook::m12 {

enum class Kind : std::uint8_t {
  add,        // id, side, price, shares: a new order
  execute,    // id, shares: traded at its price
  off_price,  // id, shares: traded, but not at the displayed price
  cancel,     // id, shares: withdrawn, part or all
  replace,    // id leaves, next joins at price with shares
  hidden,     // price, shares: a trade against an order that was never displayed
  state,      // shares: 1 = trading, 0 = not
};

struct Event {
  std::uint64_t when;  // nanoseconds since midnight (low 48 bits), kind (next 8), side (top 8): 0 buy, 1 sell
  std::uint32_t id;
  std::uint32_t next;
  std::uint32_t price;  // 1/10000 dollar
  std::uint32_t shares;

  [[nodiscard]] std::uint64_t ts() const noexcept { return when & ((std::uint64_t{1} << 48U) - 1); }
  [[nodiscard]] Kind kind() const noexcept { return static_cast<Kind>((when >> 48U) & 0xFFU); }
  [[nodiscard]] unsigned side() const noexcept { return static_cast<unsigned>(when >> 56U); }
};
static_assert(sizeof(Event) == 24 && offsetof(Event, shares) == 20);

[[nodiscard]] inline Event event(std::uint64_t ts, Kind k, unsigned side, std::uint32_t id, std::uint32_t next,
                                 std::uint32_t price, std::uint32_t shares) noexcept {
  return {ts | (static_cast<std::uint64_t>(k) << 48U) | (static_cast<std::uint64_t>(side) << 56U), id, next, price,
          shares};
}

struct Head {
  char magic[8];  // "ITCHEV1" and a zero
  char symbol[8];
  std::uint32_t orders;  // how many ids there are
  char category;         // market category from the stock directory
  char zero[3];
  std::uint64_t events;
};
static_assert(sizeof(Head) == 32);

}  // namespace itchbook::m12
