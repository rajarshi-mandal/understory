#pragma once

#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

#include "understory/sim/kernels.hpp"

namespace understory::sim {

struct DispersalChannel {
  std::string name;
  double propagules_per_adult = 0.0;
  double establishment_probability = 0.0;
  DispersalKernel kernel;
  bool water_borne = false;
  bool clonal = false;
};

struct SpeciesParams {
  std::string key;
  std::string scientific_name;
  int years_to_maturity = 1;
  double fecundity = 0.0;
  double seedling_survival = 0.0;
  double juvenile_survival = 0.0;
  double adult_survival = 0.0;
  double max_density_per_m2 = 0.0;
  double resprout_probability = 0.0;
  double resprout_probability_young = 0.0;
  std::optional<double> resprout_probability_treated;
  double sdm_reference_suitability = 0.0;
  std::vector<DispersalChannel> channels;

  [[nodiscard]] std::uint32_t capacity_per_cell(double cell_area_m2) const;
  void validate() const;
};

class Stream;

class SpeciesCatalog {
 public:
  static SpeciesCatalog from_json(std::string_view json_text);

  [[nodiscard]] SpeciesCatalog sample(const Stream& stream) const;

  void add(SpeciesParams species);

  [[nodiscard]] const SpeciesParams* find(std::string_view key) const;
  [[nodiscard]] const SpeciesParams& at(std::string_view key) const;
  [[nodiscard]] const std::vector<SpeciesParams>& all() const { return species_; }

 private:
  std::vector<SpeciesParams> species_;
  std::string json_;
};

}
