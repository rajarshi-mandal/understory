#include "understory/sim/kernels.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <numbers>
#include <numeric>
#include <stdexcept>
#include <string>

namespace understory::sim {

namespace {

constexpr double kPi = std::numbers::pi;

constexpr std::array<double, 2> kGauss2Nodes = {-0.5773502691896257, 0.5773502691896257};
constexpr std::array<double, 2> kGauss2Weights = {1.0, 1.0};
constexpr std::array<double, 4> kGauss4Nodes = {-0.8611363115940526, -0.3399810435848563,
                                                0.3399810435848563, 0.8611363115940526};
constexpr std::array<double, 4> kGauss4Weights = {0.3478548451374538, 0.6521451548625461,
                                                  0.6521451548625461, 0.3478548451374538};

struct TentRule {
  std::vector<double> nodes;
  std::vector<double> weights;

  template <std::size_t N>
  static TentRule make(double c, const std::vector<double>& edges, const std::array<double, N>& gl_nodes,
                       const std::array<double, N>& gl_weights) {
    TentRule rule;
    for (int half = -1; half <= 1; half += 2) {
      for (std::size_t p = 0; p + 1 < edges.size(); ++p) {
        const double lo = edges[p];
        const double width = edges[p + 1] - lo;
        for (std::size_t g = 0; g < N; ++g) {
          const double abs_z = lo + 0.5 * width * (gl_nodes[g] + 1.0);
          rule.nodes.push_back(half * abs_z);
          rule.weights.push_back(0.5 * width * gl_weights[g] * (c - abs_z) / (c * c));
        }
      }
    }
    return rule;
  }
};

std::vector<double> panel_edges(double c, int panels, bool graded) {
  std::vector<double> edges = {0.0};
  const double width = c / panels;
  if (graded) {
    for (int level = 8; level >= 1; --level) edges.push_back(width * std::pow(0.25, level));
  }
  for (int p = 1; p <= panels; ++p) edges.push_back(p * width);
  return edges;
}

double integrate_cell(const DispersalKernel& kernel, double c, int dx, int dy, const TentRule& rule) {
  double total = 0.0;
  for (std::size_t i = 0; i < rule.nodes.size(); ++i) {
    const double x = dx * c + rule.nodes[i];
    double row = 0.0;
    for (std::size_t j = 0; j < rule.nodes.size(); ++j) {
      const double y = dy * c + rule.nodes[j];
      row += rule.weights[j] * kernel.pdf(std::sqrt(x * x + y * y));
    }
    total += rule.weights[i] * row;
  }
  return c * c * total;
}

double radius_for_tail(const DispersalKernel& kernel, double tolerance, double limit) {
  if (kernel.tail(limit) > tolerance) return limit;
  double lo = 0.0;
  double hi = limit;
  for (int i = 0; i < 100 && hi - lo > 1e-6 * hi; ++i) {
    const double mid = 0.5 * (lo + hi);
    (kernel.tail(mid) > tolerance ? lo : hi) = mid;
  }
  return hi;
}

}

KernelComponent KernelComponent::from_mean(KernelFamily family, double mean_distance_m, double shape) {
  if (!(mean_distance_m > 0.0)) throw std::invalid_argument("kernel mean distance must be positive");
  KernelComponent k;
  k.family = family;
  k.shape = shape;
  if (family == KernelFamily::two_dt) {
    if (!(shape > 0.5)) throw std::invalid_argument("2Dt shape p must exceed 1/2 for a finite mean");
    const double sqrt_u = 2.0 * mean_distance_m * std::exp(std::lgamma(shape) - std::lgamma(shape - 0.5)) /
                          std::sqrt(kPi);
    k.scale = sqrt_u * sqrt_u;
  } else {
    if (!(shape > 0.0)) throw std::invalid_argument("exponential-power shape b must be positive");
    k.scale = mean_distance_m * std::exp(std::lgamma(2.0 / shape) - std::lgamma(3.0 / shape));
  }
  k.validate();
  return k;
}

KernelComponent KernelComponent::from_median(KernelFamily family, double median_distance_m, double shape) {
  if (!(median_distance_m > 0.0)) throw std::invalid_argument("kernel median distance must be positive");
  if (!(shape > 0.0)) throw std::invalid_argument("kernel shape must be positive");
  KernelComponent k;
  k.family = family;
  k.shape = shape;
  k.scale = 1.0;
  const double unit_median = k.median_distance();
  k.scale = family == KernelFamily::two_dt ? std::pow(median_distance_m / unit_median, 2.0)
                                           : median_distance_m / unit_median;
  k.validate();
  return k;
}

double KernelComponent::normalization() const {
  if (family == KernelFamily::two_dt) return shape / (kPi * scale);
  return shape / (2.0 * kPi * scale * scale * std::tgamma(2.0 / shape));
}

double KernelComponent::unnormalized_pdf(double r) const {
  if (family == KernelFamily::two_dt) return std::pow(1.0 + r * r / scale, -(shape + 1.0));
  const double x = r / scale;
  if (shape == 1.0) return std::exp(-x);
  if (shape == 2.0) return std::exp(-x * x);
  return std::exp(-std::pow(x, shape));
}

double KernelComponent::tail(double r) const {
  if (r <= 0.0) return 1.0;
  if (family == KernelFamily::two_dt) return std::pow(1.0 + r * r / scale, -shape);
  return regularized_gamma_q(2.0 / shape, std::pow(r / scale, shape));
}

double KernelComponent::mean_distance() const {
  if (family == KernelFamily::two_dt) {
    if (shape <= 0.5) return std::numeric_limits<double>::infinity();
    return 0.5 * std::sqrt(kPi * scale) * std::exp(std::lgamma(shape - 0.5) - std::lgamma(shape));
  }
  return scale * std::exp(std::lgamma(3.0 / shape) - std::lgamma(2.0 / shape));
}

double KernelComponent::median_distance() const {
  if (family == KernelFamily::two_dt) {
    return std::sqrt(scale * (std::pow(2.0, 1.0 / shape) - 1.0));
  }
  double lo = 0.0;
  double hi = 1.0;
  while (regularized_gamma_q(2.0 / shape, hi) > 0.5) hi *= 2.0;
  for (int i = 0; i < 200 && hi - lo > 1e-14 * hi; ++i) {
    const double mid = 0.5 * (lo + hi);
    (regularized_gamma_q(2.0 / shape, mid) > 0.5 ? lo : hi) = mid;
  }
  return scale * std::pow(0.5 * (lo + hi), 1.0 / shape);
}

double KernelComponent::length_scale() const {
  return family == KernelFamily::two_dt ? std::sqrt(scale) : scale;
}

void KernelComponent::validate() const {
  if (!(scale > 0.0) || !std::isfinite(scale)) throw std::invalid_argument("kernel scale must be positive");
  if (!(shape > 0.0) || !std::isfinite(shape)) throw std::invalid_argument("kernel shape must be positive");
}

DispersalKernel::DispersalKernel(std::vector<Part> parts, double max_distance_m)
    : parts_(std::move(parts)), max_distance_m_(max_distance_m) {
  if (parts_.empty()) throw std::invalid_argument("a dispersal kernel needs at least one component");
  double total = 0.0;
  for (const auto& part : parts_) {
    if (!(part.weight > 0.0)) throw std::invalid_argument("kernel mixture weights must be positive");
    part.component.validate();
    total += part.weight;
  }
  if (std::abs(total - 1.0) > 1e-9) throw std::invalid_argument("kernel mixture weights must sum to 1");
  if (!(max_distance_m_ > 0.0)) throw std::invalid_argument("kernel max_distance_m must be positive");
  kept_mass_ = truncated() ? 1.0 - untruncated_tail(max_distance_m_) : 1.0;
  if (!(kept_mass_ > 0.0)) throw std::invalid_argument("kernel cut-off removes all mass");
  for (const auto& part : parts_) {
    coefficients_.push_back(part.weight * part.component.normalization() / kept_mass_);
  }
}

double DispersalKernel::untruncated_tail(double r) const {
  double t = 0.0;
  for (const auto& part : parts_) t += part.weight * part.component.tail(r);
  return t;
}

double DispersalKernel::pdf(double r) const {
  if (r > max_distance_m_) return 0.0;
  double density = 0.0;
  for (std::size_t i = 0; i < parts_.size(); ++i) {
    density += coefficients_[i] * parts_[i].component.unnormalized_pdf(r);
  }
  return density;
}

double DispersalKernel::tail(double r) const {
  if (r >= max_distance_m_) return 0.0;
  const double beyond_cutoff = truncated() ? untruncated_tail(max_distance_m_) : 0.0;
  return (untruncated_tail(r) - beyond_cutoff) / kept_mass_;
}

double DispersalKernel::mean_distance() const {
  if (!truncated()) {
    double mean = 0.0;
    for (const auto& part : parts_) mean += part.weight * part.component.mean_distance();
    return mean;
  }
  constexpr int kIntervals = 4000;
  const double h = max_distance_m_ / kIntervals;
  double sum = tail(0.0) + tail(max_distance_m_);
  for (int i = 1; i < kIntervals; ++i) sum += (i % 2 ? 4.0 : 2.0) * tail(i * h);
  return sum * h / 3.0;
}

double DiscreteKernel::sum() const { return std::accumulate(weights.begin(), weights.end(), 0.0); }

DiscreteKernel discretize(const DispersalKernel& kernel, double cell_m, int max_radius_x_cells,
                          int max_radius_y_cells, double tail_tolerance) {
  if (!(cell_m > 0.0)) throw std::invalid_argument("cell size must be positive");
  if (max_radius_x_cells < 0 || max_radius_y_cells < 0) throw std::invalid_argument("negative kernel radius");

  const int max_radius = std::max(max_radius_x_cells, max_radius_y_cells);
  const double limit_m = (max_radius + 2) * cell_m * std::numbers::sqrt2;
  const double extent_m = kernel.truncated() ? std::min(kernel.max_distance_m(), limit_m)
                                             : radius_for_tail(kernel, tail_tolerance, limit_m);
  const int extent_cells = static_cast<int>(std::ceil(extent_m / cell_m)) + 2;

  DiscreteKernel out;
  out.radius_x = std::min(max_radius_x_cells, extent_cells);
  out.radius_y = std::min(max_radius_y_cells, extent_cells);
  out.weights.assign(static_cast<std::size_t>(2 * out.radius_y + 1) * out.row_length(), 0.0);

  double min_scale = std::numeric_limits<double>::infinity();
  for (const auto& part : kernel.parts()) min_scale = std::min(min_scale, part.component.length_scale());
  const int near_panels = std::clamp(static_cast<int>(std::ceil(2.0 * cell_m / min_scale)), 2, 32);
  const TentRule near_rule = TentRule::make(cell_m, panel_edges(cell_m, near_panels, true), kGauss4Nodes, kGauss4Weights);
  const TentRule mid_rule =
      TentRule::make(cell_m, panel_edges(cell_m, std::max(1, near_panels / 4), false), kGauss4Nodes, kGauss4Weights);
  const TentRule far_rule = TentRule::make(cell_m, panel_edges(cell_m, 1, false), kGauss2Nodes, kGauss2Weights);

  auto place = [&out](int dx, int dy, double w) {
    if (dx > out.radius_x || dy > out.radius_y) return;
    for (int sx : {-1, 1}) {
      for (int sy : {-1, 1}) {
        out.weights[static_cast<std::size_t>(sy * dy + out.radius_y) * out.row_length() + (sx * dx + out.radius_x)] = w;
      }
    }
  };

  const int reach = std::max(out.radius_x, out.radius_y);
  for (int a = 0; a <= reach; ++a) {
    for (int b = 0; b <= a; ++b) {
      const bool needed = (a <= out.radius_x && b <= out.radius_y) || (b <= out.radius_x && a <= out.radius_y);
      if (!needed) continue;
      const double nearest_m = std::max(0.0, std::hypot(a, b) - std::numbers::sqrt2) * cell_m;
      if (nearest_m > kernel.max_distance_m()) continue;
      const TentRule& rule = a <= 2 ? near_rule : (a <= 16 ? mid_rule : far_rule);
      const double w = integrate_cell(kernel, cell_m, a, b, rule);
      place(a, b, w);
      place(b, a, w);
    }
  }

  if (kernel.truncated()) {
    const double total = out.sum();
    if (!(total > 0.0)) throw std::invalid_argument("truncated kernel has no mass on the grid");
    for (double& w : out.weights) w /= total;
  }
  return out;
}

double regularized_gamma_q(double s, double x) {
  if (!(s > 0.0)) throw std::invalid_argument("regularized_gamma_q needs s > 0");
  if (x <= 0.0) return 1.0;
  const double log_prefactor = s * std::log(x) - x - std::lgamma(s);
  constexpr double kEps = 1e-15;
  constexpr int kMaxIter = 1000;

  if (x < s + 1.0) {
    double term = 1.0 / s;
    double sum = term;
    for (int n = 1; n < kMaxIter; ++n) {
      term *= x / (s + n);
      sum += term;
      if (std::abs(term) < std::abs(sum) * kEps) break;
    }
    return 1.0 - sum * std::exp(log_prefactor);
  }

  constexpr double kTiny = 1e-300;
  double b = x + 1.0 - s;
  double c = 1.0 / kTiny;
  double d = 1.0 / b;
  double h = d;
  for (int i = 1; i < kMaxIter; ++i) {
    const double an = -i * (i - s);
    b += 2.0;
    d = an * d + b;
    if (std::abs(d) < kTiny) d = kTiny;
    c = b + an / c;
    if (std::abs(c) < kTiny) c = kTiny;
    d = 1.0 / d;
    const double delta = d * c;
    h *= delta;
    if (std::abs(delta - 1.0) < kEps) break;
  }
  return std::exp(log_prefactor) * h;
}

}
