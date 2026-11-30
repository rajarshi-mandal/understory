#pragma once

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

namespace understory_bridge {

struct LocalRequest {
  double origin_x = 0.0;
  double origin_y = 0.0;
  double cell_m = 2.0;
  int width = 0;
  int height = 0;
  int horizon_years = 5;
  int n_sims = 200;
  std::uint64_t seed = 0;
  int n_threads = 0;
  bool attribution = true;
  int parameter_draws = 0;
  std::string species_params_json;

  void add_habitat(const std::string& species, const float* values, std::size_t count);
  void set_water(const float* values, std::size_t count);
  void add_patch(const std::string& id, const std::string& species, const std::uint32_t* cells, std::size_t count,
                 std::uint32_t adults_per_cell);
  void remove_patch(const std::string& id);
  void set_removal_method(const std::string& id, const std::string& method);

  std::vector<std::string> habitat_species;
  std::vector<std::vector<float>> habitat_values;
  std::vector<float> water;
  std::vector<std::string> patch_ids;
  std::vector<std::string> patch_species;
  std::vector<std::vector<std::uint32_t>> patch_cells;
  std::vector<std::uint32_t> patch_adults;
  std::vector<std::string> removed_patch_ids;
  std::vector<std::string> method_patch_ids;
  std::vector<std::string> method_names;
};

struct LocalResult {
  bool ok = false;
  std::string error;
  int years = 0;
  int n_sims = 0;
  std::size_t cells = 0;
  std::vector<std::string> species;
  std::vector<float> p_invaded;
  std::vector<double> expected_m2, se_m2, ci90_lo_m2, ci90_hi_m2;
  std::vector<float> species_p_invaded;
  std::vector<double> species_expected_m2, species_se_m2, species_ci90_lo_m2, species_ci90_hi_m2;
  std::vector<std::string> patch_ids;
  std::vector<double> patch_prevented_m2, patch_prevented_se_m2;
  std::vector<std::string> method_patch_ids, method_names;
};

LocalResult run_local(const LocalRequest& request);

struct RegionalRequest {
  int n_towns = 0;
  int link = 0;
  int horizon_years = 5;
  int n_sims = 4000;
  std::uint64_t seed = 0;
  int n_threads = 0;

  void set_infested(const std::uint8_t* flags, std::size_t count);
  void add_feature(const double* matrix, std::size_t count, int aggregate, int transform, double center, double scale,
                   double empty_value);
  void add_draw(const double* baseline, std::size_t n_baseline, const double* coefficients, std::size_t n_coefficients,
                const double* year_effects, std::size_t n_year_effects);

  std::vector<std::uint8_t> infested;
  std::vector<std::vector<double>> feature_matrices;
  std::vector<int> feature_aggregates;
  std::vector<int> feature_transforms;
  std::vector<double> feature_centers;
  std::vector<double> feature_scales;
  std::vector<double> feature_empty_values;
  std::vector<double> baseline;
  std::vector<double> coefficients;
  std::vector<double> year_effects;
};

struct RegionalResult {
  bool ok = false;
  std::string error;
  std::vector<double> p_infested_by_year;
  std::vector<double> next_year_mean, next_year_lo, next_year_hi;
  std::vector<double> infested_towns_mean, infested_towns_lo, infested_towns_hi;
};

RegionalResult run_regional(const RegionalRequest& request);

struct SceneResult {
  bool ok = false;
  std::string error;
  std::vector<std::string> habitat_species;
  std::vector<float> habitat;
  std::vector<float> water;
  std::vector<std::string> patch_ids;
  std::vector<std::string> patch_species;
  std::vector<std::uint32_t> patch_adults;
  std::vector<std::uint32_t> patch_offsets;
  std::vector<std::uint32_t> cells;
};

struct SceneRequest {
  int width = 400;
  int height = 400;
  double cell_m = 2.0;
  int patches_per_species = 3;
  std::uint64_t seed = 0;

  void add_species(const std::string& key);

  std::vector<std::string> species;
};

SceneResult synthetic_scene(const SceneRequest& request);

struct BundleResult {
  bool ok = false;
  std::string error;
  std::string property_id;
  std::string source;
  double origin_x = 0.0;
  double origin_y = 0.0;
  double cell_m = 0.0;
  int width = 0;
  int height = 0;
  std::vector<std::string> band_names;
  std::vector<float> bands;
  std::vector<std::string> habitat_species;
  std::vector<std::string> habitat_sources;
  std::vector<float> habitat;
  std::vector<float> water;
};

BundleResult read_habitat_bundle_bytes(const std::string& sidecar_json, const std::uint8_t* npz, std::size_t size,
                                       double riparian_scale_m);
BundleResult read_habitat_bundle_path(const std::string& path, double riparian_scale_m);

BundleResult read_property(const std::string& data_dir, const std::string& property_id, const std::string& source,
                           const std::string& species_params_json, double riparian_scale_m);

struct PatchesResult {
  bool ok = false;
  std::string error;
  std::vector<std::string> ids;
  std::vector<std::string> species;
  std::vector<std::uint32_t> adults_per_cell;
  std::vector<std::uint32_t> offsets;
  std::vector<std::uint32_t> cells;
};

PatchesResult patches_from_geojson(const std::string& geojson, double origin_x, double origin_y, double cell_m,
                                   int width, int height, const std::string& species_params_json,
                                   const std::string& property_id, double default_point_area_m2);

struct Coordinates {
  double first = 0.0;
  double second = 0.0;
};

Coordinates lonlat_to_epsg26986(double lon_deg, double lat_deg);
Coordinates epsg26986_to_lonlat(double x_m, double y_m);

std::string default_species_params();

std::string validate_species_params(const std::string& json);
std::vector<std::string> species_keys(const std::string& json);

}
