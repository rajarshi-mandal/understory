#include "understory/sim/local_model.hpp"

#include <algorithm>
#include <atomic>
#include <bit>
#include <cmath>
#include <optional>
#include <stdexcept>
#include <string_view>

#include "parallel.hpp"
#include "population.hpp"
#include "statistics.hpp"

namespace understory::sim {

namespace {

using detail::SpeciesModel;
using detail::SpeciesWorkspace;

constexpr int kMaxHorizonYears = 100;
constexpr int kMaxSimulations = 1'000'000;
constexpr std::uint64_t kParameterStream = 0xFFFF'FFFF'0000'0001ULL;

std::uint64_t stable_hash(std::string_view text) {
  std::uint64_t h = 0xCBF29CE484222325ULL;
  for (const char c : text) {
    h ^= static_cast<unsigned char>(c);
    h *= 0x100000001B3ULL;
  }
  return h;
}

void validate_ensemble(const SpeciesCatalog& catalog, const Landscape& landscape,
                       const std::vector<InitialPatch>& patches, const EnsembleOptions& options) {
  landscape.validate();
  if (options.horizon_years < 1 || options.horizon_years > kMaxHorizonYears) {
    throw std::invalid_argument("horizon_years must be between 1 and 100");
  }
  if (options.n_sims < 1 || options.n_sims > kMaxSimulations) {
    throw std::invalid_argument("n_sims must be between 1 and 1,000,000");
  }
  if (options.parameter_draws < 0) throw std::invalid_argument("parameter_draws must be >= 0");
  const std::size_t n = landscape.grid.cell_count();
  for (std::size_t i = 0; i < patches.size(); ++i) {
    const InitialPatch& patch = patches[i];
    const std::string label = "patch \"" + patch.id + "\"";
    if (patch.id.empty()) throw std::invalid_argument("patch ids must not be empty");
    for (std::size_t j = 0; j < i; ++j) {
      if (patches[j].id == patch.id) throw std::invalid_argument("duplicate " + label);
    }
    if (catalog.find(patch.species) == nullptr) {
      throw std::invalid_argument(label + ": unknown species \"" + patch.species + "\"");
    }
    if (landscape.habitat.find(patch.species) == landscape.habitat.end()) {
      throw std::invalid_argument(label + ": no habitat layer for \"" + patch.species + "\"");
    }
    if (patch.cells.empty()) throw std::invalid_argument(label + " covers no cells");
    for (const std::uint32_t cell : patch.cells) {
      if (cell >= n) throw std::invalid_argument(label + ": cell index outside the grid");
    }
    if (patch.adults_per_cell < 1) throw std::invalid_argument(label + ": adults_per_cell must be >= 1");
  }
}

void validate_patch_id(const std::vector<InitialPatch>& patches, const std::string& id) {
  const bool known = std::any_of(patches.begin(), patches.end(), [&](const InitialPatch& p) { return p.id == id; });
  if (!known) throw std::invalid_argument("removed patch \"" + id + "\" is not among the patches");
}

void validate_removals(const std::vector<InitialPatch>& patches, const std::vector<Removal>& removals) {
  for (std::size_t i = 0; i < removals.size(); ++i) {
    validate_patch_id(patches, removals[i].patch_id);
    for (std::size_t j = 0; j < i; ++j) {
      if (removals[j].patch_id == removals[i].patch_id) {
        throw std::invalid_argument("patch \"" + removals[i].patch_id + "\" is removed twice in one scenario");
      }
    }
  }
}

std::vector<double> water_source_weight(const Convolver& convolver, const std::vector<float>& water) {
  const std::vector<double> w(water.begin(), water.end());
  std::vector<double> z(w.size());
  ConvolutionScratch scratch;
  convolver.apply(w.data(), z.data(), scratch);
  std::vector<double> weight(w.size(), 0.0);
  for (std::size_t y = 0; y < w.size(); ++y) {
    if (w[y] > 0.0 && z[y] > 0.0) weight[y] = w[y] / z[y];
  }
  return weight;
}

bool has_patches(const std::vector<InitialPatch>& patches, const std::string& species) {
  return std::any_of(patches.begin(), patches.end(), [&](const InitialPatch& p) { return p.species == species; });
}

std::vector<SpeciesModel> species_models(const SpeciesCatalog& catalog, const Landscape& landscape,
                                         const std::vector<InitialPatch>& patches) {
  const GridSpec& grid = landscape.grid;
  std::vector<SpeciesModel> models;
  for (const SpeciesParams& params : catalog.all()) {
    if (!has_patches(patches, params.key)) continue;

    SpeciesModel m;
    m.params = &params;
    m.stream_id = stable_hash(params.key);
    m.stages = params.years_to_maturity + 1;
    m.capacity = params.capacity_per_cell(grid.cell_area_m2());
    m.stage_survival.assign(static_cast<std::size_t>(m.stages), params.juvenile_survival);
    m.stage_survival.front() = params.seedling_survival;
    m.stage_survival.back() = params.adult_survival;
    m.habitat = landscape.habitat.find(params.key)->second.data();
    m.initial_adults.assign(grid.cell_count(), 0);
    for (const InitialPatch& patch : patches) {
      if (patch.species != params.key) continue;
      for (const std::uint32_t cell : patch.cells) {
        const std::uint64_t total = std::uint64_t{m.initial_adults[cell]} + patch.adults_per_cell;
        m.initial_adults[cell] = static_cast<std::uint16_t>(std::min<std::uint64_t>(total, m.capacity));
      }
    }
    models.push_back(std::move(m));
  }
  return models;
}

std::vector<std::vector<SpeciesModel>> build_model_sets(const std::vector<const SpeciesCatalog*>& catalogs,
                                                        const Landscape& landscape,
                                                        const std::vector<InitialPatch>& patches, unsigned n_threads) {
  const GridSpec& grid = landscape.grid;
  std::vector<std::vector<SpeciesModel>> sets;
  for (const SpeciesCatalog* catalog : catalogs) sets.push_back(species_models(*catalog, landscape, patches));

  struct Job {
    std::size_t set;
    std::size_t model;
    const DispersalChannel* channel;
  };
  std::vector<Job> jobs;
  for (std::size_t k = 0; k < sets.size(); ++k) {
    for (std::size_t i = 0; i < sets[k].size(); ++i) {
      for (const DispersalChannel& channel : sets[k][i].params->channels) {
        if (channel.propagules_per_adult > 0.0 && channel.establishment_probability > 0.0) {
          jobs.push_back({k, i, &channel});
        }
      }
    }
  }
  std::vector<std::optional<detail::ChannelModel>> built(jobs.size());
  detail::parallel_for(jobs.size(), detail::resolve_threads(static_cast<int>(n_threads), jobs.size()),
                       [&](std::size_t j, unsigned) {
                         const DispersalChannel& channel = *jobs[j].channel;
                         DiscreteKernel kernel =
                             discretize(channel.kernel, grid.cell_m, grid.width - 1, grid.height - 1);
                         detail::ChannelModel& model = built[j].emplace(detail::ChannelModel{
                             channel.propagules_per_adult * channel.establishment_probability, channel.water_borne,
                             channel.clonal, Convolver(std::move(kernel), grid.width, grid.height), {}});
                         if (channel.water_borne && !landscape.water.empty()) {
                           model.water_source_weight = water_source_weight(model.convolver, landscape.water);
                         }
                       });
  for (std::size_t j = 0; j < jobs.size(); ++j) sets[jobs[j].set][jobs[j].model].channels.push_back(std::move(*built[j]));
  return sets;
}

class EnsembleModels {
 public:
  EnsembleModels(const SpeciesCatalog& catalog, const Landscape& landscape, const std::vector<InitialPatch>& patches,
                 const EnsembleOptions& options, unsigned n_threads)
      : catalog_(catalog),
        landscape_(landscape),
        patches_(patches),
        n_sims_(static_cast<std::size_t>(options.n_sims)),
        draws_(static_cast<std::size_t>(std::min(options.parameter_draws, options.n_sims))),
        n_threads_(n_threads),
        parameter_stream_(Stream(options.seed).child(kParameterStream)) {
    for (const SpeciesParams& params : catalog.all()) {
      if (has_patches(patches, params.key)) keys_.push_back(params.key);
    }
  }

  [[nodiscard]] std::size_t species_count() const { return keys_.size(); }
  [[nodiscard]] const std::vector<std::string>& species_keys() const { return keys_; }

  [[nodiscard]] std::size_t species_of(const InitialPatch& patch) const {
    const auto it = std::find(keys_.begin(), keys_.end(), patch.species);
    if (it == keys_.end()) throw std::logic_error("patch species without a model");
    return static_cast<std::size_t>(it - keys_.begin());
  }

  template <class Fn>
  void run(Fn&& fn) const {
    if (draws_ == 0) {
      const auto sets = build_model_sets({&catalog_}, landscape_, patches_, n_threads_);
      detail::parallel_for(n_sims_, n_threads_, [&](std::size_t sim, unsigned w) { fn(sim, w, sets.front()); });
      return;
    }
    for (std::size_t first = 0; first < draws_; first += n_threads_) {
      const std::size_t count = std::min<std::size_t>(n_threads_, draws_ - first);
      std::vector<std::optional<SpeciesCatalog>> drawn(count);
      detail::parallel_for(count, n_threads_, [&](std::size_t d, unsigned) {
        drawn[d].emplace(catalog_.sample(parameter_stream_.child(first + d)));
      });
      std::vector<const SpeciesCatalog*> catalogs;
      for (const auto& c : drawn) catalogs.push_back(&*c);
      const auto sets = build_model_sets(catalogs, landscape_, patches_, n_threads_);
      std::vector<std::size_t> sims;
      for (std::size_t d = first; d < first + count; ++d) {
        for (std::size_t sim = d; sim < n_sims_; sim += draws_) sims.push_back(sim);
      }
      detail::parallel_for(sims.size(), n_threads_, [&](std::size_t i, unsigned w) {
        fn(sims[i], w, sets[sims[i] % draws_ - first]);
      });
    }
  }

 private:
  const SpeciesCatalog& catalog_;
  const Landscape& landscape_;
  const std::vector<InitialPatch>& patches_;
  std::size_t n_sims_;
  std::size_t draws_;
  unsigned n_threads_;
  Stream parameter_stream_;
  std::vector<std::string> keys_;
};

using SpeciesRemovals = std::vector<std::pair<std::size_t, RemovalMethod>>;

std::vector<SpeciesRemovals> removed_by_species(const EnsembleModels& models, const std::vector<InitialPatch>& patches,
                                                const std::vector<Removal>& removals) {
  std::vector<SpeciesRemovals> out(models.species_count());
  for (std::size_t i = 0; i < patches.size(); ++i) {
    const auto r = std::find_if(removals.begin(), removals.end(), [&](const Removal& x) { return x.patch_id == patches[i].id; });
    if (r != removals.end()) out[models.species_of(patches[i])].emplace_back(i, r->method);
  }
  return out;
}

void mark_cells(const InitialPatch& patch, RemovalMethod method, std::vector<std::uint8_t>& mask, std::size_t n) {
  if (mask.empty()) mask.assign(n, 0);
  for (const std::uint32_t cell : patch.cells) mask[cell] = detail::removal_code(method);
}

void removal_mask(const std::vector<InitialPatch>& patches, const SpeciesRemovals& removed, std::size_t n,
                  std::vector<std::uint8_t>& mask) {
  mask.clear();
  for (const auto& [i, method] : removed) mark_cells(patches[i], method, mask, n);
}

std::uint32_t pack_occupancy(const std::uint8_t* occupancy, std::size_t n, std::uint64_t* bits) {
  std::uint32_t count = 0;
  for (std::size_t w = 0; w * 64 < n; ++w) {
    const std::size_t begin = w * 64;
    const std::size_t end = std::min(n, begin + 64);
    std::uint64_t word = 0;
    for (std::size_t x = begin; x < end; ++x) word |= std::uint64_t{occupancy[x] != 0} << (x - begin);
    bits[w] = word;
    count += static_cast<std::uint32_t>(std::popcount(word));
  }
  return count;
}

InvasionSummary summarize_layer(const std::vector<std::atomic<std::uint32_t>>& counts, std::size_t offset,
                                std::size_t n, int n_sims, std::vector<double> areas_m2) {
  InvasionSummary s;
  s.p_invaded.resize(n);
  const double inv = 1.0 / n_sims;
  for (std::size_t x = 0; x < n; ++x) {
    s.p_invaded[x] = static_cast<float>(counts[offset + x].load(std::memory_order_relaxed) * inv);
  }
  const detail::Summary stats = detail::summarize(std::move(areas_m2));
  s.expected_m2 = stats.mean;
  s.se_m2 = stats.se;
  s.ci90_lo_m2 = stats.q05;
  s.ci90_hi_m2 = stats.q95;
  return s;
}

}

std::string_view removal_method_name(RemovalMethod method) {
  switch (method) {
    case RemovalMethod::cut: return "cut";
    case RemovalMethod::pull: return "pull";
    case RemovalMethod::treat: return "treat";
  }
  throw std::logic_error("unknown removal method");
}

RemovalMethod removal_method_from_name(std::string_view name) {
  for (const RemovalMethod method : {RemovalMethod::cut, RemovalMethod::pull, RemovalMethod::treat}) {
    if (name == removal_method_name(method)) return method;
  }
  throw std::invalid_argument("removal method must be \"cut\", \"pull\" or \"treat\", not \"" + std::string(name) +
                              "\"");
}

void Landscape::validate() const {
  grid.validate();
  const std::size_t n = grid.cell_count();
  for (const auto& [species, layer] : habitat) {
    if (layer.size() != n) throw std::invalid_argument("habitat layer \"" + species + "\" has the wrong size");
    for (const float h : layer) {
      if (!(h >= 0.0f && h <= 1.0f)) {
        throw std::invalid_argument("habitat layer \"" + species + "\" has values outside [0, 1]");
      }
    }
  }
  if (!water.empty()) {
    if (water.size() != n) throw std::invalid_argument("water layer has the wrong size");
    for (const float w : water) {
      if (!(w >= 0.0f && w <= 1.0f)) throw std::invalid_argument("water layer has values outside [0, 1]");
    }
  }
}

LocalForecast run_local_forecast(const SpeciesCatalog& catalog, const Landscape& landscape,
                                 const std::vector<InitialPatch>& patches, const LocalForecastOptions& options) {
  validate_ensemble(catalog, landscape, patches, options);
  for (const auto& [id, method] : options.removal_methods) validate_patch_id(patches, id);
  auto method_of = [&](const std::string& id) {
    const auto m = options.removal_methods.find(id);
    return m == options.removal_methods.end() ? RemovalMethod::cut : m->second;
  };
  std::vector<Removal> base;
  for (const std::string& id : options.removed_patch_ids) {
    if (std::none_of(base.begin(), base.end(), [&](const Removal& r) { return r.patch_id == id; })) {
      base.emplace_back(id, method_of(id));
    }
  }
  validate_removals(patches, base);
  const GridSpec& grid = landscape.grid;
  const std::size_t n = grid.cell_count();
  const int horizon = options.horizon_years;
  const int n_sims = options.n_sims;
  const unsigned n_threads = detail::resolve_threads(options.n_threads, static_cast<std::size_t>(n_sims));
  const EnsembleModels models(catalog, landscape, patches, options, n_threads);
  const std::size_t n_species = models.species_count();

  const auto base_patches = removed_by_species(models, patches, base);
  std::vector<std::vector<std::uint8_t>> base_removed(n_species);
  std::vector<bool> patch_removed(patches.size(), false);
  for (std::size_t s = 0; s < n_species; ++s) {
    removal_mask(patches, base_patches[s], n, base_removed[s]);
    for (const auto& [i, method] : base_patches[s]) patch_removed[i] = true;
  }
  std::vector<std::size_t> targets;
  if (options.attribution) {
    for (std::size_t i = 0; i < patches.size(); ++i) {
      if (!patch_removed[i]) targets.push_back(i);
    }
  }

  const std::size_t layers = n_species + 1;
  std::vector<std::atomic<std::uint32_t>> counts(static_cast<std::size_t>(horizon) * layers * n);
  auto layer_offset = [&](int year_index, std::size_t layer) {
    return (static_cast<std::size_t>(year_index) * layers + layer) * n;
  };
  std::vector<std::uint32_t> invaded_cells(static_cast<std::size_t>(n_sims) * horizon * layers, 0);
  std::vector<std::int64_t> prevented_cells(static_cast<std::size_t>(n_sims) * targets.size() * horizon, 0);

  struct Worker {
    std::vector<SpeciesWorkspace> species;
    std::vector<std::vector<std::uint8_t>> occupancy;
    std::vector<std::uint8_t> union_count;
    std::vector<std::uint8_t> counterfactual;
    std::vector<std::uint8_t> removed;
  };
  std::vector<Worker> workers(n_threads);
  const Stream root(options.seed);
  const std::size_t span = static_cast<std::size_t>(horizon) * n;

  models.run([&](std::size_t sim, unsigned w, const std::vector<SpeciesModel>& set) {
    Worker& wk = workers[w];
    if (wk.species.size() != n_species) {
      wk.species.resize(n_species);
      wk.occupancy.assign(n_species, std::vector<std::uint8_t>(span));
      wk.union_count.resize(span);
      wk.counterfactual.resize(span);
    }
    const Stream sim_stream = root.child(sim);
    std::fill(wk.union_count.begin(), wk.union_count.end(), std::uint8_t{0});

    for (std::size_t s = 0; s < n_species; ++s) {
      detail::simulate_species(set[s], landscape, horizon, sim_stream.child(set[s].stream_id), base_removed[s],
                               wk.species[s], wk.occupancy[s].data());
      for (std::size_t k = 0; k < span; ++k) wk.union_count[k] += wk.occupancy[s][k];
    }

    for (int y = 0; y < horizon; ++y) {
      const std::size_t year_base = static_cast<std::size_t>(y) * n;
      for (std::size_t layer = 0; layer < layers; ++layer) {
        const std::uint8_t* occ = layer < n_species ? wk.occupancy[layer].data() : wk.union_count.data();
        std::uint32_t cells = 0;
        const std::size_t offset = layer_offset(y, layer);
        for (std::size_t x = 0; x < n; ++x) {
          if (occ[year_base + x] != 0) {
            ++cells;
            counts[offset + x].fetch_add(1, std::memory_order_relaxed);
          }
        }
        invaded_cells[(sim * horizon + y) * layers + layer] = cells;
      }
    }

    for (std::size_t t = 0; t < targets.size(); ++t) {
      const InitialPatch& patch = patches[targets[t]];
      const std::size_t s = models.species_of(patch);
      wk.removed = base_removed[s];
      mark_cells(patch, method_of(patch.id), wk.removed, n);
      detail::simulate_species(set[s], landscape, horizon, sim_stream.child(set[s].stream_id), wk.removed,
                               wk.species[s], wk.counterfactual.data());
      for (int y = 0; y < horizon; ++y) {
        const std::size_t year_base = static_cast<std::size_t>(y) * n;
        std::uint32_t cells = 0;
        for (std::size_t x = 0; x < n; ++x) {
          const std::size_t k = year_base + x;
          const int present = wk.union_count[k] - wk.occupancy[s][k] + wk.counterfactual[k];
          cells += present > 0 ? 1u : 0u;
        }
        const std::uint32_t base_cells = invaded_cells[(sim * horizon + y) * layers + n_species];
        prevented_cells[(sim * targets.size() + t) * horizon + y] =
            static_cast<std::int64_t>(base_cells) - static_cast<std::int64_t>(cells);
      }
    }
  });

  LocalForecast out;
  out.grid = grid;
  out.n_sims = n_sims;
  out.species = models.species_keys();
  const double cell_area = grid.cell_area_m2();
  for (int y = 0; y < horizon; ++y) {
    LocalForecastYear year;
    year.year = y + 1;
    for (std::size_t layer = 0; layer < layers; ++layer) {
      std::vector<double> areas(static_cast<std::size_t>(n_sims));
      for (int sim = 0; sim < n_sims; ++sim) {
        areas[sim] = cell_area * invaded_cells[(static_cast<std::size_t>(sim) * horizon + y) * layers + layer];
      }
      InvasionSummary summary = summarize_layer(counts, layer_offset(y, layer), n, n_sims, std::move(areas));
      if (layer < n_species) {
        year.by_species.push_back(std::move(summary));
      } else {
        year.all_species = std::move(summary);
      }
    }
    out.years.push_back(std::move(year));
  }

  if (options.attribution) {
    for (std::size_t i = 0; i < patches.size(); ++i) {
      PatchValue value;
      value.id = patches[i].id;
      value.species = patches[i].species;
      value.method = method_of(patches[i].id);
      value.removed = patch_removed[i];
      value.prevented_m2.assign(static_cast<std::size_t>(horizon), 0.0);
      value.prevented_se_m2.assign(static_cast<std::size_t>(horizon), 0.0);
      const auto t = std::find(targets.begin(), targets.end(), i);
      if (t != targets.end()) {
        const std::size_t ti = static_cast<std::size_t>(t - targets.begin());
        for (int y = 0; y < horizon; ++y) {
          std::vector<double> diffs(static_cast<std::size_t>(n_sims));
          for (int sim = 0; sim < n_sims; ++sim) {
            diffs[sim] = cell_area * static_cast<double>(
                                         prevented_cells[(static_cast<std::size_t>(sim) * targets.size() + ti) * horizon + y]);
          }
          const detail::Summary stats = detail::summarize(std::move(diffs));
          value.prevented_m2[y] = stats.mean;
          value.prevented_se_m2[y] = stats.se;
        }
      }
      out.patches.push_back(std::move(value));
    }
  }
  return out;
}

ScenarioAreas run_removal_scenarios(const SpeciesCatalog& catalog, const Landscape& landscape,
                                    const std::vector<InitialPatch>& patches,
                                    const std::vector<std::vector<Removal>>& scenarios,
                                    const EnsembleOptions& options) {
  validate_ensemble(catalog, landscape, patches, options);
  if (scenarios.empty()) throw std::invalid_argument("give at least one removal scenario");
  for (const auto& removals : scenarios) validate_removals(patches, removals);
  const std::size_t n = landscape.grid.cell_count();
  const auto horizon = static_cast<std::size_t>(options.horizon_years);
  const auto n_sims = static_cast<std::size_t>(options.n_sims);
  const unsigned n_threads = detail::resolve_threads(options.n_threads, n_sims);
  const EnsembleModels models(catalog, landscape, patches, options, n_threads);
  const std::size_t n_species = models.species_count();
  const std::size_t n_scenarios = scenarios.size();

  std::vector<std::size_t> variant_species;
  std::vector<SpeciesRemovals> variant_patches;
  std::vector<std::size_t> variant_of(n_scenarios * n_species);
  for (std::size_t k = 0; k < n_scenarios; ++k) {
    const auto removed = removed_by_species(models, patches, scenarios[k]);
    for (std::size_t s = 0; s < n_species; ++s) {
      std::size_t v = 0;
      while (v < variant_species.size() && !(variant_species[v] == s && variant_patches[v] == removed[s])) ++v;
      if (v == variant_species.size()) {
        variant_species.push_back(s);
        variant_patches.push_back(removed[s]);
      }
      variant_of[k * n_species + s] = v;
    }
  }
  const std::size_t n_variants = variant_species.size();
  const std::size_t words = (n + 63) / 64;

  ScenarioAreas out;
  out.n_sims = options.n_sims;
  out.horizon_years = options.horizon_years;
  out.n_scenarios = n_scenarios;
  out.species = models.species_keys();
  out.invaded_m2.assign(n_scenarios * n_sims * horizon, 0.0);
  out.invaded_m2_by_species.assign(out.invaded_m2.size() * n_species, 0.0);
  const double cell_area = landscape.grid.cell_area_m2();

  struct Worker {
    std::vector<SpeciesWorkspace> species;
    std::vector<std::uint8_t> occupancy;
    std::vector<std::uint8_t> removed;
    std::vector<std::uint64_t> bits;
    std::vector<std::uint32_t> cells;
  };
  std::vector<Worker> workers(n_threads);
  const Stream root(options.seed);

  models.run([&](std::size_t sim, unsigned w, const std::vector<SpeciesModel>& set) {
    Worker& wk = workers[w];
    if (wk.species.size() != n_species) {
      wk.species.resize(n_species);
      wk.occupancy.resize(horizon * n);
      wk.bits.resize(n_variants * horizon * words);
      wk.cells.resize(n_variants * horizon);
    }
    const Stream sim_stream = root.child(sim);
    for (std::size_t v = 0; v < n_variants; ++v) {
      const std::size_t s = variant_species[v];
      removal_mask(patches, variant_patches[v], n, wk.removed);
      detail::simulate_species(set[s], landscape, static_cast<int>(horizon), sim_stream.child(set[s].stream_id),
                               wk.removed, wk.species[s], wk.occupancy.data());
      for (std::size_t y = 0; y < horizon; ++y) {
        wk.cells[v * horizon + y] =
            pack_occupancy(wk.occupancy.data() + y * n, n, wk.bits.data() + (v * horizon + y) * words);
      }
    }
    for (std::size_t k = 0; k < n_scenarios; ++k) {
      const std::size_t* variant = variant_of.data() + k * n_species;
      for (std::size_t y = 0; y < horizon; ++y) {
        std::uint64_t invaded = 0;
        for (std::size_t i = 0; i < words; ++i) {
          std::uint64_t word = 0;
          for (std::size_t s = 0; s < n_species; ++s) word |= wk.bits[(variant[s] * horizon + y) * words + i];
          invaded += static_cast<std::uint64_t>(std::popcount(word));
        }
        const std::size_t row = (k * n_sims + sim) * horizon + y;
        out.invaded_m2[row] = cell_area * static_cast<double>(invaded);
        for (std::size_t s = 0; s < n_species; ++s) {
          out.invaded_m2_by_species[row * n_species + s] = cell_area * wk.cells[variant[s] * horizon + y];
        }
      }
    }
  });
  return out;
}

}
