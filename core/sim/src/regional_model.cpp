#include "understory/sim/regional_model.hpp"

#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <string>

#include "parallel.hpp"
#include "statistics.hpp"
#include "understory/sim/random.hpp"

namespace understory::sim {

namespace {

constexpr int kNotInfested = -1;
constexpr double kInfinity = std::numeric_limits<double>::infinity();

struct PressureState {
  std::vector<double> values;

  void reset(const RegionalModelInput& in, const std::vector<std::uint8_t>& infested) {
    const auto n = static_cast<std::size_t>(in.n_towns);
    values.assign(in.features.size() * n, 0.0);
    for (std::size_t k = 0; k < in.features.size(); ++k) {
      if (in.features[k].aggregate == PressureAggregate::min) std::fill_n(values.begin() + k * n, n, kInfinity);
    }
    for (std::size_t j = 0; j < n; ++j) {
      if (infested[j]) add(in, j);
    }
  }

  void add(const RegionalModelInput& in, std::size_t j) {
    const auto n = static_cast<std::size_t>(in.n_towns);
    for (std::size_t k = 0; k < in.features.size(); ++k) {
      const PressureFeature& f = in.features[k];
      double* v = values.data() + k * n;
      if (f.aggregate == PressureAggregate::sum) {
        for (std::size_t i = 0; i < n; ++i) v[i] += f.matrix[i * n + j];
      } else {
        for (std::size_t i = 0; i < n; ++i) v[i] = std::min(v[i], f.matrix[i * n + j]);
      }
    }
  }
};

double feature_value(const PressureFeature& f, double aggregate) {
  if (aggregate == kInfinity) aggregate = f.empty_value;
  double x = aggregate;
  if (f.transform == PressureTransform::log1p) x = std::log1p(aggregate);
  if (f.transform == PressureTransform::log) x = std::log(aggregate);
  return (x - f.center) / f.scale;
}

double arrival_probability(const RegionalModelInput& in, const PressureState& state, std::size_t draw,
                           std::size_t town, int year, int horizon) {
  const auto n = static_cast<std::size_t>(in.n_towns);
  const std::size_t n_features = in.features.size();
  double eta = in.baseline[draw * n + town];
  if (!in.year_effects.empty()) eta += in.year_effects[draw * static_cast<std::size_t>(horizon) + (year - 1)];
  double pressure = 0.0;
  for (std::size_t k = 0; k < n_features; ++k) {
    pressure += in.coefficients[draw * n_features + k] * feature_value(in.features[k], state.values[k * n + town]);
  }
  switch (in.link) {
    case HazardLink::logit: return 1.0 / (1.0 + std::exp(-(eta + pressure)));
    case HazardLink::cloglog: return -std::expm1(-std::exp(eta + pressure));
    case HazardLink::additive: return -std::expm1(-(std::exp(eta) + pressure));
  }
  return 0.0;
}

}

void RegionalModelInput::validate(int horizon_years) const {
  if (n_towns < 1) throw std::invalid_argument("n_towns must be positive");
  const auto n = static_cast<std::size_t>(n_towns);
  if (infested.size() != n) throw std::invalid_argument("infested must have one entry per town");
  if (baseline.empty() || baseline.size() % n != 0) {
    throw std::invalid_argument("baseline must be n_draws x n_towns");
  }
  for (const double eta : baseline) {
    if (std::isnan(eta) || eta == kInfinity) throw std::invalid_argument("baseline must not be NaN or +inf");
  }
  const auto draws = static_cast<std::size_t>(n_draws());
  if (coefficients.size() != draws * features.size()) {
    throw std::invalid_argument("coefficients must be n_draws x n_features");
  }
  for (const double beta : coefficients) {
    if (!std::isfinite(beta)) throw std::invalid_argument("coefficients must be finite");
    if (link == HazardLink::additive && beta < 0.0) {
      throw std::invalid_argument("the additive link needs non-negative coefficients");
    }
  }
  if (!year_effects.empty() && year_effects.size() != draws * static_cast<std::size_t>(horizon_years)) {
    throw std::invalid_argument("year_effects must be empty or n_draws x horizon_years");
  }
  for (const double delta : year_effects) {
    if (!std::isfinite(delta)) throw std::invalid_argument("year_effects must be finite");
  }
  for (std::size_t k = 0; k < features.size(); ++k) {
    const PressureFeature& f = features[k];
    const std::string name = "feature " + std::to_string(k);
    if (f.matrix.size() != n * n) throw std::invalid_argument(name + ": matrix must be n_towns x n_towns");
    for (const double m : f.matrix) {
      if (!(m >= 0.0) || !std::isfinite(m)) throw std::invalid_argument(name + ": matrix must be finite and >= 0");
    }
    if (!(f.scale > 0.0) || !std::isfinite(f.center)) throw std::invalid_argument(name + ": needs scale > 0");
    if (f.transform == PressureTransform::log) {
      const bool positive_off_diagonal = [&] {
        for (std::size_t i = 0; i < n; ++i) {
          for (std::size_t j = 0; j < n; ++j) {
            if (i != j && !(f.matrix[i * n + j] > 0.0)) return false;
          }
        }
        return true;
      }();
      if (!positive_off_diagonal || !(f.empty_value > 0.0)) {
        throw std::invalid_argument(name + ": the log transform needs positive values");
      }
    }
    if (link == HazardLink::additive && (f.transform != PressureTransform::identity || f.center != 0.0)) {
      throw std::invalid_argument(name + ": the additive link needs raw (identity, uncentred) pressures");
    }
  }
}

RegionalForecast run_regional_forecast(const RegionalModelInput& input, const RegionalOptions& options) {
  if (options.horizon_years < 1 || options.horizon_years > 100) {
    throw std::invalid_argument("horizon_years must be between 1 and 100");
  }
  if (options.n_sims < 1) throw std::invalid_argument("n_sims must be positive");
  input.validate(options.horizon_years);

  const auto n = static_cast<std::size_t>(input.n_towns);
  const int horizon = options.horizon_years;
  const auto n_sims = static_cast<std::size_t>(options.n_sims);
  const auto n_draws = static_cast<std::size_t>(input.n_draws());

  std::vector<int> arrival(n_sims * n, kNotInfested);
  const Stream root(options.seed);
  const unsigned n_threads = detail::resolve_threads(options.n_threads, n_sims);
  struct Worker {
    PressureState state;
    std::vector<std::uint8_t> infested;
    std::vector<std::size_t> newly;
  };
  std::vector<Worker> workers(n_threads);

  detail::parallel_for(n_sims, n_threads, [&](std::size_t sim, unsigned w) {
    Worker& wk = workers[w];
    const std::size_t draw = sim % n_draws;
    int* arrived = arrival.data() + sim * n;
    wk.infested = input.infested;
    for (std::size_t i = 0; i < n; ++i) arrived[i] = wk.infested[i] ? 0 : kNotInfested;
    wk.state.reset(input, wk.infested);
    const Stream sim_stream = root.child(sim);

    for (int year = 1; year <= horizon; ++year) {
      const Stream year_stream = sim_stream.child(static_cast<std::uint64_t>(year));
      wk.newly.clear();
      for (std::size_t i = 0; i < n; ++i) {
        if (wk.infested[i]) continue;
        const double p = arrival_probability(input, wk.state, draw, i, year, horizon);
        if (year_stream.uniform(i) < p) wk.newly.push_back(i);
      }
      for (const std::size_t j : wk.newly) {
        wk.infested[j] = 1;
        arrived[j] = year;
        wk.state.add(input, j);
      }
    }
  });

  RegionalForecast out;
  out.n_towns = input.n_towns;
  out.horizon_years = horizon;
  out.n_sims = options.n_sims;
  out.p_infested_by_year.assign(static_cast<std::size_t>(horizon) * n, 0.0);
  std::vector<std::vector<double>> counts(static_cast<std::size_t>(horizon), std::vector<double>(n_sims));
  for (std::size_t sim = 0; sim < n_sims; ++sim) {
    const int* arrived = arrival.data() + sim * n;
    for (int y = 1; y <= horizon; ++y) {
      std::size_t infested = 0;
      for (std::size_t i = 0; i < n; ++i) {
        if (arrived[i] != kNotInfested && arrived[i] <= y) {
          out.p_infested_by_year[static_cast<std::size_t>(y - 1) * n + i] += 1.0;
          ++infested;
        }
      }
      counts[static_cast<std::size_t>(y - 1)][sim] = static_cast<double>(infested);
    }
  }
  for (double& p : out.p_infested_by_year) p /= static_cast<double>(n_sims);
  for (auto& year_counts : counts) {
    const detail::Summary s = detail::summarize(std::move(year_counts));
    out.infested_towns_mean.push_back(s.mean);
    out.infested_towns_lo.push_back(s.q05);
    out.infested_towns_hi.push_back(s.q95);
  }

  PressureState initial;
  initial.reset(input, input.infested);
  out.next_year_mean.assign(n, 1.0);
  out.next_year_lo.assign(n, 1.0);
  out.next_year_hi.assign(n, 1.0);
  std::vector<double> by_draw(n_draws);
  for (std::size_t i = 0; i < n; ++i) {
    if (input.infested[i]) continue;
    for (std::size_t d = 0; d < n_draws; ++d) by_draw[d] = arrival_probability(input, initial, d, i, 1, horizon);
    const detail::Summary s = detail::summarize(by_draw);
    out.next_year_mean[i] = s.mean;
    out.next_year_lo[i] = s.q05;
    out.next_year_hi[i] = s.q95;
  }
  return out;
}

}
