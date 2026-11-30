#include "understory_bridge.hpp"

#include <exception>
#include <map>
#include <optional>

#include "understory/sim.hpp"
#include "understory/sim/default_params.hpp"

namespace understory_bridge {

namespace sim = understory::sim;

namespace {

template <class Result, class Fn>
Result guarded(Fn&& fn) {
  Result result;
  try {
    fn(result);
    result.ok = true;
  } catch (const std::exception& e) {
    result = Result{};
    result.error = e.what();
  } catch (...) {
    result = Result{};
    result.error = "unknown error in understory_sim";
  }
  return result;
}

void append_summary(const sim::InvasionSummary& s, std::vector<float>& maps, std::vector<double>& expected,
                    std::vector<double>& se, std::vector<double>& lo, std::vector<double>& hi) {
  maps.insert(maps.end(), s.p_invaded.begin(), s.p_invaded.end());
  expected.push_back(s.expected_m2);
  se.push_back(s.se_m2);
  lo.push_back(s.ci90_lo_m2);
  hi.push_back(s.ci90_hi_m2);
}

}

void LocalRequest::add_habitat(const std::string& species, const float* values, std::size_t count) {
  habitat_species.push_back(species);
  habitat_values.emplace_back(values, values + count);
}

void LocalRequest::set_water(const float* values, std::size_t count) { water.assign(values, values + count); }

void LocalRequest::add_patch(const std::string& id, const std::string& species, const std::uint32_t* cells,
                             std::size_t count, std::uint32_t adults_per_cell) {
  patch_ids.push_back(id);
  patch_species.push_back(species);
  patch_cells.emplace_back(cells, cells + count);
  patch_adults.push_back(adults_per_cell);
}

void LocalRequest::remove_patch(const std::string& id) { removed_patch_ids.push_back(id); }

void LocalRequest::set_removal_method(const std::string& id, const std::string& method) {
  method_patch_ids.push_back(id);
  method_names.push_back(method);
}

LocalResult run_local(const LocalRequest& request) {
  return guarded<LocalResult>([&](LocalResult& out) {
    sim::Landscape land;
    land.grid = sim::GridSpec{request.origin_x, request.origin_y, request.cell_m, request.width, request.height};
    for (std::size_t i = 0; i < request.habitat_species.size(); ++i) {
      land.habitat.emplace(request.habitat_species[i], request.habitat_values[i]);
    }
    land.water = request.water;
    std::vector<sim::InitialPatch> patches;
    for (std::size_t i = 0; i < request.patch_ids.size(); ++i) {
      patches.push_back({request.patch_ids[i], request.patch_species[i], request.patch_cells[i], request.patch_adults[i]});
    }
    sim::LocalForecastOptions options;
    options.horizon_years = request.horizon_years;
    options.n_sims = request.n_sims;
    options.seed = request.seed;
    options.n_threads = request.n_threads;
    options.attribution = request.attribution;
    options.parameter_draws = request.parameter_draws;
    options.removed_patch_ids = request.removed_patch_ids;
    for (std::size_t i = 0; i < request.method_patch_ids.size(); ++i) {
      options.removal_methods.insert_or_assign(request.method_patch_ids[i],
                                               sim::removal_method_from_name(request.method_names[i]));
    }

    const sim::SpeciesCatalog catalog = sim::SpeciesCatalog::from_json(request.species_params_json);
    const sim::LocalForecast f = sim::run_local_forecast(catalog, land, patches, options);

    out.years = static_cast<int>(f.years.size());
    out.n_sims = f.n_sims;
    out.cells = f.grid.cell_count();
    out.species = f.species;
    for (const auto& y : f.years) {
      append_summary(y.all_species, out.p_invaded, out.expected_m2, out.se_m2, out.ci90_lo_m2, out.ci90_hi_m2);
    }
    for (std::size_t s = 0; s < f.species.size(); ++s) {
      for (const auto& y : f.years) {
        append_summary(y.by_species[s], out.species_p_invaded, out.species_expected_m2, out.species_se_m2,
                       out.species_ci90_lo_m2, out.species_ci90_hi_m2);
      }
    }
    for (const auto& v : f.patches) {
      out.method_patch_ids.push_back(v.id);
      out.method_names.emplace_back(sim::removal_method_name(v.method));
      if (v.removed) continue;
      out.patch_ids.push_back(v.id);
      out.patch_prevented_m2.insert(out.patch_prevented_m2.end(), v.prevented_m2.begin(), v.prevented_m2.end());
      out.patch_prevented_se_m2.insert(out.patch_prevented_se_m2.end(), v.prevented_se_m2.begin(),
                                       v.prevented_se_m2.end());
    }
  });
}

void RegionalRequest::set_infested(const std::uint8_t* flags, std::size_t count) {
  infested.assign(flags, flags + count);
}

void RegionalRequest::add_feature(const double* matrix, std::size_t count, int aggregate, int transform, double center,
                                  double scale, double empty_value) {
  feature_matrices.emplace_back(matrix, matrix + count);
  feature_aggregates.push_back(aggregate);
  feature_transforms.push_back(transform);
  feature_centers.push_back(center);
  feature_scales.push_back(scale);
  feature_empty_values.push_back(empty_value);
}

void RegionalRequest::add_draw(const double* draw_baseline, std::size_t n_baseline, const double* draw_coefficients,
                               std::size_t n_coefficients, const double* draw_year_effects,
                               std::size_t n_year_effects) {
  baseline.insert(baseline.end(), draw_baseline, draw_baseline + n_baseline);
  coefficients.insert(coefficients.end(), draw_coefficients, draw_coefficients + n_coefficients);
  year_effects.insert(year_effects.end(), draw_year_effects, draw_year_effects + n_year_effects);
}

RegionalResult run_regional(const RegionalRequest& request) {
  return guarded<RegionalResult>([&](RegionalResult& out) {
    sim::RegionalModelInput in;
    in.n_towns = request.n_towns;
    in.infested = request.infested;
    for (std::size_t k = 0; k < request.feature_matrices.size(); ++k) {
      sim::PressureFeature f;
      f.matrix = request.feature_matrices[k];
      f.aggregate = request.feature_aggregates[k] == 1 ? sim::PressureAggregate::min : sim::PressureAggregate::sum;
      f.transform = static_cast<sim::PressureTransform>(request.feature_transforms[k]);
      f.center = request.feature_centers[k];
      f.scale = request.feature_scales[k];
      f.empty_value = request.feature_empty_values[k];
      in.features.push_back(std::move(f));
    }
    in.baseline = request.baseline;
    in.coefficients = request.coefficients;
    in.year_effects = request.year_effects;
    in.link = static_cast<sim::HazardLink>(request.link);
    sim::RegionalOptions options;
    options.horizon_years = request.horizon_years;
    options.n_sims = request.n_sims;
    options.seed = request.seed;
    options.n_threads = request.n_threads;
    const sim::RegionalForecast f = sim::run_regional_forecast(in, options);
    out.p_infested_by_year = f.p_infested_by_year;
    out.next_year_mean = f.next_year_mean;
    out.next_year_lo = f.next_year_lo;
    out.next_year_hi = f.next_year_hi;
    out.infested_towns_mean = f.infested_towns_mean;
    out.infested_towns_lo = f.infested_towns_lo;
    out.infested_towns_hi = f.infested_towns_hi;
  });
}

void SceneRequest::add_species(const std::string& key) { species.push_back(key); }

SceneResult synthetic_scene(const SceneRequest& request) {
  return guarded<SceneResult>([&](SceneResult& out) {
    const sim::SyntheticScene scene = sim::make_synthetic_scene(
        sim::GridSpec{0.0, 0.0, request.cell_m, request.width, request.height}, request.species,
        request.patches_per_species, request.seed);
    for (const auto& [key, layer] : scene.landscape.habitat) {
      out.habitat_species.push_back(key);
      out.habitat.insert(out.habitat.end(), layer.begin(), layer.end());
    }
    out.water = scene.landscape.water;
    out.patch_offsets.push_back(0);
    for (const auto& p : scene.patches) {
      out.patch_ids.push_back(p.id);
      out.patch_species.push_back(p.species);
      out.patch_adults.push_back(p.adults_per_cell);
      out.cells.insert(out.cells.end(), p.cells.begin(), p.cells.end());
      out.patch_offsets.push_back(static_cast<std::uint32_t>(out.cells.size()));
    }
  });
}

namespace {

void fill(BundleResult& out, const sim::HabitatBundle& geodata, const sim::Landscape& land, sim::HabitatSource source,
          const std::map<std::string, sim::HabitatSource, std::less<>>& species_sources) {
  out.property_id = geodata.property_id;
  out.source = std::string(sim::habitat_source_name(source));
  out.origin_x = geodata.grid.origin_x;
  out.origin_y = geodata.grid.origin_y;
  out.cell_m = geodata.grid.cell_m;
  out.width = geodata.grid.width;
  out.height = geodata.grid.height;
  for (const auto& [name, values] : geodata.bands) {
    out.band_names.push_back(name);
    out.bands.insert(out.bands.end(), values.begin(), values.end());
  }
  for (const auto& [species, values] : land.habitat) {
    out.habitat_species.push_back(species);
    const auto chosen = species_sources.find(species);
    out.habitat_sources.emplace_back(
        sim::habitat_source_name(chosen == species_sources.end() ? sim::HabitatSource::rules : chosen->second));
    out.habitat.insert(out.habitat.end(), values.begin(), values.end());
  }
  out.water = land.water;
}

void fill(BundleResult& out, const sim::HabitatBundle& bundle, double riparian_scale_m) {
  fill(out, bundle, bundle.landscape(riparian_scale_m), sim::HabitatSource::rules, {});
}

}

BundleResult read_habitat_bundle_bytes(const std::string& sidecar_json, const std::uint8_t* npz, std::size_t size,
                                       double riparian_scale_m) {
  return guarded<BundleResult>([&](BundleResult& out) {
    fill(out, sim::read_habitat_bundle(sidecar_json, std::span<const std::uint8_t>(npz, size)), riparian_scale_m);
  });
}

BundleResult read_habitat_bundle_path(const std::string& path, double riparian_scale_m) {
  return guarded<BundleResult>(
      [&](BundleResult& out) { fill(out, sim::read_habitat_bundle(path), riparian_scale_m); });
}

BundleResult read_property(const std::string& data_dir, const std::string& property_id, const std::string& source,
                           const std::string& species_params_json, double riparian_scale_m) {
  return guarded<BundleResult>([&](BundleResult& out) {
    const std::optional<sim::HabitatSource> chosen =
        source.empty() ? std::nullopt : std::optional(sim::habitat_source_from_name(source));
    const sim::SpeciesCatalog catalog = sim::SpeciesCatalog::from_json(species_params_json);
    const sim::PropertyData data = sim::read_property(data_dir, property_id, catalog, chosen, riparian_scale_m);
    fill(out, data.geodata, data.landscape, data.source, data.species_sources);
  });
}

PatchesResult patches_from_geojson(const std::string& geojson, double origin_x, double origin_y, double cell_m,
                                   int width, int height, const std::string& species_params_json,
                                   const std::string& property_id, double default_point_area_m2) {
  return guarded<PatchesResult>([&](PatchesResult& out) {
    sim::PatchImportOptions options;
    options.property_id = property_id;
    options.default_point_area_m2 = default_point_area_m2;
    const sim::SpeciesCatalog catalog = sim::SpeciesCatalog::from_json(species_params_json);
    out.offsets.push_back(0);
    for (const auto& p : sim::patches_from_geojson(geojson, sim::GridSpec{origin_x, origin_y, cell_m, width, height},
                                                   catalog, options)) {
      out.ids.push_back(p.id);
      out.species.push_back(p.species);
      out.adults_per_cell.push_back(p.adults_per_cell);
      out.cells.insert(out.cells.end(), p.cells.begin(), p.cells.end());
      out.offsets.push_back(static_cast<std::uint32_t>(out.cells.size()));
    }
  });
}

Coordinates lonlat_to_epsg26986(double lon_deg, double lat_deg) {
  const auto [x, y] = sim::lonlat_to_epsg26986(lon_deg, lat_deg);
  return {x, y};
}

Coordinates epsg26986_to_lonlat(double x_m, double y_m) {
  const auto [lon, lat] = sim::epsg26986_to_lonlat(x_m, y_m);
  return {lon, lat};
}

std::string default_species_params() { return std::string(sim::default_species_params_json()); }

std::string validate_species_params(const std::string& json) {
  try {
    (void)sim::SpeciesCatalog::from_json(json);
    return {};
  } catch (const std::exception& e) {
    return e.what();
  }
}

std::vector<std::string> species_keys(const std::string& json) {
  std::vector<std::string> keys;
  try {
    const sim::SpeciesCatalog catalog = sim::SpeciesCatalog::from_json(json);
    for (const auto& s : catalog.all()) keys.push_back(s.key);
  } catch (const std::exception&) {
    keys.clear();
  }
  return keys;
}

}
