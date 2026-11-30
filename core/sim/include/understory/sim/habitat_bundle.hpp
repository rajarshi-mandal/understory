#pragma once

#include <cstdint>
#include <map>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <vector>

#include "understory/sim/grid.hpp"
#include "understory/sim/local_model.hpp"
#include "understory/sim/species.hpp"

namespace understory::sim {

inline constexpr double kRiparianScaleM = 15.0;

struct HabitatBundle {
  std::string property_id;
  GridSpec grid;
  std::map<std::string, std::vector<float>, std::less<>> bands;

  [[nodiscard]] Landscape landscape(double riparian_scale_m = kRiparianScaleM) const;
};

HabitatBundle read_habitat_bundle(std::string_view sidecar_json, std::span<const std::uint8_t> npz);

HabitatBundle read_habitat_bundle(const std::string& path);

enum class HabitatSource { rules, sdm, best };

std::string_view habitat_source_name(HabitatSource source);
HabitatSource habitat_source_from_name(std::string_view name);

float sdm_establishment(float suitability, double reference_suitability);

struct SdmEvidence {
  double auc = 0.0;
  double auc_ci_low = 0.0;
  double rules_auc = 0.0;
};
using SdmEvidenceMap = std::map<std::string, SdmEvidence, std::less<>>;

SdmEvidenceMap read_sdm_evidence(std::string_view model_card_json);

bool learned_habitat_preferred(const SdmEvidence& evidence);

struct LearnedHabitat {
  HabitatBundle bundle;
  SdmEvidenceMap evidence;
};

struct PropertyLandscape {
  Landscape landscape;
  std::map<std::string, HabitatSource, std::less<>> species_sources;
};

PropertyLandscape property_landscape(const HabitatBundle& geodata, const LearnedHabitat* learned,
                                     const SpeciesCatalog& catalog, HabitatSource source,
                                     double riparian_scale_m = kRiparianScaleM);

struct PropertyData {
  std::string property_id;
  HabitatSource source = HabitatSource::best;
  Landscape landscape;
  std::map<std::string, HabitatSource, std::less<>> species_sources;
  SdmEvidenceMap evidence;
  HabitatBundle geodata;
};

PropertyData read_property(const std::string& data_dir, const std::string& property_id, const SpeciesCatalog& catalog,
                           std::optional<HabitatSource> source = std::nullopt,
                           double riparian_scale_m = kRiparianScaleM);

struct PatchImportOptions {
  std::string property_id;
  double default_point_area_m2 = 25.0;
};

std::vector<InitialPatch> patches_from_geojson(std::string_view geojson, const GridSpec& grid,
                                               const SpeciesCatalog& catalog, const PatchImportOptions& options = {});

std::vector<std::uint32_t> disc_cells(const GridSpec& grid, double x, double y, double area_m2);

}
