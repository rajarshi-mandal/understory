#include "npz.hpp"

#include <zlib.h>

#include <algorithm>
#include <cstring>
#include <limits>
#include <stdexcept>
#include <string_view>
#include <utility>

namespace understory::sim::detail {

namespace {

constexpr std::uint32_t kLocalHeader = 0x04034b50;
constexpr std::uint32_t kCentralHeader = 0x02014b50;
constexpr std::uint32_t kEndOfDirectory = 0x06054b50;
constexpr std::uint32_t kZip64EndOfDirectory = 0x06064b50;
constexpr std::uint32_t kZip64Locator = 0x07064b50;
constexpr std::uint16_t kZip64ExtraId = 0x0001;
constexpr std::uint32_t kOverflow32 = 0xFFFFFFFF;

[[noreturn]] void corrupt(const std::string& what) { throw std::invalid_argument("npz: " + what); }

class Reader {
 public:
  explicit Reader(std::span<const std::uint8_t> bytes) : bytes_(bytes) {}

  template <class T>
  T read(std::size_t offset) const {
    if (offset > bytes_.size() || bytes_.size() - offset < sizeof(T)) corrupt("truncated archive");
    T value = 0;
    for (std::size_t i = 0; i < sizeof(T); ++i) value |= static_cast<T>(static_cast<T>(bytes_[offset + i]) << (8 * i));
    return value;
  }

  std::span<const std::uint8_t> slice(std::uint64_t offset, std::uint64_t length) const {
    if (offset > bytes_.size() || bytes_.size() - offset < length) corrupt("entry outside the archive");
    return bytes_.subspan(static_cast<std::size_t>(offset), static_cast<std::size_t>(length));
  }

  std::size_t size() const { return bytes_.size(); }

 private:
  std::span<const std::uint8_t> bytes_;
};

struct Entry {
  std::string name;
  std::uint16_t method = 0;
  std::uint32_t crc = 0;
  std::uint64_t compressed = 0;
  std::uint64_t uncompressed = 0;
  std::uint64_t local_offset = 0;
};

struct Directory {
  std::uint64_t offset = 0;
  std::uint64_t entries = 0;
};

Directory find_directory(const Reader& r) {
  constexpr std::size_t kEndSize = 22;
  if (r.size() < kEndSize) corrupt("not a ZIP archive");
  const std::size_t lowest = r.size() > kEndSize + 0xFFFF ? r.size() - kEndSize - 0xFFFF : 0;
  for (std::size_t at = r.size() - kEndSize + 1; at-- > lowest;) {
    if (r.read<std::uint32_t>(at) != kEndOfDirectory) continue;
    Directory d{r.read<std::uint32_t>(at + 16), r.read<std::uint16_t>(at + 10)};
    if (at >= 20 && r.read<std::uint32_t>(at - 20) == kZip64Locator) {
      const std::uint64_t zip64_end = r.read<std::uint64_t>(at - 20 + 8);
      if (r.read<std::uint32_t>(static_cast<std::size_t>(zip64_end)) != kZip64EndOfDirectory) corrupt("bad ZIP64 record");
      d.entries = r.read<std::uint64_t>(static_cast<std::size_t>(zip64_end) + 32);
      d.offset = r.read<std::uint64_t>(static_cast<std::size_t>(zip64_end) + 48);
    }
    return d;
  }
  corrupt("no end-of-central-directory record");
}

std::vector<Entry> read_directory(const Reader& r) {
  const Directory dir = find_directory(r);
  std::vector<Entry> entries;
  std::size_t at = static_cast<std::size_t>(dir.offset);
  for (std::uint64_t i = 0; i < dir.entries; ++i) {
    if (r.read<std::uint32_t>(at) != kCentralHeader) corrupt("bad central directory");
    Entry e;
    e.method = r.read<std::uint16_t>(at + 10);
    e.crc = r.read<std::uint32_t>(at + 16);
    e.compressed = r.read<std::uint32_t>(at + 20);
    e.uncompressed = r.read<std::uint32_t>(at + 24);
    const std::uint16_t name_length = r.read<std::uint16_t>(at + 28);
    const std::uint16_t extra_length = r.read<std::uint16_t>(at + 30);
    const std::uint16_t comment_length = r.read<std::uint16_t>(at + 32);
    e.local_offset = r.read<std::uint32_t>(at + 42);
    const auto name = r.slice(at + 46, name_length);
    e.name.assign(name.begin(), name.end());

    std::size_t extra = at + 46 + name_length;
    const std::size_t extra_end = extra + extra_length;
    while (extra + 4 <= extra_end) {
      const std::uint16_t id = r.read<std::uint16_t>(extra);
      const std::uint16_t size = r.read<std::uint16_t>(extra + 2);
      if (id == kZip64ExtraId) {
        std::size_t field = extra + 4;
        if (e.uncompressed == kOverflow32) e.uncompressed = r.read<std::uint64_t>(std::exchange(field, field + 8));
        if (e.compressed == kOverflow32) e.compressed = r.read<std::uint64_t>(std::exchange(field, field + 8));
        if (e.local_offset == kOverflow32) e.local_offset = r.read<std::uint64_t>(std::exchange(field, field + 8));
      }
      extra += 4 + static_cast<std::size_t>(size);
    }
    entries.push_back(std::move(e));
    at = extra_end + comment_length;
  }
  return entries;
}

std::vector<std::uint8_t> extract(const Reader& r, const Entry& e) {
  const std::size_t local = static_cast<std::size_t>(e.local_offset);
  if (r.read<std::uint32_t>(local) != kLocalHeader) corrupt("bad local header for " + e.name);
  const std::uint64_t data_offset = e.local_offset + 30 + r.read<std::uint16_t>(local + 26) + r.read<std::uint16_t>(local + 28);
  const auto data = r.slice(data_offset, e.compressed);
  if (e.uncompressed > std::numeric_limits<std::uint32_t>::max()) corrupt(e.name + " is too large");

  std::vector<std::uint8_t> out(static_cast<std::size_t>(e.uncompressed));
  if (e.method == 0) {
    if (e.compressed != e.uncompressed) corrupt("stored entry " + e.name + " has inconsistent sizes");
    std::copy(data.begin(), data.end(), out.begin());
  } else if (e.method == 8) {
    z_stream stream{};
    if (inflateInit2(&stream, -MAX_WBITS) != Z_OK) corrupt("cannot initialise zlib");
    stream.next_in = const_cast<Bytef*>(data.data());
    stream.avail_in = static_cast<uInt>(data.size());
    stream.next_out = out.data();
    stream.avail_out = static_cast<uInt>(out.size());
    const int status = inflate(&stream, Z_FINISH);
    const auto produced = stream.total_out;
    inflateEnd(&stream);
    if (status != Z_STREAM_END || produced != out.size()) corrupt("cannot inflate " + e.name);
  } else {
    corrupt(e.name + " uses unsupported compression method " + std::to_string(e.method));
  }
  const auto crc = crc32(crc32(0L, Z_NULL, 0), out.data(), static_cast<uInt>(out.size()));
  if (crc != e.crc) corrupt("CRC mismatch in " + e.name);
  return out;
}

std::string_view header_value(std::string_view header, std::string_view key) {
  const std::string quoted = "'" + std::string(key) + "'";
  std::size_t at = header.find(quoted);
  if (at == std::string_view::npos) corrupt("npy header lacks " + std::string(key));
  at = header.find(':', at + quoted.size());
  if (at == std::string_view::npos) corrupt("malformed npy header");
  ++at;
  while (at < header.size() && header[at] == ' ') ++at;
  std::size_t end = at;
  if (at < header.size() && (header[at] == '\'' || header[at] == '(')) {
    end = header.find(header[at] == '\'' ? '\'' : ')', at + 1);
    if (end == std::string_view::npos) corrupt("malformed npy header");
    return header.substr(at + 1, end - at - 1);
  }
  while (end < header.size() && header[end] != ',' && header[end] != '}') ++end;
  return header.substr(at, end - at);
}

template <class T>
void convert(const std::uint8_t* data, std::size_t count, std::vector<float>& out) {
  out.resize(count);
  for (std::size_t i = 0; i < count; ++i) {
    T value;
    std::memcpy(&value, data + i * sizeof(T), sizeof(T));
    out[i] = static_cast<float>(value);
  }
}

}

NpyArray read_npy(std::span<const std::uint8_t> bytes) {
  static constexpr std::uint8_t kMagic[] = {0x93, 'N', 'U', 'M', 'P', 'Y'};
  if (bytes.size() < 10 || !std::equal(std::begin(kMagic), std::end(kMagic), bytes.begin())) corrupt("not an npy file");
  const Reader r(bytes);
  const std::uint8_t major = bytes[6];
  if (major < 1 || major > 3) corrupt("unsupported npy version");
  const std::size_t header_length = major == 1 ? r.read<std::uint16_t>(8) : r.read<std::uint32_t>(8);
  const std::size_t header_start = major == 1 ? 10 : 12;
  const auto header_bytes = r.slice(header_start, header_length);
  const std::string_view header(reinterpret_cast<const char*>(header_bytes.data()), header_bytes.size());

  NpyArray array;
  const std::string_view descr = header_value(header, "descr");
  const bool fortran = header_value(header, "fortran_order") == "True";
  std::string_view shape = header_value(header, "shape");
  std::size_t count = 1;
  while (!shape.empty()) {
    const std::size_t comma = shape.find(',');
    std::string_view token = shape.substr(0, comma);
    while (!token.empty() && token.front() == ' ') token.remove_prefix(1);
    if (!token.empty()) {
      std::size_t dim = 0;
      for (const char c : token) {
        if (c < '0' || c > '9') corrupt("bad npy shape");
        dim = dim * 10 + static_cast<std::size_t>(c - '0');
      }
      array.shape.push_back(dim);
      count *= dim;
    }
    shape = comma == std::string_view::npos ? std::string_view{} : shape.substr(comma + 1);
  }

  static constexpr std::string_view kTypes[] = {"f4", "f8", "u1", "b1", "i1", "u2", "i2", "u4", "i4", "u8", "i8"};
  const std::string_view type = descr.size() == 3 && descr[0] != '>' ? descr.substr(1) : std::string_view{};
  if (std::find(std::begin(kTypes), std::end(kTypes), type) == std::end(kTypes)) {
    corrupt("unsupported npy dtype '" + std::string(descr) + "'");
  }
  const std::size_t item = static_cast<std::size_t>(type[1] - '0');
  const auto data = r.slice(header_start + header_length, static_cast<std::uint64_t>(count) * item);
  const std::uint8_t* raw = data.data();
  if (type == "f4") convert<float>(raw, count, array.values);
  if (type == "f8") convert<double>(raw, count, array.values);
  if (type == "u1" || type == "b1") convert<std::uint8_t>(raw, count, array.values);
  if (type == "i1") convert<std::int8_t>(raw, count, array.values);
  if (type == "u2") convert<std::uint16_t>(raw, count, array.values);
  if (type == "i2") convert<std::int16_t>(raw, count, array.values);
  if (type == "u4") convert<std::uint32_t>(raw, count, array.values);
  if (type == "i4") convert<std::int32_t>(raw, count, array.values);
  if (type == "u8") convert<std::uint64_t>(raw, count, array.values);
  if (type == "i8") convert<std::int64_t>(raw, count, array.values);

  if (fortran && array.shape.size() == 2) {
    const std::size_t rows = array.shape[0];
    const std::size_t cols = array.shape[1];
    std::vector<float> c_order(count);
    for (std::size_t i = 0; i < rows; ++i) {
      for (std::size_t j = 0; j < cols; ++j) c_order[i * cols + j] = array.values[j * rows + i];
    }
    array.values = std::move(c_order);
  } else if (fortran && array.shape.size() > 2) {
    corrupt("Fortran-order arrays with more than 2 dimensions are not supported");
  }
  return array;
}

std::map<std::string, NpyArray> read_npz(std::span<const std::uint8_t> archive) {
  const Reader r(archive);
  std::map<std::string, NpyArray> arrays;
  for (const Entry& e : read_directory(r)) {
    constexpr std::string_view kSuffix = ".npy";
    if (e.name.size() <= kSuffix.size() || !e.name.ends_with(kSuffix)) continue;
    const std::vector<std::uint8_t> bytes = extract(r, e);
    arrays.emplace(e.name.substr(0, e.name.size() - kSuffix.size()), read_npy(bytes));
  }
  return arrays;
}

}
