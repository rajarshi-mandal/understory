#include "population.hpp"

#include <algorithm>

namespace understory::sim::detail {

namespace {

constexpr std::uint64_t kResproutStream = 0xFFFF'0001;
constexpr std::uint64_t kSeedlingPurpose = 0xFFFF'0002;
constexpr std::uint64_t kRametPurpose = 0xFFFF'0003;
constexpr std::uint64_t kSurvivalPurpose = 0;

std::uint32_t establish(double rate, std::uint32_t total, std::uint32_t capacity, double u) {
  if (!(rate > 0.0) || total >= capacity) return 0;
  const std::uint32_t space = capacity - total;
  const double mean = rate * static_cast<double>(space) / static_cast<double>(capacity);
  if (u < 1.0 - mean) return 0;
  return poisson_capped(mean, u, space);
}

double regrowth_probability(const SpeciesParams& p, RemovalMethod method, bool adult) {
  switch (method) {
    case RemovalMethod::pull: return p.resprout_probability_young;
    case RemovalMethod::treat:
      if (p.resprout_probability_treated) return *p.resprout_probability_treated;
      break;
    case RemovalMethod::cut: break;
  }
  return adult ? p.resprout_probability : p.resprout_probability_young;
}

}

void simulate_species(const SpeciesModel& model, const Landscape& landscape, int horizon, const Stream& stream,
                      const std::vector<std::uint8_t>& removed, SpeciesWorkspace& ws, std::uint8_t* occupancy) {
  const std::size_t n = landscape.grid.cell_count();
  const int stages = model.stages;
  const int adult = stages - 1;
  const int ramet_stage = std::min(1, adult);
  const std::uint32_t capacity = model.capacity;
  const float* habitat = model.habitat;
  const float* water = landscape.water.empty() ? nullptr : landscape.water.data();
  const bool any_removed = !removed.empty();
  const bool any_clonal =
      std::any_of(model.channels.begin(), model.channels.end(), [](const ChannelModel& c) { return c.clonal; });

  ws.counts.assign(n * static_cast<std::size_t>(stages), 0);
  ws.adults.resize(n);
  ws.rain.resize(n);
  ws.lambda.resize(n);
  if (any_clonal) {
    ws.established.resize(n);
    ws.lambda_clonal.resize(n);
  }
  for (std::size_t x = 0; x < n; ++x) ws.counts[x * stages + adult] = model.initial_adults[x];

  if (any_removed) {
    const Stream resprout = stream.child(kResproutStream);
    std::vector<Stream> by_stage;
    for (int a = 0; a < stages; ++a) by_stage.push_back(resprout.child(static_cast<std::uint64_t>(a)));
    for (std::size_t x = 0; x < n; ++x) {
      if (!removed[x]) continue;
      const auto method = static_cast<RemovalMethod>(removed[x] - 1);
      for (int a = 0; a < stages; ++a) {
        const double p = regrowth_probability(*model.params, method, a == adult);
        std::uint16_t& c = ws.counts[x * stages + a];
        if (c != 0) c = static_cast<std::uint16_t>(binomial(c, p, by_stage[a].uniform(x)));
      }
    }
  }

  std::vector<Stream> survival_streams(static_cast<std::size_t>(stages), stream);
  for (int year = 1; year <= horizon; ++year) {
    const Stream year_stream = stream.child(static_cast<std::uint64_t>(year));

    for (std::size_t x = 0; x < n; ++x) {
      const bool suppressed = year == 1 && any_removed && removed[x];
      const std::uint16_t* c = ws.counts.data() + x * stages;
      ws.adults[x] = suppressed ? 0.0 : static_cast<double>(c[adult]);
      if (any_clonal) {
        std::uint32_t established = 0;
        for (int a = 1; a < stages; ++a) established += c[a];
        ws.established[x] = suppressed ? 0.0 : static_cast<double>(established);
      }
    }

    std::fill(ws.lambda.begin(), ws.lambda.end(), 0.0);
    if (any_clonal) std::fill(ws.lambda_clonal.begin(), ws.lambda_clonal.end(), 0.0);
    for (const ChannelModel& channel : model.channels) {
      const std::vector<double>& source = channel.clonal ? ws.established : ws.adults;
      std::vector<double>& lambda = channel.clonal ? ws.lambda_clonal : ws.lambda;
      if (channel.water_borne) {
        if (channel.water_source_weight.empty()) continue;
        ws.water_sources.resize(n);
        for (std::size_t x = 0; x < n; ++x) ws.water_sources[x] = source[x] * channel.water_source_weight[x];
        channel.convolver.apply(ws.water_sources.data(), ws.rain.data(), ws.scratch);
        for (std::size_t x = 0; x < n; ++x) lambda[x] += channel.coefficient * ws.rain[x] * water[x];
      } else {
        channel.convolver.apply(source.data(), ws.rain.data(), ws.scratch);
        for (std::size_t x = 0; x < n; ++x) lambda[x] += channel.coefficient * ws.rain[x];
      }
    }

    for (int a = 0; a < stages; ++a) {
      survival_streams[a] = year_stream.child(kSurvivalPurpose + static_cast<std::uint64_t>(a));
    }
    const Stream seedlings = year_stream.child(kSeedlingPurpose);
    const Stream ramets = year_stream.child(kRametPurpose);
    std::uint8_t* occupied = occupancy + static_cast<std::size_t>(year - 1) * n;

    for (std::size_t x = 0; x < n; ++x) {
      std::uint16_t* c = ws.counts.data() + x * stages;
      std::uint32_t total = 0;
      bool any = false;
      for (int a = 0; a < stages; ++a) any |= c[a] != 0;
      if (any) {
        auto survive = [&](int a) {
          return c[a] == 0 ? 0u : binomial(c[a], model.stage_survival[a], survival_streams[a].uniform(x));
        };
        const std::uint32_t adults_next = survive(adult) + survive(adult - 1);
        for (int a = adult - 1; a >= 1; --a) c[a] = static_cast<std::uint16_t>(survive(a - 1));
        c[0] = 0;
        c[adult] = static_cast<std::uint16_t>(adults_next);
        for (int a = 1; a < stages; ++a) total += c[a];
      }

      const double h = static_cast<double>(habitat[x]);
      if (any_clonal) {
        const std::uint32_t new_ramets = establish(ws.lambda_clonal[x] * h, total, capacity, ramets.uniform(x));
        c[ramet_stage] = static_cast<std::uint16_t>(c[ramet_stage] + new_ramets);
        total += new_ramets;
      }
      c[0] = static_cast<std::uint16_t>(establish(ws.lambda[x] * h, total, capacity, seedlings.uniform(x)));
      occupied[x] = total > 0 ? 1 : 0;
    }
  }
}

}
