#pragma once

#include <limits>
#include <vector>

namespace understory::sim {

enum class KernelFamily {
  two_dt,
  exponential_power,
};

struct KernelComponent {
  KernelFamily family = KernelFamily::exponential_power;
  double scale = 1.0;
  double shape = 1.0;

  static KernelComponent from_mean(KernelFamily family, double mean_distance_m, double shape);
  static KernelComponent from_median(KernelFamily family, double median_distance_m, double shape);

  [[nodiscard]] double pdf(double r) const { return normalization() * unnormalized_pdf(r); }
  [[nodiscard]] double normalization() const;
  [[nodiscard]] double unnormalized_pdf(double r) const;
  [[nodiscard]] double tail(double r) const;
  [[nodiscard]] double mean_distance() const;
  [[nodiscard]] double median_distance() const;
  [[nodiscard]] double length_scale() const;
  void validate() const;
};

class DispersalKernel {
 public:
  struct Part {
    double weight;
    KernelComponent component;
  };

  DispersalKernel() = default;
  explicit DispersalKernel(std::vector<Part> parts,
                           double max_distance_m = std::numeric_limits<double>::infinity());

  [[nodiscard]] double pdf(double r) const;
  [[nodiscard]] double tail(double r) const;
  [[nodiscard]] double mean_distance() const;
  [[nodiscard]] double max_distance_m() const { return max_distance_m_; }
  [[nodiscard]] bool truncated() const { return max_distance_m_ < std::numeric_limits<double>::infinity(); }
  [[nodiscard]] const std::vector<Part>& parts() const { return parts_; }

 private:
  [[nodiscard]] double untruncated_tail(double r) const;

  std::vector<Part> parts_;
  std::vector<double> coefficients_;
  double max_distance_m_ = std::numeric_limits<double>::infinity();
  double kept_mass_ = 1.0;
};

struct DiscreteKernel {
  int radius_x = 0;
  int radius_y = 0;
  std::vector<double> weights;

  [[nodiscard]] int row_length() const { return 2 * radius_x + 1; }
  [[nodiscard]] double at(int dx, int dy) const {
    return weights[static_cast<std::size_t>(dy + radius_y) * row_length() + (dx + radius_x)];
  }
  [[nodiscard]] double sum() const;
};

DiscreteKernel discretize(const DispersalKernel& kernel, double cell_m, int max_radius_x_cells,
                          int max_radius_y_cells, double tail_tolerance = 1e-9);

double regularized_gamma_q(double s, double x);

}
