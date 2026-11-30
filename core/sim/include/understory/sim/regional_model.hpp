#pragma once

#include <cstdint>
#include <vector>

namespace understory::sim {

enum class HazardLink { logit, cloglog, additive };
enum class PressureAggregate { sum, min };
enum class PressureTransform { identity, log1p, log };

struct PressureFeature {
  std::vector<double> matrix;
  PressureAggregate aggregate = PressureAggregate::sum;
  PressureTransform transform = PressureTransform::identity;
  double center = 0.0;
  double scale = 1.0;
  double empty_value = 0.0;
};

struct RegionalModelInput {
  int n_towns = 0;
  std::vector<std::uint8_t> infested;
  std::vector<PressureFeature> features;
  std::vector<double> baseline;
  std::vector<double> coefficients;
  std::vector<double> year_effects;
  HazardLink link = HazardLink::logit;

  [[nodiscard]] int n_draws() const { return n_towns > 0 ? static_cast<int>(baseline.size()) / n_towns : 0; }
  void validate(int horizon_years) const;
};

struct RegionalOptions {
  int horizon_years = 5;
  int n_sims = 4000;
  std::uint64_t seed = 0;
  int n_threads = 0;
};

struct RegionalForecast {
  int n_towns = 0;
  int horizon_years = 0;
  int n_sims = 0;
  std::vector<double> p_infested_by_year;
  std::vector<double> next_year_mean;
  std::vector<double> next_year_lo;
  std::vector<double> next_year_hi;
  std::vector<double> infested_towns_mean;
  std::vector<double> infested_towns_lo;
  std::vector<double> infested_towns_hi;
};

RegionalForecast run_regional_forecast(const RegionalModelInput& input, const RegionalOptions& options);

}
