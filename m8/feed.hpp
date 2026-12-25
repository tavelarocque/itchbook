#pragma once
// What M8's and M9's programs share: compressed tables, and the step from ITCH
// messages to a recorder such as m8::Ghosts.

#include <zlib.h>

#include <algorithm>
#include <charconv>
#include <cstdint>
#include <cstdio>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

#include "itchbook/itch/stream.hpp"

namespace itchbook::m8 {

class Table {
 public:
  Table(const std::string& path, std::string_view header) : f_(gzopen(path.c_str(), "wb1")), text_(header) {
    if (f_ == nullptr) {
      throw std::runtime_error("cannot write " + path);
    }
  }
  Table(const Table&) = delete;
  Table& operator=(const Table&) = delete;
  Table(Table&& o) noexcept : f_(std::exchange(o.f_, nullptr)), text_(std::move(o.text_)), fresh_(o.fresh_) {}
  Table& operator=(Table&&) = delete;
  ~Table() {
    if (f_ != nullptr) {
      gzclose(f_);
    }
  }
  Table& operator<<(std::uint64_t v) {
    char b[24];
    return *this << std::string_view(b, static_cast<std::size_t>(std::to_chars(b, b + sizeof b, v).ptr - b));
  }
  Table& real(double v) {
    char b[40];
    return *this << std::string_view(b, static_cast<std::size_t>(std::snprintf(b, sizeof b, "%.17g", v)));
  }
  Table& operator<<(std::string_view v) {
    if (!fresh_) {
      text_ += '\t';
    }
    fresh_ = false;
    text_ += v;
    return *this;
  }
  Table& operator<<(const char* v) { return *this << std::string_view(v); }
  void end() {
    text_ += '\n';
    fresh_ = true;
    if (text_.size() > (1U << 20U)) {
      flush();
    }
  }
  void close() {
    flush();
    if (gzclose(std::exchange(f_, nullptr)) != Z_OK) {
      throw std::runtime_error("cannot finish a table");
    }
  }

 private:
  void flush() {
    if (!text_.empty() && gzwrite(f_, text_.data(), static_cast<unsigned>(text_.size())) == 0) {
      throw std::runtime_error("cannot write a table");
    }
    text_.clear();
  }
  gzFile f_;
  std::string text_;
  bool fresh_ = true;  // at the start of a row
};

template <class Recorder>
struct Feed : itch::NullHandler {
  using NullHandler::on;
  Recorder to;
  std::vector<std::string> wanted;
  std::string names = "locate\tsymbol\tcategory\n";

  template <class Options>
  explicit Feed(Options o) : to(o), wanted(std::move(o.symbols)) {}

  void on(const itch::StockDirectory& m) {
    std::string_view s = m.stock();
    while (!s.empty() && s.back() == ' ') {
      s.remove_suffix(1);
    }
    to.directory(m.stock_locate(), s);
    if (std::find(wanted.begin(), wanted.end(), s) != wanted.end()) {
      names += std::to_string(m.stock_locate()) + "\t" + std::string(s) + "\t" + m.market_category() + "\n";
    }
  }
  void on(const itch::StockTradingAction& m) {
    to.trading_state(m.timestamp(), m.stock_locate(), m.trading_state() == 'T');
  }
  void on(const itch::AddOrder& m) {
    to.add(m.timestamp(), m.stock_locate(), m.order_ref(), m.side(), m.shares(), m.price());
  }
  void on(const itch::AddOrderMpid& m) {
    to.add(m.timestamp(), m.stock_locate(), m.order_ref(), m.side(), m.shares(), m.price());
  }
  void on(const itch::OrderExecuted& m) {
    to.execute(m.timestamp(), m.stock_locate(), m.order_ref(), m.executed_shares());
  }
  void on(const itch::OrderExecutedWithPrice& m) {
    to.execute_with_price(m.timestamp(), m.stock_locate(), m.order_ref(), m.executed_shares());
  }
  void on(const itch::OrderCancel& m) {
    to.cancel(m.timestamp(), m.stock_locate(), m.order_ref(), m.cancelled_shares());
  }
  void on(const itch::OrderDelete& m) { to.remove(m.timestamp(), m.stock_locate(), m.order_ref()); }
  void on(const itch::OrderReplace& m) {
    to.replace(m.timestamp(), m.stock_locate(), m.original_order_ref(), m.new_order_ref(), m.shares(), m.price());
  }
  void on(const itch::Trade& m) { to.hidden(m.timestamp(), m.stock_locate(), m.shares(), m.price()); }
};

}  // namespace itchbook::m8
