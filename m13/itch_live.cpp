// itch-live: the book of a whole market from a live feed.
//
//   itch-live [options]
//     --a ADDR --b ADDR    the two lines (127.0.0.1:26400 and :26401)
//     --repeats ADDR       where to ask for missing messages (127.0.0.1:26402)
//     --pictures ADDR      where to get a picture of the day over TCP (none). With it one can start at any time, and
//                          after a loss for good the book is built again instead of being wrong
//     --threads 1|2        2 = one thread only receives, the other keeps the book
//     --wait US --retry US --tries N     how long the other line gets, and how often to ask
//     --every MINUTES      a checksum of the whole market this often (30)
//     --quiet SECONDS      stop when nothing has come for this long (10)
//     --measure-from HH:MM:SS   how long a packet takes counts from this time of the day on (the start)
//
// stdout has the same lines as itch-book's for the number of messages, the checksums and what is left at the end, so
// the two can be compared. Checksums from before the start, or from between a loss and the next picture, are left out.
// stderr says what the network did and how long a packet took from the kernel to the book. Exit 3 means that messages
// were lost for good and nothing could be done about it, so the book is wrong, or that no book could be started at all.

#include <array>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <memory>
#include <optional>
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
#include "itchbook/itch/endian.hpp"
#include "lines.hpp"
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
  unsigned threads = 1;
  double quiet = 10;
  std::uint64_t every_min = 30;
  std::uint64_t measure_from = 0;
  ArbiterOptions arbiter;
};

// The receiver behind the sockets. It is always in one of two states. Live, it has an arbiter, and what the arbiter
// hands on goes into the book. Waiting, a picture of the day is on its way: packets are only put aside, and when the
// picture is there a new arbiter starts at its number and gets them all. What is older than the picture it drops as a
// repeat, and if something is missing in between it asks for it, as always.
class Live {
 public:
  using Book = book::BookBuilder<book::FastBook>;

  Live(const Options& o, Lines& lines) : o_(o), lines_(lines), company_(o.quiet) {
    if (o_.pictures.empty()) {
      book_ = std::make_unique<Book>(checkpoints(0));
      arbiter_.emplace(*this, o_.arbiter);
    } else {
      fetch();
    }
  }

  // What the arbiter calls.
  void message(std::uint64_t sequence, Bytes m, std::uint64_t came) {
    if (wrong_ && !o_.pictures.empty()) {
      keep(sequence, m, came);  // a picture will replace this book, and may end just before this message
      return;
    }
    if (!measuring_ && m.size() >= 11) {
      measuring_ = itch::load_be48(m.data() + 5) >= o_.measure_from;
    }
    if (measuring_ && (done_.empty() || done_.back() != came)) {
      done_.push_back(came);
    }
    if (m.size() < 11) {  // too short to have a time, so it cannot start a book either
      unreadable(sequence);
      return;
    }
    if (!book_) {
      build(itch::load_be48(m.data() + 5));
    }
    if (itch::decode(m.data(), m.size(), *book_) == itch::DecodeStatus::ok) {
      ++messages_;
    } else {
      unreadable(sequence);
    }
  }
  void lost(std::uint64_t first, std::uint64_t n) {
    if (!wrong_ && o_.pictures.empty()) {
      right_ = book_->snapshots().size();  // the checksums after these are of a wrong book
    }
    wrong_ = true;
    lost_to_ = first + n;
    std::fprintf(stderr, "itch-live: messages %llu to %llu are lost, the book is wrong from here on\n",
                 static_cast<ull>(first), static_cast<ull>(first + n - 1));
  }
  void request(std::uint64_t first, std::uint16_t n) { lines_.ask(arbiter_->session(), first, n); }

  void packet(const Packet& p) {
    ++heard_[p.line];
    if (p.line < 2 && heard_[p.line] == 10'000 && heard_[1 - p.line] == 0) {
      std::fprintf(stderr, "itch-live: line %c is silent. Every packet that the other one loses is a hole now\n",
                   p.line == 0 ? 'B' : 'A');
    }
    if (picture_) {
      aside_.push_back({p.at, p.line, {p.data.begin(), p.data.begin() + p.size}});
      return;
    }
    arbiter_->packet(p.line, {p.data.data(), p.size}, p.at);
    if (!company_.look(arbiter_->stats())) {
      give_up("the lines carry another session");
    }
    if (!done_.empty()) {  // it brought something new
      const std::uint64_t now = now_ns();
      waited_.record(p.asked > p.at ? p.asked - p.at : 0);
      fetched_.record(p.got - std::max(p.asked, std::min(p.at, p.got)));
      worked_.record(now - p.got);
    }
    applied();
  }
  // Between two packets. `level` = there is no older packet waiting for us.
  void tick(bool level) {
    if (picture_) {
      look_at_picture();
      return;
    }
    if (image_ && !book_ && arbiter_->seen() != 0 && arbiter_->seen() < image_->picture().next() &&
        now_ns() - image_at_ > 1'000'000'000U) {
      // The lines have been behind the picture for a second, so its number is not one of this feed. Everything would be
      // dropped as old, for ever, and the book would look fine.
      picture_ = std::move(image_);
      picture_->refuse("its number is ahead of the lines");
      before_.add(arbiter_->stats());
      arbiter_.reset();
      return;
    }
    if (level && arbiter_->deadline() != Arbiter<Live>::kNever) {
      arbiter_->poll(now_ns());
      applied();
    }
    if (wrong_ && !o_.pictures.empty()) {
      // Everything up to the loss was right, so its checksums stay.
      if (book_) {
        checkpoints_.insert(checkpoints_.end(), book_->snapshots().begin(), book_->snapshots().end());
        count_misfits();
      }
      book_.reset();
      arbiter_->each_waiting([this](std::uint64_t s, Bytes m, std::uint64_t came) { keep(s, m, came); });
      before_.add(arbiter_->stats());
      arbiter_.reset();
      ++again_;
      fetch();
    }
  }
  [[nodiscard]] bool finished() const { return arbiter_ && arbiter_->finished(); }
  // Finished, or nothing more can come of it.
  [[nodiscard]] bool over() const { return given_up_ || finished(); }
  // Is there something to do soon, even if no packet comes?
  [[nodiscard]] bool busy() const { return picture_ || arbiter_->deadline() != Arbiter<Live>::kNever; }

  int report() {
    if (!book_ && image_ && finished()) {  // the session ended before anything new came
      build(UINT64_MAX);
    }
    if (book_) {
      book_->finish();
      const auto& all = book_->snapshots();
      const std::size_t good = wrong_ ? right_ : all.size();
      checkpoints_.insert(checkpoints_.end(), all.begin(), all.begin() + static_cast<std::ptrdiff_t>(good));
      if (!wrong_) {
        count_misfits();
      }
    }
    std::printf("messages\t%llu\n", static_cast<ull>(messages_));
    if (book_) {
      std::printf("end_live_orders\t%llu\n", static_cast<ull>(book_->book().live_orders()));
      std::printf("end_levels\t%llu\n", static_cast<ull>(book_->book().level_count()));
    }
    for (const auto& s : checkpoints_) {
      const std::uint64_t t = s.at_ns / 1'000'000'000U;
      std::printf("snap\t%02llu:%02llu:%02llu\t%llu\t%llu\t%llu\n", static_cast<ull>(t / 3600),
                  static_cast<ull>(t / 60 % 60), static_cast<ull>(t % 60), static_cast<ull>(s.checksum),
                  static_cast<ull>(s.live_orders), static_cast<ull>(s.levels));
    }
    ArbiterStats s = before_;
    if (arbiter_) {
      s.add(arbiter_->stats());
    }
    std::fprintf(stderr,
                 "itch-live: %llu packets, %llu messages. First by line A %llu, by B %llu, by a repeat %llu\n"
                 "  holes %llu, requests %llu, messages held behind a hole %llu, lost %llu, malformed packets %llu\n",
                 static_cast<ull>(s.packets), static_cast<ull>(s.delivered), static_cast<ull>(s.first_by[0]),
                 static_cast<ull>(s.first_by[1]), static_cast<ull>(s.first_by[2]), static_cast<ull>(s.holes),
                 static_cast<ull>(s.requests), static_cast<ull>(s.held), static_cast<ull>(s.lost),
                 static_cast<ull>(s.malformed));
    std::fprintf(stderr, "  kernel to book, us, %llu packets: p50 %.1f  p90 %.1f  p99 %.1f  p99.9 %.1f  max %.1f\n",
                 static_cast<ull>(latency_.count()), us(0.5), us(0.9), us(0.99), us(0.999),
                 static_cast<double>(latency_.max()) / 1e3);
    const auto part = [](const char* what, const bench::Histogram& h) {
      const auto q = [&](double x) { return static_cast<double>(h.quantile(x)) / 1e3; };
      std::fprintf(stderr, "    %-42s p50 %.2f  p90 %.2f  p99 %.2f  p99.9 %.2f  max %.1f\n", what, q(0.5), q(0.9),
                   q(0.99), q(0.999), static_cast<double>(h.max()) / 1e3);
    };
    part("of that, before we asked for it", waited_);
    part("the call that fetches it", fetched_);
    part(o_.threads == 1 ? "arbiter and book" : "the ring, arbiter and book", worked_);
    if (again_ > 0) {
      std::fprintf(stderr, "  built the book again %llu times after a loss\n", static_cast<ull>(again_));
    }
    if (unreadable_ > 0) {
      std::fprintf(stderr, "  %llu messages are none that ITCH knows, the first is number %llu\n",
                   static_cast<ull>(unreadable_), static_cast<ull>(first_unreadable_));
    }
    if (misfits_ > 0) {
      std::fprintf(stderr,
                   "  %llu messages do not fit the book, like the end of an order that never came. The book is wrong\n",
                   static_cast<ull>(misfits_));
    }
    if (wrong_ || given_up_ || misfits_ > 0) {
      return 3;
    }
    return unreadable_ == 0 && finished() ? 0 : 2;
  }

 private:
  // The checksums from before stay and are reported.
  void give_up(const char* why) {
    given_up_ = true;
    std::fprintf(stderr, "itch-live: %s, giving up\n", why);
  }

  void unreadable(std::uint64_t sequence) { first_unreadable_ = unreadable_++ == 0 ? sequence : first_unreadable_; }
  // On a right day every message fits: nothing is executed, withdrawn or replaced that is not there. NASDAQ's days have
  // none of these. If a picture and the lines do not belong together, there are many at once.
  void count_misfits() {
    const book::BookStats& s = book_->book().stats();
    misfits_ += s.orphans() + s.duplicate_add + s.duplicate_replace + s.bad_side + s.over_execute + s.over_cancel +
                s.locate_mismatch;
  }

  struct Aside {
    std::uint64_t at;
    std::uint32_t line;
    std::vector<std::uint8_t> data;
  };

  // One message that has come already, as a packet of its own.
  void keep(std::uint64_t sequence, Bytes m, std::uint64_t came) {
    Writer w(arbiter_->session(), sequence);
    w.add(m);
    const Bytes p = w.finish();
    aside_.push_back({came, 0, {p.begin(), p.end()}});
  }

  // ---- a picture of the day ----------------------------------------------------------------
  void fetch() {
    asked_at_ = now_ns();
    again_at_ = 0;
    picture_ = std::make_unique<PictureClient>(address(o_.pictures));
  }
  void look_at_picture() {
    switch (picture_->read()) {
      case PictureClient::State::coming: return;
      case PictureClient::State::failed:
        if (again_at_ == 0) {
          std::fprintf(stderr, "itch-live: no picture: %s\n", picture_->picture().why().c_str());
          if (++failures_ == 5) {
            give_up("five times without a picture");
          }
          again_at_ = now_ns() + (25'000'000U << failures_);  // 50 ms, and twice as long every time
        } else if (now_ns() >= again_at_) {
          fetch();
        }
        return;
      case PictureClient::State::complete:
        if (picture_->picture().next() < lost_to_) {  // it would lead to the same hole again
          picture_->refuse("it is older than the loss");
          return;
        }
        break;
    }
    failures_ = 0;
    image_ = std::move(picture_);
    const std::size_t image_bytes = image_->picture().bytes();
    wrong_ = false;
    const std::uint64_t came = image_at_ = now_ns();
    ArbiterOptions a = o_.arbiter;
    a.first = image_->picture().next();
    a.session = image_->picture().session();
    arbiter_.emplace(*this, a);
    const std::size_t waiting = aside_.size();
    for (const Aside& p : aside_) {
      arbiter_->packet(p.line, p.data, p.at);
    }
    aside_ = {};
    done_.clear();  // these packets waited for the picture and say nothing about the book's speed
    std::fprintf(
        stderr,
        "itch-live: a picture up to message %llu, %.1f MB in %.0f ms. %zu packets had waited, and are in the book "
        "after %.0f ms\n",
        static_cast<ull>(a.first - 1), static_cast<double>(image_bytes) / 1e6,
        static_cast<double>(came - asked_at_) / 1e6, waiting, static_cast<double>(now_ns() - asked_at_) / 1e6);
  }
  // Put the picture into a new book. This waits for the first live message, because only its time says which checksums
  // of the day this book can still give: a picture has no time of its own.
  void build(std::uint64_t first_time) {
    book_ = std::make_unique<Book>(checkpoints(first_time));
    if (image_) {
      image_->picture().each([&](Bytes m) {
        if (itch::decode(m.data(), m.size(), *book_) != itch::DecodeStatus::ok) {
          ++unreadable_;
        }
      });
      image_.reset();
    }
  }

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
  [[nodiscard]] book::BuilderOptions checkpoints(std::uint64_t from) const {
    book::BuilderOptions o;
    constexpr std::uint64_t kMin = 60'000'000'000U;
    for (std::uint64_t t = 210 * kMin; t <= 1230 * kMin; t += o_.every_min * kMin) {
      if (t >= from) {
        o.snapshot_times_ns.push_back(t);
      }
    }
    return o;
  }
  [[nodiscard]] double us(double q) const { return static_cast<double>(latency_.quantile(q)) / 1e3; }

  const Options& o_;
  Lines& lines_;
  std::unique_ptr<Book> book_;              // none between a picture and the first message after it
  std::optional<Arbiter<Live>> arbiter_;    // none while a picture is coming
  std::unique_ptr<PictureClient> picture_;  // is coming
  std::unique_ptr<PictureClient> image_;    // is here and not in a book yet
  std::vector<Aside> aside_;
  std::vector<book::Snapshot> checkpoints_;
  ArbiterStats before_;
  bool measuring_ = false;
  bench::Histogram latency_;
  bench::Histogram waited_;
  bench::Histogram fetched_;
  bench::Histogram worked_;
  std::vector<std::uint64_t> done_;  // when the packets came whose messages are in the book now
  std::uint64_t messages_ = 0;
  std::uint64_t unreadable_ = 0;
  std::uint64_t first_unreadable_ = 0;
  std::uint64_t misfits_ = 0;
  std::uint64_t heard_[3]{};  // packets by line
  std::size_t right_ = 0;     // checksums before the first loss, if there are no pictures
  std::uint64_t asked_at_ = 0;
  std::uint64_t again_at_ = 0;  // when to ask for a picture again, 0 = none has failed
  std::uint64_t again_ = 0;
  std::uint64_t image_at_ = 0;  // when the last picture was complete
  std::uint64_t lost_to_ = 0;   // the last loss ends before this number
  Company company_;
  int failures_ = 0;
  bool wrong_ = false;     // messages are missing in the book
  bool given_up_ = false;  // and nothing can be done about it
};

int one_thread(const Options& o) {
  hurry();
  Lines lines(o.a, o.b, o.repeats);
  auto live = std::make_unique<Live>(o, lines);
  auto p = std::make_unique<Packet>();
  std::fprintf(stderr, "itch-live: listening, receive buffer %d kB\n", lines.buffer() / 1024);
  Patience patience(o.quiet);
  while (!live->over()) {
    bool level = true;
    if (lines.next(*p)) {
      live->packet(*p);
      level = !behind(*p);
      patience.busy();
    } else if (!patience.idle(lines, !live->busy())) {
      std::fprintf(stderr, "itch-live: the feed is silent\n");
      break;
    }
    live->tick(level);
  }
  return live->report();
}

// One thread empties the sockets into a ring. The kernel's buffer is small, and a slow moment of the book then costs
// room in the ring and no packets.
int two_threads(const Options& o) {
  hurry();
  Lines lines(o.a, o.b, o.repeats);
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
  while (!live->over()) {
    bool level = true;
    if (ring.try_read(b)) {
      live->packet(*reinterpret_cast<const Packet*>(b.data));
      level = !behind(*reinterpret_cast<const Packet*>(b.data));
      ring.release_read();
    } else if (silent.load(std::memory_order_acquire) && !ring.try_read(b)) {
      std::fprintf(stderr, "itch-live: the feed is silent\n");
      break;
    }
    live->tick(level);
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
    } else if (k == "--pictures") {
      o.pictures = v;
    } else if (k == "--threads") {
      o.threads = static_cast<unsigned>(std::stoul(v));
    } else if (k == "--quiet") {
      o.quiet = std::stod(v);
    } else if (k == "--measure-from") {
      o.measure_from = clock_time(v);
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
