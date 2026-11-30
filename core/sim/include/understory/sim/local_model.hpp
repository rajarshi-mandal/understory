#pragma once

#include <cstdint>
#include <functional>
#include <map>
#include <string>
#include <string_view>
#include <vector>

#include "understory/sim/grid.hpp"
#include "understory/sim/species.hpp"

namespace understory::sim {

struct Landscape {
  GridSpec grid;
  std::map<std::string, std::vector<float>, std::less<>> habitat;
  std::vector<float> water;

  void validate() const;
};

enum class RemovalMethod {
  cut,
  pull,
  treat,
};

std::string_view removal_method_name(RemovalMethod method);
RemovalMethod removal_method_from_name(std::string_view name);

struct Removal {
  std::string patch_id;
  RemovalMethod method = RemovalMethod::cut;

  Removal(std::string id, RemovalMethod how = RemovalMethod::cut) : patch_id(std::move(id)), method(how) {}
};

struct InitialPatch {
  std::string id;
  std::string species;
  std::vector<std::uint32_t> cells;
  std::uint32_t adults_per_cell = 1;
};

struct EnsembleOptions {
  int horizon_years = 5;
  int n_sims = 200;
  std::uint64_t seed = 0;
  int n_threads = 0;
  int parameter_draws = 0;
};

struct LocalForecastOptions : EnsembleOptions {
  std::vector<std::string> removed_patch_ids;
  std::map<std::string, RemovalMethod, std::less<>> removal_methods;
  bool attribution = true;
};

struct InvasionSummary {
  std::vector<float> p_invaded;
  double expected_m2 = 0.0;
  double se_m2 = 0.0;
  double ci90_lo_m2 = 0.0;
  double ci90_hi_m2 = 0.0;
};

struct LocalForecastYear {
  int year = 0;
  InvasionSummary all_species;
  std::vector<InvasionSummary> by_species;
};

struct PatchValue {
  std::string id;
  std::string species;
  RemovalMethod method = RemovalMethod::cut;
  bool removed = false;
  std::vector<double> prevented_m2;
  std::vector<double> prevented_se_m2;
};

struct LocalForecast {
  GridSpec grid;
  int n_sims = 0;
  std::vector<std::string> species;
  std::vector<LocalForecastYear> years;
  std::vector<PatchValue> patches;
};

LocalForecast run_local_forecast(const SpeciesCatalog& catalog, const Landscape& landscape,
                                 const std::vector<InitialPatch>& patches, const LocalForecastOptions& options);

struct ScenarioAreas {
  int n_sims = 0;
  int horizon_years = 0;
  std::size_t n_scenarios = 0;
  std::vector<std::string> species;
  std::vector<double> invaded_m2;
  std::vector<double> invaded_m2_by_species;
};

ScenarioAreas run_removal_scenarios(const SpeciesCatalog& catalog, const Landscape& landscape,
                                    const std::vector<InitialPatch>& patches,
                                    const std::vector<std::vector<Removal>>& scenarios,
                                    const EnsembleOptions& options);

}
