#include "understory/sim/habitat_bundle.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <numbers>
#include <stdexcept>

#include "npz.hpp"
#include "understory/sim/json.hpp"
#include "understory/sim/projection.hpp"

namespace understory::sim {

namespace {

constexpr std::string_view kSuitabilityPrefix = "suitability_";

[[noreturn]] void bad_bundle(const std::string& what) { throw std::invalid_argument("habitat bundle: " + what); }

GridSpec grid_from_sidecar(const Json& sidecar) {
  auto text = [&](std::string_view key) -> const std::string* {
    const Json* v = sidecar.find(key);
    return v != nullptr && v->is_string() ? &v->as_string() : nullptr;
  };
  if (const std::string* crs = text("crs"); crs == nullptr || *crs != "EPSG:26986") {
    bad_bundle("crs must be EPSG:26986");
  }
  if (const std::string* corner = text("origin_corner"); corner != nullptr && *corner != "upper_left") {
    bad_bundle("origin_corner must be upper_left");
  }
  if (const std::string* rows = text("row_order"); rows != nullptr && *rows != "north_to_south") {
    bad_bundle("row_order must be north_to_south");
  }
  const Json::Array& origin = sidecar.at("origin").as_array();
  if (origin.size() != 2) bad_bundle("origin must be [x0, y0]");
  GridSpec grid;
  grid.origin_x = origin[0].as_number();
  grid.origin_y = origin[1].as_number();
  grid.cell_m = sidecar.at("cell_m").as_number();
  grid.width = static_cast<int>(sidecar.at("width").as_number());
  grid.height = static_cast<int>(sidecar.at("height").as_number());
  grid.validate();
  return grid;
}

std::vector<std::uint8_t> read_file(const std::string& path) {
  std::ifstream file(path, std::ios::binary);
  if (!file) throw std::invalid_argument("cannot open " + path);
  return {std::istreambuf_iterator<char>(file), std::istreambuf_iterator<char>()};
}

bool contains(const std::vector<std::vector<std::array<double, 2>>>& rings, double x, double y) {
  bool inside = false;
  for (const auto& ring : rings) {
    for (std::size_t i = 0, j = ring.size() - 1; i < ring.size(); j = i++) {
      const auto& a = ring[i];
      const auto& b = ring[j];
      if ((a[1] > y) != (b[1] > y) && x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]) inside = !inside;
    }
  }
  return inside;
}

std::size_t cell_of(const GridSpec& grid, double x, double y, const std::string& what) {
  const double col = std::floor((x - grid.origin_x) / grid.cell_m);
  const double row = std::floor((grid.origin_y - y) / grid.cell_m);
  if (!(col >= 0 && row >= 0 && col < grid.width && row < grid.height)) {
    throw std::invalid_argument(what + " lies outside the grid");
  }
  return static_cast<std::size_t>(row) * static_cast<std::size_t>(grid.width) + static_cast<std::size_t>(col);
}

void rasterize(const std::vector<std::vector<std::array<double, 2>>>& rings, const GridSpec& grid,
               std::vector<std::uint32_t>& cells) {
  double min_x = INFINITY, max_x = -INFINITY, min_y = INFINITY, max_y = -INFINITY;
  for (const auto& p : rings.front()) {
    min_x = std::min(min_x, p[0]);
    max_x = std::max(max_x, p[0]);
    min_y = std::min(min_y, p[1]);
    max_y = std::max(max_y, p[1]);
  }
  const int c0 = std::max(0, static_cast<int>(std::floor((min_x - grid.origin_x) / grid.cell_m)));
  const int c1 = std::min(grid.width - 1, static_cast<int>(std::floor((max_x - grid.origin_x) / grid.cell_m)));
  const int r0 = std::max(0, static_cast<int>(std::floor((grid.origin_y - max_y) / grid.cell_m)));
  const int r1 = std::min(grid.height - 1, static_cast<int>(std::floor((grid.origin_y - min_y) / grid.cell_m)));
  for (int r = r0; r <= r1; ++r) {
    for (int c = c0; c <= c1; ++c) {
      if (contains(rings, grid.cell_center_x(c), grid.cell_center_y(r))) {
        cells.push_back(static_cast<std::uint32_t>(r * grid.width + c));
      }
    }
  }
}

std::vector<std::vector<std::array<double, 2>>> project_rings(const Json& polygon) {
  std::vector<std::vector<std::array<double, 2>>> rings;
  for (const Json& ring : polygon.as_array()) {
    auto& projected = rings.emplace_back();
    for (const Json& position : ring.as_array()) {
      const auto& lonlat = position.as_array();
      if (lonlat.size() < 2) throw std::invalid_argument("GeoJSON position needs lon and lat");
      projected.push_back(lonlat_to_epsg26986(lonlat[0].as_number(), lonlat[1].as_number()));
    }
    if (projected.size() < 4) throw std::invalid_argument("GeoJSON polygon ring needs at least 4 positions");
  }
  if (rings.empty()) throw std::invalid_argument("GeoJSON polygon has no rings");
  return rings;
}

}

Landscape HabitatBundle::landscape(double riparian_scale_m) const {
  if (!(riparian_scale_m > 0.0)) throw std::invalid_argument("riparian_scale_m must be positive");
  Landscape out;
  out.grid = grid;
  for (const auto& [name, values] : bands) {
    if (!name.starts_with(kSuitabilityPrefix)) continue;
    std::vector<float> habitat(values.size());
    std::transform(values.begin(), values.end(), habitat.begin(),
                   [](float h) { return std::isnan(h) ? 0.0f : std::clamp(h, 0.0f, 1.0f); });
    out.habitat.emplace(name.substr(kSuitabilityPrefix.size()), std::move(habitat));
  }
  if (const auto it = bands.find("dist_water_m"); it != bands.end()) {
    out.water.resize(it->second.size());
    std::transform(it->second.begin(), it->second.end(), out.water.begin(), [&](float d) {
      return static_cast<float>(std::exp(-std::max(0.0, static_cast<double>(d)) / riparian_scale_m));
    });
  }
  return out;
}

HabitatBundle read_habitat_bundle(std::string_view sidecar_json, std::span<const std::uint8_t> npz) {
  Json sidecar;
  try {
    sidecar = Json::parse(sidecar_json);
  } catch (const JsonError& e) {
    bad_bundle(std::string("sidecar JSON: ") + e.what());
  }
  HabitatBundle bundle;
  try {
    bundle.grid = grid_from_sidecar(sidecar);
    if (const Json* id = sidecar.find("property_id"); id != nullptr && id->is_string()) {
      bundle.property_id = id->as_string();
    }
  } catch (const JsonError& e) {
    bad_bundle(std::string("sidecar: ") + e.what());
  }

  std::map<std::string, detail::NpyArray> arrays = detail::read_npz(npz);
  std::vector<std::string> names;
  if (const Json* listed = sidecar.find("bands"); listed != nullptr && listed->is_array()) {
    for (const Json& band : listed->as_array()) names.push_back(band.at("name").as_string());
  } else {
    for (const auto& [name, array] : arrays) names.push_back(name);
  }
  const std::vector<std::size_t> expected = {static_cast<std::size_t>(bundle.grid.height),
                                             static_cast<std::size_t>(bundle.grid.width)};
  for (const std::string& name : names) {
    const auto it = arrays.find(name);
    if (it == arrays.end()) bad_bundle("band \"" + name + "\" is listed in the sidecar but missing from the npz");
    if (it->second.shape != expected) bad_bundle("band \"" + name + "\" is not height x width");
    bundle.bands.emplace(name, std::move(it->second.values));
  }
  return bundle;
}

HabitatBundle read_habitat_bundle(const std::string& path) {
  std::string stem = path;
  for (const std::string_view suffix : {".json", ".npz"}) {
    if (stem.ends_with(suffix)) stem.resize(stem.size() - suffix.size());
  }
  const std::vector<std::uint8_t> sidecar = read_file(stem + ".json");
  const std::vector<std::uint8_t> npz = read_file(stem + ".npz");
  return read_habitat_bundle(std::string_view(reinterpret_cast<const char*>(sidecar.data()), sidecar.size()), npz);
}

std::string_view habitat_source_name(HabitatSource source) {
  switch (source) {
    case HabitatSource::rules: return "rules";
    case HabitatSource::sdm: return "sdm";
    case HabitatSource::best: return "best";
  }
  throw std::logic_error("unknown habitat source");
}

HabitatSource habitat_source_from_name(std::string_view name) {
  for (const HabitatSource source : {HabitatSource::rules, HabitatSource::sdm, HabitatSource::best}) {
    if (name == habitat_source_name(source)) return source;
  }
  throw std::invalid_argument("habitat source must be \"best\", \"sdm\" or \"rules\", not \"" + std::string(name) +
                              "\"");
}

float sdm_establishment(float suitability, double reference_suitability) {
  if (!(suitability > 0.0f)) return 0.0f;
  if (suitability >= 1.0f) return 1.0f;
  const double rate = -std::log1p(-static_cast<double>(suitability));
  const double reference = -std::log1p(-reference_suitability);
  return static_cast<float>(std::min(1.0, rate / reference));
}

SdmEvidenceMap read_sdm_evidence(std::string_view model_card_json) {
  SdmEvidenceMap out;
  try {
    const Json card = Json::parse(model_card_json);
    for (const Json::Member& species : card.at("validation").at("metrics").as_object()) {
      const Json& models = species.value.at("models");
      const Json& learned = models.at("ensemble");
      const Json::Array& interval = learned.at("ci95").at("auc").as_array();
      if (interval.size() != 2) throw JsonError(species.key + ": ci95.auc must be [low, high]");
      out.emplace(species.key, SdmEvidence{learned.at("pooled").at("auc").as_number(), interval[0].as_number(),
                                           models.at("rules").at("pooled").at("auc").as_number()});
    }
  } catch (const JsonError& e) {
    throw std::invalid_argument(std::string("SDM model card: ") + e.what());
  }
  return out;
}

bool learned_habitat_preferred(const SdmEvidence& evidence) {
  return evidence.auc_ci_low > 0.5 && evidence.auc > evidence.rules_auc;
}

PropertyLandscape property_landscape(const HabitatBundle& geodata, const LearnedHabitat* learned,
                                     const SpeciesCatalog& catalog, HabitatSource source, double riparian_scale_m) {
  PropertyLandscape out{geodata.landscape(riparian_scale_m), {}};
  Landscape& land = out.landscape;
  if (source != HabitatSource::rules) {
    const std::string name(habitat_source_name(source));
    if (learned == nullptr) throw std::invalid_argument("the " + name + " habitat source needs a learned (SDM) bundle");
    if (source == HabitatSource::best && learned->evidence.empty()) {
      throw std::invalid_argument("the best habitat source needs the SDM model card's held-out evidence");
    }
    const GridSpec& a = geodata.grid;
    const GridSpec& b = learned->bundle.grid;
    if (a.origin_x != b.origin_x || a.origin_y != b.origin_y || a.cell_m != b.cell_m || a.width != b.width ||
        a.height != b.height) {
      throw std::invalid_argument("the SDM bundle's grid differs from the habitat bundle's");
    }
    if (source == HabitatSource::sdm) land.habitat.clear();
    constexpr std::string_view kPrefix = "suit_";
    for (const auto& [band, values] : learned->bundle.bands) {
      if (!band.starts_with(kPrefix)) continue;
      const std::string species = band.substr(kPrefix.size());
      const SpeciesParams* params = catalog.find(species);
      if (params == nullptr) continue;
      if (source == HabitatSource::best) {
        const auto evidence = learned->evidence.find(species);
        if (evidence == learned->evidence.end() || !learned_habitat_preferred(evidence->second)) continue;
      }
      if (!(params->sdm_reference_suitability > 0.0)) {
        throw std::invalid_argument("species \"" + species + "\" has no habitat.sdm_reference_suitability");
      }
      std::vector<float> habitat(values.size());
      std::transform(values.begin(), values.end(), habitat.begin(),
                     [&](float s) { return sdm_establishment(s, params->sdm_reference_suitability); });
      land.habitat.insert_or_assign(species, std::move(habitat));
      out.species_sources.emplace(species, HabitatSource::sdm);
    }
  }
  for (const auto& [species, layer] : land.habitat) out.species_sources.try_emplace(species, HabitatSource::rules);
  return out;
}

PropertyData read_property(const std::string& data_dir, const std::string& property_id, const SpeciesCatalog& catalog,
                           std::optional<HabitatSource> source, double riparian_scale_m) {
  const std::string learned_stem = data_dir + "/habitat_sdm/" + property_id;
  const std::string model_card = data_dir + "/habitat_sdm/model_card.json";
  const bool have_learned = std::filesystem::exists(learned_stem + ".npz");
  const bool have_card = std::filesystem::exists(model_card);
  PropertyData out;
  out.property_id = property_id;
  out.source = source.value_or(!have_learned ? HabitatSource::rules
                                             : (have_card ? HabitatSource::best : HabitatSource::sdm));
  out.geodata = read_habitat_bundle(data_dir + "/habitat/" + property_id);
  std::optional<LearnedHabitat> learned;
  if (out.source != HabitatSource::rules) {
    learned.emplace();
    learned->bundle = read_habitat_bundle(learned_stem);
    if (have_card || out.source == HabitatSource::best) {
      const std::vector<std::uint8_t> text = read_file(model_card);
      learned->evidence = read_sdm_evidence(std::string_view(reinterpret_cast<const char*>(text.data()), text.size()));
    }
    out.evidence = learned->evidence;
  }
  PropertyLandscape inputs = property_landscape(out.geodata, learned ? &*learned : nullptr, catalog, out.source,
                                                riparian_scale_m);
  out.landscape = std::move(inputs.landscape);
  out.species_sources = std::move(inputs.species_sources);
  return out;
}

std::vector<std::uint32_t> disc_cells(const GridSpec& grid, double x, double y, double area_m2) {
  grid.validate();
  const double radius = std::sqrt(std::max(area_m2, 0.0) / std::numbers::pi);
  const std::size_t home = cell_of(grid, x, y, "point (" + std::to_string(x) + ", " + std::to_string(y) + ")");
  const int row = static_cast<int>(home / static_cast<std::size_t>(grid.width));
  const int col = static_cast<int>(home % static_cast<std::size_t>(grid.width));
  const int reach = static_cast<int>(std::ceil(radius / grid.cell_m)) + 1;
  std::vector<std::uint32_t> cells;
  for (int r = std::max(0, row - reach); r <= std::min(grid.height - 1, row + reach); ++r) {
    for (int c = std::max(0, col - reach); c <= std::min(grid.width - 1, col + reach); ++c) {
      const double dx = grid.cell_center_x(c) - x;
      const double dy = grid.cell_center_y(r) - y;
      if (dx * dx + dy * dy <= radius * radius || (r == row && c == col)) {
        cells.push_back(static_cast<std::uint32_t>(r * grid.width + c));
      }
    }
  }
  return cells;
}

std::vector<InitialPatch> patches_from_geojson(std::string_view geojson, const GridSpec& grid,
                                               const SpeciesCatalog& catalog, const PatchImportOptions& options) {
  grid.validate();
  Json root;
  try {
    root = Json::parse(geojson);
  } catch (const JsonError& e) {
    throw std::invalid_argument(std::string("patch GeoJSON: ") + e.what());
  }
  std::vector<InitialPatch> patches;
  try {
    for (const Json& feature : root.at("features").as_array()) {
      const Json& props = feature.at("properties");
      const Json* property_id = props.find("property_id");
      if (!options.property_id.empty() &&
          (property_id == nullptr || !property_id->is_string() || property_id->as_string() != options.property_id)) {
        continue;
      }
      if (const Json* status = props.find("status"); status != nullptr && status->is_string() &&
                                                      status->as_string() == "cleared") {
        continue;
      }
      InitialPatch patch;
      const Json* id = props.find("id");
      patch.id = id != nullptr && id->is_string() ? id->as_string() : feature.at("id").as_string();
      patch.species = props.at("species").as_string();
      const SpeciesParams* species = catalog.find(patch.species);
      if (species == nullptr) {
        throw std::invalid_argument("patch \"" + patch.id + "\": unknown species \"" + patch.species + "\"");
      }
      patch.adults_per_cell = species->capacity_per_cell(grid.cell_area_m2());

      const Json& geometry = feature.at("geometry");
      const std::string& type = geometry.at("type").as_string();
      const Json& coordinates = geometry.at("coordinates");
      if (type == "Point") {
        const auto& lonlat = coordinates.as_array();
        if (lonlat.size() < 2) throw std::invalid_argument("patch \"" + patch.id + "\": Point needs lon and lat");
        const auto [x, y] = lonlat_to_epsg26986(lonlat[0].as_number(), lonlat[1].as_number());
        cell_of(grid, x, y, "patch \"" + patch.id + "\"");
        const Json* area = props.find("area_m2");
        const double area_m2 = area != nullptr && area->is_number() ? area->as_number() : options.default_point_area_m2;
        patch.cells = disc_cells(grid, x, y, area_m2);
      } else if (type == "Polygon" || type == "MultiPolygon") {
        std::vector<Json> polygons;
        if (type == "Polygon") {
          polygons.push_back(coordinates);
        } else {
          polygons = coordinates.as_array();
        }
        for (const Json& polygon : polygons) {
          const auto rings = project_rings(polygon);
          rasterize(rings, grid, patch.cells);
          if (patch.cells.empty()) {
            patch.cells.push_back(
                static_cast<std::uint32_t>(cell_of(grid, rings[0][0][0], rings[0][0][1], "patch \"" + patch.id + "\"")));
          }
        }
        std::sort(patch.cells.begin(), patch.cells.end());
        patch.cells.erase(std::unique(patch.cells.begin(), patch.cells.end()), patch.cells.end());
      } else {
        throw std::invalid_argument("patch \"" + patch.id + "\": unsupported geometry " + type);
      }
      patches.push_back(std::move(patch));
    }
  } catch (const JsonError& e) {
    throw std::invalid_argument(std::string("patch GeoJSON: ") + e.what());
  }
  return patches;
}

}
