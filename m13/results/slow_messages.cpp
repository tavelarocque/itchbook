// slow FILE N: which of the first N messages take the book longer than 200 us, and how many price levels it has then.
//   clang++ -std=c++20 -O2 -Iinclude m13/results/slow_messages.cpp src/fast_book.cpp src/reference_book.cpp -lz -o slow
#include <zlib.h>
#include <chrono>
#include <cstdio>
#include <vector>
#include "itchbook/book/builder.hpp"
#include "itchbook/book/fast_book.hpp"
#include "itchbook/itch/dispatch.hpp"
using namespace itchbook;
int main(int, char** a) {
  gzFile f = gzopen(a[1], "rb");
  gzbuffer(f, 1 << 20);
  const long most = atol(a[2]);
  book::BookBuilder<book::FastBook> b{book::BuilderOptions{}};
  unsigned char h[2], m[64];
  auto now = [] { return std::chrono::steady_clock::now(); };
  for (long n = 1; n <= most && gzread(f, h, 2) == 2; ++n) {
    const int len = h[0] * 256 + h[1];
    if (gzread(f, m, len) != len) break;
    const auto t = now();
    const auto lv = b.book().level_count();
    static_cast<void>(itch::decode(m, len, b));
    const double us = std::chrono::duration<double, std::micro>(now() - t).count();
    if (us > 200) {
      unsigned long long ts = 0;
      for (int i = 5; i < 11; ++i) ts = ts << 8 | m[i];
      std::printf("message %ld type %c at %.3f s: %.0f us, levels %zu -> %zu, orders %zu\n", n, m[0], ts / 1e9, us,
                  (size_t)lv, (size_t)b.book().level_count(), (size_t)b.book().live_orders());
    }
  }
}
