#pragma once
// The picture of the day over TCP, the way GLIMPSE sends it: ITCH messages in
// SoupBinTCP packets (version 3.00), and at the end a message 'G' with the
// number of the first live message that is not in the picture.
//
// A packet is a length of two bytes, which counts the type and what follows, a
// letter for the type, and the content. The client logs in ('L': name,
// password, session, first number wanted), the server accepts ('A': session,
// next number) or refuses ('J'), and then sends messages ('S'), one to a
// packet. 'H' and 'R' are heartbeats, 'Z' is the end. Numbers are written in
// digits, with spaces on the left.

#include <netinet/tcp.h>
#include <poll.h>
#include <sys/socket.h>
#include <unistd.h>

#include <algorithm>
#include <cerrno>
#include <csignal>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <optional>
#include <string>
#include <vector>

#include "day_state.hpp"
#include "mold.hpp"
#include "udp.hpp"

namespace itchbook::m13 {

inline constexpr std::size_t kLogin = 49;       // bytes of a login, the length included
inline constexpr std::size_t kPictureEnd = 21;  // 'G' and twenty digits

inline void put_number(std::uint8_t* p, std::uint64_t v) {
  char text[21];
  std::snprintf(text, sizeof text, "%20llu", static_cast<unsigned long long>(v));
  std::memcpy(p, text, 20);
}
[[nodiscard]] inline std::optional<std::uint64_t> get_number(Bytes digits) {
  std::uint64_t v = 0;
  bool any = false;
  for (const std::uint8_t c : digits) {
    if (c == ' ' && !any) {
      continue;
    }
    if (c < '0' || c > '9') {
      return std::nullopt;
    }
    if (v > (UINT64_MAX - (c - '0')) / 10) {
      return std::nullopt;  // twenty digits can say more than fits
    }
    v = v * 10 + (c - '0');
    any = true;
  }
  return any ? std::optional(v) : std::nullopt;
}

class Tcp {
 public:
  explicit Tcp(int fd) : fd_(fd) {
    if (fd_ < 0) {
      throw failed("socket");
    }
  }
  ~Tcp() { close(); }
  void close() {
    if (fd_ >= 0) {
      ::close(fd_);
      fd_ = -1;
    }
  }
  Tcp(Tcp&& o) noexcept : fd_(o.fd_) { o.fd_ = -1; }
  Tcp(const Tcp&) = delete;
  Tcp& operator=(const Tcp&) = delete;
  Tcp& operator=(Tcp&&) = delete;
  [[nodiscard]] int fd() const noexcept { return fd_; }

 private:
  int fd_;
};

// The server's side of one connection. It runs in a process of its own (see itch_send.cpp) and may wait.
class PictureServer {
 public:
  PictureServer(int fd, const Session& session) : fd_(fd), session_(session) {}

  // Returns false if the client does not say what it has to, or goes away.
  bool serve(const DayState& state, std::uint64_t next) {
    std::uint8_t login[kLogin];
    for (std::size_t have = 0; have < sizeof login;) {
      const ssize_t n = ::read(fd_, login + have, sizeof login - have);
      if (n <= 0) {
        return false;
      }
      have += static_cast<std::size_t>(n);
    }
    // The session has to be ours or left open, and a picture can only be read from its first message on.
    const Bytes wanted{login + 19, 10};
    const bool ours = std::memcmp(wanted.data(), session_.data(), 10) == 0 ||
                      std::all_of(wanted.begin(), wanted.end(), [](std::uint8_t c) { return c == ' '; });
    if (get16(login) != kLogin - 2 || login[2] != 'L' || !ours || get_number({login + 29, 20}) != 1) {
      packet('J', Bytes{reinterpret_cast<const std::uint8_t*>("S"), 1});
      flush();
      return false;
    }
    std::uint8_t accepted[30];
    std::memcpy(accepted, session_.data(), 10);
    put_number(accepted + 10, 1);
    packet('A', accepted);
    state.write([&](Bytes m) { packet('S', m); });
    std::uint8_t end[kPictureEnd] = {'G'};
    put_number(end + 1, next);
    packet('S', end);
    packet('Z', {});
    flush();
    // Wait until the client has hung up. If we did it first, with a heartbeat of the client still unread, the system
    // would reset the connection and throw away what is on its way.
    ::shutdown(fd_, SHUT_WR);
    while (::read(fd_, login, sizeof login) > 0) {
    }
    return good_;
  }

 private:
  void packet(char type, Bytes content) {
    const std::size_t at = out_.size();
    out_.resize(at + 3 + content.size());
    put16(out_.data() + at, static_cast<std::uint16_t>(1 + content.size()));
    out_[at + 2] = static_cast<std::uint8_t>(type);
    if (!content.empty()) {
      std::memcpy(out_.data() + at + 3, content.data(), content.size());
    }
    if (out_.size() > 1U << 18U) {
      flush();
    }
  }
  void flush() {
    for (std::size_t at = 0; good_ && at < out_.size();) {
      const ssize_t n = ::write(fd_, out_.data() + at, out_.size() - at);
      if (n < 0 && errno == EINTR) {
        continue;
      }
      good_ = n > 0;
      at += n > 0 ? static_cast<std::size_t>(n) : 0;
    }
    out_.clear();
  }
  int fd_;
  Session session_;
  std::vector<std::uint8_t> out_;
  bool good_ = true;
};

// Where clients of the picture come in. The caller asks now and then whether somebody is there, and says how the day
// stands.
//
// Writing out a million orders takes a while, and the picture must not change meanwhile. So a copy of the process does
// it: fork() gives it the memory as it is now, and the system copies a page only when one of the two writes to it. The
// copy has the calling thread alone and none of the others. It closes every other file and socket, so that it does not
// keep their addresses busy after the original is gone, and it leaves with _exit(), so that nothing is cleaned up
// twice.
class PictureDoor {
 public:
  explicit PictureDoor(const sockaddr_in& at) : tcp_(::socket(AF_INET, SOCK_STREAM, 0)) {
    const int on = 1;
    setsockopt(tcp_.fd(), SOL_SOCKET, SO_REUSEADDR, &on, sizeof on);
    if (::bind(tcp_.fd(), reinterpret_cast<const sockaddr*>(&at), sizeof at) != 0 || ::listen(tcp_.fd(), 8) != 0) {
      throw failed("the address for pictures");
    }
    fcntl(tcp_.fd(), F_SETFL, fcntl(tcp_.fd(), F_GETFL) | O_NONBLOCK);
    std::signal(SIGCHLD, SIG_IGN);  // nobody has to wait for the processes that serve pictures
  }

  // Serves one client, if there is one, and returns for how many nanoseconds the caller stood still.
  std::optional<std::uint64_t> look(const DayState& state, std::uint64_t next, const Session& session) {
    const int fd = ::accept(tcp_.fd(), nullptr, nullptr);
    if (fd < 0) {
      return std::nullopt;
    }
    const std::uint64_t before = now_ns();
    const pid_t child = ::fork();
    if (child == 0) {
      for (int other = 3; other < 256; ++other) {
        if (other != fd) {
          ::close(other);
        }
      }
      fcntl(fd, F_SETFL, fcntl(fd, F_GETFL) & ~O_NONBLOCK);
      const timeval patience{5, 0};
      setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &patience, sizeof patience);
      setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &patience, sizeof patience);  // a client may stop reading, too
      std::signal(SIGPIPE, SIG_IGN);
      const bool good = PictureServer(fd, session).serve(state, next);
      ::_exit(good ? 0 : 1);
    }
    ::close(fd);
    if (child < 0) {
      throw failed("fork");
    }
    return now_ns() - before;
  }

 private:
  Tcp tcp_;
};

// Reads what a server sends, in whatever pieces it comes. It has no socket, so a test or a fuzzer can feed it anything.
class PictureReader {
 public:
  enum class State : std::uint8_t { coming, complete, failed };

  State take(Bytes part) {
    if (state_ != State::coming) {
      return state_;
    }
    in_.insert(in_.end(), part.begin(), part.end());
    // Every complete packet that has come.
    while (state_ == State::coming && in_.size() - at_ >= 3 && in_.size() - at_ >= 2U + get16(in_.data() + at_)) {
      const std::size_t size = get16(in_.data() + at_);
      if (size == 0) {
        return fail("a packet without a type");
      }
      packet(static_cast<char>(in_[at_ + 2]), at_ + 3, size - 1);
      at_ += 2 + size;
    }
    return state_;
  }
  State fail(const char* why) {
    state_ = State::failed;
    why_ = why;
    return state_;
  }
  [[nodiscard]] State state() const noexcept { return state_; }
  [[nodiscard]] const std::string& why() const noexcept { return why_; }
  // The number of the first live message that is not in the picture, and the session it belongs to.
  [[nodiscard]] std::uint64_t next() const noexcept { return next_; }
  [[nodiscard]] const Session& session() const noexcept { return session_; }
  [[nodiscard]] std::size_t messages() const noexcept { return messages_.size(); }
  [[nodiscard]] std::size_t bytes() const noexcept { return in_.size(); }
  template <class Out>
  void each(Out&& out) const {
    for (const auto& [at, size] : messages_) {
      out(Bytes{in_.data() + at, size});
    }
  }

 private:
  void packet(char type, std::size_t at, std::size_t size) {
    const Bytes content{in_.data() + at, size};
    if (type == 'J') {
      fail("the login was refused");
    } else if (type == 'A') {
      accepted_ = size == 30;
      if (accepted_) {
        std::memcpy(session_.data(), content.data(), session_.size());
      }
    } else if (type == 'Z') {
      fail("the picture has no end");
    } else if (type == 'S' && !accepted_) {
      fail("data before the login was accepted");
    } else if (type == 'S' && !content.empty() && content[0] == 'G') {
      const auto n = size == kPictureEnd ? get_number(content.subspan(1)) : std::nullopt;
      if (!n || *n == 0) {
        fail("the end of the picture has no number");
        return;
      }
      next_ = *n;
      state_ = State::complete;
    } else if (type == 'S') {
      messages_.emplace_back(at, size);
    }  // heartbeats and remarks do not matter
  }

  State state_ = State::coming;
  bool accepted_ = false;
  std::string why_;
  std::uint64_t next_ = 0;
  Session session_{};
  std::vector<std::uint8_t> in_;  // everything that came
  std::size_t at_ = 0;            // up to here it has been read
  std::vector<std::pair<std::size_t, std::size_t>> messages_;
};

// The client's side. It never waits, not even for the connection: read() does what can be done now, and in between the
// caller looks after the live lines. A server that says nothing for `patience` counts as gone.
class PictureClient {
 public:
  using State = PictureReader::State;

  explicit PictureClient(const sockaddr_in& server, std::uint64_t patience = 2'000'000'000U)
      : tcp_(::socket(AF_INET, SOCK_STREAM, 0)), patience_(patience), heard_(now_ns()) {
    std::signal(SIGPIPE, SIG_IGN);  // a server that hangs up is no reason to die
    fcntl(tcp_.fd(), F_SETFL, fcntl(tcp_.fd(), F_GETFL) | O_NONBLOCK);
    if (::connect(tcp_.fd(), reinterpret_cast<const sockaddr*>(&server), sizeof server) != 0 && errno != EINPROGRESS) {
      reader_.fail("nobody answers");
    }
  }

  State read() {
    if (reader_.state() != State::coming) {
      return reader_.state();
    }
    if (!logged_in_) {
      return log_in();
    }
    if (now_ns() - said_ > 1'000'000'000U) {  // SoupBinTCP wants to hear from us once a second
      const std::uint8_t heartbeat[3] = {0, 1, 'R'};
      static_cast<void>(!::write(tcp_.fd(), heartbeat, sizeof heartbeat));
      said_ = now_ns();
    }
    const ssize_t n = ::recv(tcp_.fd(), part_.data(), part_.size(), 0);
    if (n > 0) {
      heard_ = now_ns();
      const State now = reader_.take({part_.data(), static_cast<std::size_t>(n)});
      if (now != State::coming) {
        tcp_.close();
      }
      return now;
    }
    if (n == 0) {
      return reader_.fail("the connection ended too early");
    }
    if (errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR) {
      return reader_.fail("the connection broke");
    }
    return silent();
  }
  // The picture is whole and still of no use. From now on it counts as failed.
  void refuse(const char* why) { reader_.fail(why); }
  [[nodiscard]] const PictureReader& picture() const noexcept { return reader_; }

 private:
  State silent() { return now_ns() - heard_ > patience_ ? reader_.fail("the server is silent") : State::coming; }
  State log_in() {
    pollfd p{tcp_.fd(), POLLOUT, 0};
    if (::poll(&p, 1, 0) <= 0) {
      return silent();
    }
    int error = 0;
    socklen_t size = sizeof error;
    if (::getsockopt(tcp_.fd(), SOL_SOCKET, SO_ERROR, &error, &size) != 0 || error != 0) {
      return reader_.fail("nobody answers");
    }
    std::uint8_t login[kLogin];
    std::memset(login, ' ', sizeof login);
    put16(login, kLogin - 2);
    login[2] = 'L';
    put_number(login + 29, 1);
    if (::write(tcp_.fd(), login, sizeof login) != static_cast<ssize_t>(sizeof login)) {
      return reader_.fail("the login could not be sent");
    }
    logged_in_ = true;
    heard_ = said_ = now_ns();
    return State::coming;
  }

  Tcp tcp_;
  std::uint64_t patience_;
  std::uint64_t heard_;     // when the server last did something
  std::uint64_t said_ = 0;  // when we did
  bool logged_in_ = false;
  PictureReader reader_;
  std::vector<std::uint8_t> part_ = std::vector<std::uint8_t>(1U << 18U);
};

}  // namespace itchbook::m13
