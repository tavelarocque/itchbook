#pragma once
// UDP sockets for itch-send and itch-live. An address is "127.0.0.1:26400" or
// a multicast group like "239.1.1.1:26400", which is how the real feed comes.
// Everything stays on this machine: groups are joined and sent on the loopback
// interface only.

#include <arpa/inet.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <poll.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <sys/uio.h>
#include <unistd.h>

#include <cerrno>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <ctime>
#include <span>
#include <stdexcept>
#include <string>
#include <thread>

#if defined(__APPLE__)
#include <mach/mach_time.h>
#include <pthread/qos.h>
#endif

#include "mold.hpp"

namespace itchbook::m13 {

// Nanoseconds on the clock that the kernel stamps packets with.
[[nodiscard]] inline std::uint64_t now_ns() noexcept {
#if defined(__APPLE__)
  return clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
#else
  timespec t{};
  clock_gettime(CLOCK_REALTIME, &t);
  return static_cast<std::uint64_t>(t.tv_sec) * 1'000'000'000U + static_cast<std::uint64_t>(t.tv_nsec);
#endif
}

// Ask the system to run this thread at once when it has work. It is a request, and no more than that.
inline void hurry() noexcept {
#if defined(__APPLE__)
  pthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0);
#endif
}

[[nodiscard]] inline std::runtime_error failed(const std::string& what) {
  return std::runtime_error(what + ": " + std::strerror(errno));
}

// 09:30:00 in nanoseconds since midnight, as the messages have it.
[[nodiscard]] inline std::uint64_t clock_time(const std::string& s) {
  unsigned h = 0;
  unsigned m = 0;
  unsigned x = 0;
  if (std::sscanf(s.c_str(), "%u:%u:%u", &h, &m, &x) != 3) {
    throw std::runtime_error("not a time: " + s);
  }
  return (std::uint64_t{h} * 3600 + std::uint64_t{m} * 60 + x) * 1'000'000'000U;
}

[[nodiscard]] inline sockaddr_in address(const std::string& text) {
  const std::size_t colon = text.rfind(':');
  sockaddr_in a{};
  a.sin_family = AF_INET;
  if (colon == std::string::npos || inet_pton(AF_INET, text.substr(0, colon).c_str(), &a.sin_addr) != 1) {
    throw std::runtime_error("not an address: " + text);
  }
  a.sin_port = htons(static_cast<std::uint16_t>(std::stoul(text.substr(colon + 1))));
  return a;
}
[[nodiscard]] inline bool is_group(const sockaddr_in& a) noexcept { return (ntohl(a.sin_addr.s_addr) >> 28U) == 0xEU; }

class Udp {
 public:
  // A socket that listens on `a`, or on any free port if `a` is null.
  explicit Udp(const sockaddr_in* a, int receive_buffer = 8 << 20) : fd_(::socket(AF_INET, SOCK_DGRAM, 0)) {
    if (fd_ < 0) {
      throw failed("socket");
    }
    const int on = 1;
    // Ask for less until the system agrees.
    for (int n = receive_buffer; n > 1 << 16 && setsockopt(fd_, SOL_SOCKET, SO_RCVBUF, &n, sizeof n) != 0; n /= 2) {
    }
#if defined(__APPLE__)
    setsockopt(fd_, SOL_SOCKET, SO_TIMESTAMP_MONOTONIC, &on, sizeof on);
#else
    setsockopt(fd_, SOL_SOCKET, SO_TIMESTAMPNS, &on, sizeof on);
#endif
    in_addr loop{};
    loop.s_addr = htonl(INADDR_LOOPBACK);
    setsockopt(fd_, IPPROTO_IP, IP_MULTICAST_IF, &loop, sizeof loop);
    if (a != nullptr) {
      setsockopt(fd_, SOL_SOCKET, SO_REUSEADDR, &on, sizeof on);
      if (::bind(fd_, reinterpret_cast<const sockaddr*>(a), sizeof *a) != 0) {
        throw failed("bind");
      }
      if (is_group(*a)) {
        const ip_mreq m{a->sin_addr, loop};
        if (setsockopt(fd_, IPPROTO_IP, IP_ADD_MEMBERSHIP, &m, sizeof m) != 0) {
          throw failed("join");
        }
      }
    }
    fcntl(fd_, F_SETFL, fcntl(fd_, F_GETFL) | O_NONBLOCK);
  }
  ~Udp() { ::close(fd_); }
  Udp(const Udp&) = delete;
  Udp& operator=(const Udp&) = delete;
  Udp(Udp&&) = delete;
  Udp& operator=(Udp&&) = delete;

  [[nodiscard]] int fd() const noexcept { return fd_; }
  [[nodiscard]] int receive_buffer() const {
    int n = 0;
    socklen_t size = sizeof n;
    getsockopt(fd_, SOL_SOCKET, SO_RCVBUF, &n, &size);
    return n;
  }

  // Waits while the send buffer is full. A receiver that is gone is no error here.
  void send(Bytes p, const sockaddr_in& to) const {
    while (::sendto(fd_, p.data(), p.size(), 0, reinterpret_cast<const sockaddr*>(&to), sizeof to) < 0) {
      if (errno != ENOBUFS && errno != EAGAIN && errno != EINTR) {
        if (errno == ECONNREFUSED) {
          return;
        }
        throw failed("send");
      }
      std::this_thread::yield();
    }
  }

  // One packet, if there is one: its size, or 0. `at` is when the kernel got it, `from` who sent it.
  std::size_t receive(std::span<std::uint8_t> into, std::uint64_t& at, sockaddr_in* from = nullptr) const {
    alignas(cmsghdr) char control[128];
    iovec v{into.data(), into.size()};
    msghdr m{};
    m.msg_iov = &v;
    m.msg_iovlen = 1;
    m.msg_control = control;
    m.msg_controllen = sizeof control;
    if (from != nullptr) {
      m.msg_name = from;
      m.msg_namelen = sizeof *from;
    }
    const ssize_t n = ::recvmsg(fd_, &m, 0);
    if (n <= 0) {
      return 0;
    }
    at = 0;
    for (const cmsghdr* c = CMSG_FIRSTHDR(&m); c != nullptr; c = CMSG_NXTHDR(&m, const_cast<cmsghdr*>(c))) {
      if (c->cmsg_level != SOL_SOCKET) {
        continue;
      }
#if defined(__APPLE__)
      if (c->cmsg_type == SCM_TIMESTAMP_MONOTONIC) {
        std::uint64_t ticks = 0;
        std::memcpy(&ticks, CMSG_DATA(c), sizeof ticks);
        static const mach_timebase_info_data_t base = [] {
          mach_timebase_info_data_t b{};
          mach_timebase_info(&b);
          return b;
        }();
        at = ticks * base.numer / base.denom;
      }
#else
      if (c->cmsg_type == SCM_TIMESTAMPNS) {
        timespec t{};
        std::memcpy(&t, CMSG_DATA(c), sizeof t);
        at = static_cast<std::uint64_t>(t.tv_sec) * 1'000'000'000U + static_cast<std::uint64_t>(t.tv_nsec);
      }
#endif
    }
    if (at == 0) {
      at = now_ns();
    }
    return static_cast<std::size_t>(n);
  }

 private:
  int fd_;
};

}  // namespace itchbook::m13
