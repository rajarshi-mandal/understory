#pragma once

#include <cmath>
#include <cstdint>

namespace understory::sim {

constexpr std::uint64_t mix64(std::uint64_t z) {
  z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
  z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
  return z ^ (z >> 31);
}

class Stream {
 public:
  constexpr explicit Stream(std::uint64_t seed) : state_(mix64(seed + kGamma)) {}

  [[nodiscard]] constexpr Stream child(std::uint64_t id) const {
    return Stream(state_ ^ mix64(id * kChildMul + kGamma), Raw{});
  }

  [[nodiscard]] double uniform(std::uint64_t i) const {
    const std::uint64_t bits = mix64(state_ + (i + 1) * kGamma);
    return static_cast<double>(bits >> 11) * 0x1.0p-53;
  }

 private:
  struct Raw {};
  constexpr Stream(std::uint64_t state, Raw) : state_(mix64(state)) {}

  static constexpr std::uint64_t kGamma = 0x9E3779B97F4A7C15ULL;
  static constexpr std::uint64_t kChildMul = 0xD1B54A32D192ED03ULL;
  std::uint64_t state_;
};

std::uint32_t poisson_capped(double lambda, double u, std::uint32_t cap);

std::uint32_t binomial(std::uint32_t n, double p, double u);

}
