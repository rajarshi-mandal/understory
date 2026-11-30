#include "understory/sim/random.hpp"

#include <cmath>

namespace understory::sim {

namespace {
constexpr double kLogSpaceLambda = 600.0;
}

std::uint32_t poisson_capped(double lambda, double u, std::uint32_t cap) {
  if (cap == 0 || !(lambda > 0.0)) return 0;
  if (u < 1.0 - lambda) return 0;

  if (lambda < kLogSpaceLambda) {
    double pmf = std::exp(-lambda);
    double cdf = pmf;
    std::uint32_t k = 0;
    while (u >= cdf) {
      if (++k == cap) return cap;
      pmf *= lambda / k;
      cdf += pmf;
      if (k > lambda && pmf <= cdf * 1e-17) return k;
    }
    return k;
  }

  const double log_lambda = std::log(lambda);
  double log_pmf = -lambda;
  double cdf = 0.0;
  for (std::uint32_t k = 0; k < cap; ++k) {
    cdf += std::exp(log_pmf);
    if (u < cdf) return k;
    log_pmf += log_lambda - std::log(static_cast<double>(k) + 1.0);
  }
  return cap;
}

std::uint32_t binomial(std::uint32_t n, double p, double u) {
  if (n == 0 || !(p > 0.0)) return 0;
  if (p >= 1.0) return n;
  const double q = 1.0 - p;

  if (p <= 0.5) {
    const double odds = p / q;
    double pmf = std::pow(q, static_cast<double>(n));
    double cdf = pmf;
    std::uint32_t k = 0;
    while (u >= cdf && k < n) {
      pmf *= odds * static_cast<double>(n - k) / static_cast<double>(k + 1);
      ++k;
      cdf += pmf;
    }
    return k;
  }

  const double odds = q / p;
  const double v = 1.0 - u;
  double pmf = std::pow(p, static_cast<double>(n));
  double tail = pmf;
  std::uint32_t k = n;
  while (tail < v && k > 0) {
    pmf *= odds * static_cast<double>(k) / static_cast<double>(n - k + 1);
    --k;
    tail += pmf;
  }
  return k;
}

}
