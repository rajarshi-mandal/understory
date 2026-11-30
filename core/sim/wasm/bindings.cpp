#include <emscripten/bind.h>
#include <emscripten/val.h>

#include "understory/sim.hpp"
#include "understory/sim/default_params.hpp"

using emscripten::val;
using namespace understory::sim;

namespace {

template <class Fn>
val guarded(Fn&& fn) {
  std::string message;
  try {
    return fn();
  } catch (const std::exception& e) {
    message = e.what();
  } catch (...) {
    message = "unknown error in understory_sim";
  }
  val::global("Error").new_(message).throw_();
}

bool has(const val& obj, const char* key) {
  return obj.hasOwnProperty(key) && !obj[key].isUndefined() && !obj[key].isNull();
}

template <class T>
T get(const val& obj, const char* key, T fallback) {
  return has(obj, key) ? obj[key].as<T>() : fallback;
}

val require(const val& obj, const char* key) {
  if (!has(obj, key)) throw std::invalid_argument(std::string("missing field \"") + key + "\"");
  return obj[key];
}

std::vector<std::string> object_keys(const val& obj) {
  return emscripten::vecFromJSArray<std::string>(val::global("Object").call<val>("keys", obj));
}

template <class T>
std::vector<T> numbers(const val& array) {
  return emscripten::convertJSArrayToNumberVector<T>(array);
}

template <class T>
val typed_array(const char* type, const std::vector<T>& v) {
  return val::global(type).new_(emscripten::typed_memory_view(v.size(), v.data()));
}

GridSpec grid_from(const val& g) {
  const std::vector<double> origin = numbers<double>(require(g, "origin"));
  if (origin.size() != 2) throw std::invalid_argument("grid.origin must be [x0, y0]");
  GridSpec grid{origin[0], origin[1], require(g, "cell_m").as<double>(), require(g, "width").as<int>(),
                require(g, "height").as<int>()};
  grid.validate();
  return grid;
}

val grid_to(const GridSpec& g) {
  val out = val::object();
  out.set("crs", std::string("EPSG:26986"));
  val origin = val::array();
  origin.call<void>("push", g.origin_x, g.origin_y);
  out.set("origin", origin);
  out.set("cell_m", g.cell_m);
  out.set("width", g.width);
  out.set("height", g.height);
  return out;
}

std::vector<float> layer(const val& v, const GridSpec& g, const std::string& name) {
  std::vector<float> out = numbers<float>(v);
  if (out.size() != g.cell_count()) throw std::invalid_argument(name + " must have width * height values");
  return out;
}

SpeciesCatalog catalog_from(const val& request) {
  static const SpeciesCatalog shipped = SpeciesCatalog::from_json(default_species_params_json());
  if (!has(request, "species_params_json")) return shipped;
  return SpeciesCatalog::from_json(request["species_params_json"].as<std::string>());
}

val ci90(double lo, double hi) {
  val a = val::array();
  a.call<void>("push", lo, hi);
  return a;
}

val summary_to(const InvasionSummary& s) {
  val out = val::object();
  out.set("p_invaded", typed_array("Float32Array", s.p_invaded));
  out.set("expected_invaded_m2", s.expected_m2);
  out.set("se_m2", s.se_m2);
  out.set("ci90_m2", ci90(s.ci90_lo_m2, s.ci90_hi_m2));
  return out;
}

Landscape landscape_from(const val& request) {
  Landscape land;
  land.grid = grid_from(require(request, "grid"));
  const val habitat = require(request, "habitat");
  for (const std::string& key : object_keys(habitat)) {
    land.habitat.emplace(key, layer(habitat[key], land.grid, "habitat." + key));
  }
  if (has(request, "water")) land.water = layer(request["water"], land.grid, "water");
  return land;
}

std::vector<InitialPatch> patches_from(const val& request) {
  std::vector<InitialPatch> patches;
  const val js_patches = require(request, "patches");
  const int n_patches = js_patches["length"].as<int>();
  for (int i = 0; i < n_patches; ++i) {
    const val p = js_patches[i];
    InitialPatch patch;
    patch.id = require(p, "id").as<std::string>();
    patch.species = require(p, "species").as<std::string>();
    for (const double c : numbers<double>(require(p, "cells"))) {
      if (!(c >= 0.0) || c != static_cast<double>(static_cast<std::uint32_t>(c))) {
        throw std::invalid_argument("patch \"" + patch.id + "\": cells must be non-negative integers");
      }
      patch.cells.push_back(static_cast<std::uint32_t>(c));
    }
    patch.adults_per_cell = get<std::uint32_t>(p, "adults_per_cell", 1);
    patches.push_back(std::move(patch));
  }
  return patches;
}

void read_ensemble_options(const val& request, EnsembleOptions& options) {
  options.horizon_years = get<int>(request, "horizon_years", 5);
  options.n_sims = get<int>(request, "n_sims", 200);
  options.seed = static_cast<std::uint64_t>(get<double>(request, "seed", 0.0));
  options.parameter_draws = get<int>(request, "parameter_draws", 0);
}

std::map<std::string, RemovalMethod, std::less<>> removal_methods_from(const val& request) {
  std::map<std::string, RemovalMethod, std::less<>> out;
  if (!has(request, "removal_methods")) return out;
  const val methods = request["removal_methods"];
  for (const std::string& id : object_keys(methods)) {
    out.emplace(id, removal_method_from_name(methods[id].as<std::string>()));
  }
  return out;
}

val run_local_forecast_js(const val& request) {
  return guarded([&] {
    const Landscape land = landscape_from(request);
    const std::vector<InitialPatch> patches = patches_from(request);
    LocalForecastOptions options;
    read_ensemble_options(request, options);
    options.attribution = get<bool>(request, "attribution", true);
    if (has(request, "removed_patch_ids")) {
      options.removed_patch_ids = emscripten::vecFromJSArray<std::string>(request["removed_patch_ids"]);
    }
    options.removal_methods = removal_methods_from(request);

    const LocalForecast f = run_local_forecast(catalog_from(request), land, patches, options);

    val out = val::object();
    out.set("grid", grid_to(f.grid));
    out.set("n_sims", f.n_sims);
    out.set("species", val::array(f.species));
    val layers = val::array();
    for (const LocalForecastYear& y : f.years) {
      val entry = summary_to(y.all_species);
      entry.set("year", y.year);
      val by_species = val::object();
      for (std::size_t s = 0; s < f.species.size(); ++s) by_species.set(f.species[s], summary_to(y.by_species[s]));
      entry.set("by_species", by_species);
      layers.call<void>("push", entry);
    }
    out.set("layers", layers);
    val prevented = val::object();
    val prevented_se = val::object();
    val methods = val::object();
    for (const PatchValue& v : f.patches) {
      methods.set(v.id, std::string(removal_method_name(v.method)));
      if (v.removed) continue;
      prevented.set(v.id, val::array(v.prevented_m2));
      prevented_se.set(v.id, val::array(v.prevented_se_m2));
    }
    out.set("patch_prevented_m2", prevented);
    out.set("patch_prevented_se_m2", prevented_se);
    out.set("patch_removal_methods", methods);
    return out;
  });
}

val run_removal_scenarios_js(const val& request) {
  return guarded([&] {
    const Landscape land = landscape_from(request);
    const std::vector<InitialPatch> patches = patches_from(request);
    const auto methods = removal_methods_from(request);
    std::vector<std::vector<Removal>> scenarios;
    const val js_scenarios = require(request, "scenarios");
    const int n_scenarios = js_scenarios["length"].as<int>();
    for (int k = 0; k < n_scenarios; ++k) {
      std::vector<Removal> removals;
      const val items = js_scenarios[k];
      const int n_items = items["length"].as<int>();
      for (int i = 0; i < n_items; ++i) {
        const val item = items[i];
        if (item.isString()) {
          const auto id = item.as<std::string>();
          const auto m = methods.find(id);
          removals.emplace_back(id, m == methods.end() ? RemovalMethod::cut : m->second);
        } else {
          removals.emplace_back(require(item, "patch_id").as<std::string>(),
                                removal_method_from_name(require(item, "method").as<std::string>()));
        }
      }
      scenarios.push_back(std::move(removals));
    }
    EnsembleOptions options;
    read_ensemble_options(request, options);

    const ScenarioAreas a = run_removal_scenarios(catalog_from(request), land, patches, scenarios, options);
    val out = val::object();
    out.set("n_sims", a.n_sims);
    out.set("horizon_years", a.horizon_years);
    out.set("species", val::array(a.species));
    out.set("invaded_m2", typed_array("Float64Array", a.invaded_m2));
    val by_species = val::object();
    const std::size_t n_species = a.species.size();
    for (std::size_t s = 0; s < n_species; ++s) {
      std::vector<double> one(a.invaded_m2.size());
      for (std::size_t row = 0; row < one.size(); ++row) one[row] = a.invaded_m2_by_species[row * n_species + s];
      by_species.set(a.species[s], typed_array("Float64Array", one));
    }
    out.set("invaded_m2_by_species", by_species);
    return out;
  });
}

template <class Enum>
Enum enum_from(const std::string& value, std::initializer_list<std::pair<const char*, Enum>> options,
               const std::string& name) {
  for (const auto& [label, e] : options) {
    if (value == label) return e;
  }
  throw std::invalid_argument("unknown " + name + " \"" + value + "\"");
}

val run_regional_forecast_js(const val& request) {
  return guarded([&] {
    RegionalModelInput in;
    in.n_towns = require(request, "n_towns").as<int>();
    for (const double v : numbers<double>(require(request, "infested"))) in.infested.push_back(v != 0.0 ? 1 : 0);
    in.baseline = numbers<double>(require(request, "baseline"));
    if (has(request, "features")) {
      const val features = request["features"];
      const int k = features["length"].as<int>();
      for (int i = 0; i < k; ++i) {
        const val f = features[i];
        PressureFeature feature;
        feature.matrix = numbers<double>(require(f, "matrix"));
        feature.aggregate = enum_from<PressureAggregate>(
            get<std::string>(f, "aggregate", "sum"), {{"sum", PressureAggregate::sum}, {"min", PressureAggregate::min}},
            "aggregate");
        feature.transform = enum_from<PressureTransform>(
            get<std::string>(f, "transform", "identity"),
            {{"identity", PressureTransform::identity}, {"log1p", PressureTransform::log1p}, {"log", PressureTransform::log}},
            "transform");
        feature.center = get<double>(f, "center", 0.0);
        feature.scale = get<double>(f, "scale", 1.0);
        feature.empty_value = get<double>(f, "empty_value", 0.0);
        in.features.push_back(std::move(feature));
      }
    }
    if (has(request, "coefficients")) in.coefficients = numbers<double>(request["coefficients"]);
    if (has(request, "year_effects")) in.year_effects = numbers<double>(request["year_effects"]);
    in.link = enum_from<HazardLink>(
        get<std::string>(request, "link", "logit"),
        {{"logit", HazardLink::logit}, {"cloglog", HazardLink::cloglog}, {"additive", HazardLink::additive}}, "link");

    RegionalOptions options;
    options.horizon_years = get<int>(request, "horizon_years", 5);
    options.n_sims = get<int>(request, "n_sims", 4000);
    options.seed = static_cast<std::uint64_t>(get<double>(request, "seed", 0.0));
    const RegionalForecast f = run_regional_forecast(in, options);

    val out = val::object();
    out.set("n_towns", f.n_towns);
    out.set("horizon_years", f.horizon_years);
    out.set("n_sims", f.n_sims);
    out.set("p_infested_by_year", typed_array("Float64Array", f.p_infested_by_year));
    out.set("next_year_mean", typed_array("Float64Array", f.next_year_mean));
    out.set("next_year_lo", typed_array("Float64Array", f.next_year_lo));
    out.set("next_year_hi", typed_array("Float64Array", f.next_year_hi));
    out.set("infested_towns_mean", typed_array("Float64Array", f.infested_towns_mean));
    out.set("infested_towns_lo", typed_array("Float64Array", f.infested_towns_lo));
    out.set("infested_towns_hi", typed_array("Float64Array", f.infested_towns_hi));
    return out;
  });
}

val synthetic_scene_js(const val& request) {
  return guarded([&] {
    std::vector<double> origin = {0.0, 0.0};
    if (has(request, "origin")) origin = numbers<double>(request["origin"]);
    if (origin.size() != 2) throw std::invalid_argument("origin must be [x0, y0]");
    const GridSpec g{origin[0], origin[1], get<double>(request, "cell_m", 2.0), get<int>(request, "width", 400),
                     get<int>(request, "height", 400)};
    std::vector<std::string> species = {"oriental_bittersweet", "burning_bush", "tree_of_heaven", "knotweed"};
    if (has(request, "species")) species = emscripten::vecFromJSArray<std::string>(request["species"]);
    const SyntheticScene scene = make_synthetic_scene(g, species, get<int>(request, "patches_per_species", 3),
                                                      static_cast<std::uint64_t>(get<double>(request, "seed", 0.0)));
    val out = val::object();
    out.set("grid", grid_to(g));
    val habitat = val::object();
    for (const auto& [key, values] : scene.landscape.habitat) habitat.set(key, typed_array("Float32Array", values));
    out.set("habitat", habitat);
    out.set("water", typed_array("Float32Array", scene.landscape.water));
    val patches = val::array();
    for (const InitialPatch& p : scene.patches) {
      val patch = val::object();
      patch.set("id", p.id);
      patch.set("species", p.species);
      patch.set("cells", typed_array("Uint32Array", p.cells));
      patch.set("adults_per_cell", p.adults_per_cell);
      patches.call<void>("push", patch);
    }
    out.set("patches", patches);
    return out;
  });
}

val dispersal_kernel_js(const val& request) {
  return guarded([&] {
    const SpeciesCatalog catalog = catalog_from(request);
    const SpeciesParams& s = catalog.at(require(request, "species").as<std::string>());
    const std::string channel = get<std::string>(request, "channel", "seed");
    for (const DispersalChannel& c : s.channels) {
      if (c.name != channel) continue;
      const int radius = get<int>(request, "radius_cells", 50);
      const DiscreteKernel k = discretize(c.kernel, get<double>(request, "cell_m", 2.0), radius, radius);
      val out = val::object();
      out.set("radius_cells", k.radius_x);
      out.set("mean_distance_m", c.kernel.mean_distance());
      out.set("weights", typed_array("Float64Array", k.weights));
      return out;
    }
    throw std::invalid_argument("species \"" + s.key + "\" has no channel \"" + channel + "\"");
  });
}

HabitatBundle bundle_from(const val& files) {
  const std::string sidecar = require(files, "sidecar_json").as<std::string>();
  const std::vector<std::uint8_t> npz = numbers<std::uint8_t>(require(files, "npz"));
  return read_habitat_bundle(sidecar, npz);
}

val property_to(const HabitatBundle& geodata, const Landscape& land) {
  val out = val::object();
  out.set("property_id", geodata.property_id);
  out.set("grid", grid_to(geodata.grid));
  val bands = val::object();
  for (const auto& [name, values] : geodata.bands) bands.set(name, typed_array("Float32Array", values));
  out.set("bands", bands);
  val habitat = val::object();
  for (const auto& [species, values] : land.habitat) habitat.set(species, typed_array("Float32Array", values));
  out.set("habitat", habitat);
  out.set("water", land.water.empty() ? val::null() : typed_array("Float32Array", land.water));
  return out;
}

val read_habitat_bundle_js(const val& request) {
  return guarded([&] {
    const HabitatBundle bundle = bundle_from(request);
    return property_to(bundle, bundle.landscape(get<double>(request, "riparian_scale_m", kRiparianScaleM)));
  });
}

val read_property_js(const val& request) {
  return guarded([&] {
    const HabitatBundle geodata = bundle_from(request);
    std::optional<LearnedHabitat> learned;
    if (has(request, "sdm")) {
      const val files = request["sdm"];
      learned.emplace(LearnedHabitat{bundle_from(files), {}});
      if (has(files, "model_card_json")) learned->evidence = read_sdm_evidence(files["model_card_json"].as<std::string>());
    }
    const HabitatSource default_source =
        !learned ? HabitatSource::rules : (learned->evidence.empty() ? HabitatSource::sdm : HabitatSource::best);
    const HabitatSource source =
        has(request, "source") ? habitat_source_from_name(request["source"].as<std::string>()) : default_source;
    const SpeciesCatalog catalog = catalog_from(request);
    const PropertyLandscape inputs = property_landscape(geodata, learned ? &*learned : nullptr, catalog, source,
                                                        get<double>(request, "riparian_scale_m", kRiparianScaleM));
    val out = property_to(geodata, inputs.landscape);
    out.set("source", std::string(habitat_source_name(source)));
    val species_sources = val::object();
    for (const auto& [species, chosen] : inputs.species_sources) {
      species_sources.set(species, std::string(habitat_source_name(chosen)));
    }
    out.set("species_sources", species_sources);
    val evidence = val::object();
    if (learned) {
      for (const auto& [species, e] : learned->evidence) {
        val one = val::object();
        one.set("auc", e.auc);
        one.set("auc_ci95_low", e.auc_ci_low);
        one.set("rules_auc", e.rules_auc);
        one.set("learned_preferred", learned_habitat_preferred(e));
        evidence.set(species, one);
      }
    }
    out.set("evidence", evidence);
    return out;
  });
}

val patches_from_geojson_js(const val& request) {
  return guarded([&] {
    PatchImportOptions options;
    options.property_id = get<std::string>(request, "property_id", "");
    options.default_point_area_m2 = get<double>(request, "default_point_area_m2", 25.0);
    const std::vector<InitialPatch> patches = patches_from_geojson(
        require(request, "geojson").as<std::string>(), grid_from(require(request, "grid")), catalog_from(request), options);
    val out = val::array();
    for (const InitialPatch& p : patches) {
      val patch = val::object();
      patch.set("id", p.id);
      patch.set("species", p.species);
      patch.set("cells", typed_array("Uint32Array", p.cells));
      patch.set("adults_per_cell", p.adults_per_cell);
      out.call<void>("push", patch);
    }
    return out;
  });
}

val pair(const std::array<double, 2>& p) {
  val a = val::array();
  a.call<void>("push", p[0], p[1]);
  return a;
}

val lonlat_to_epsg26986_js(double lon, double lat) { return pair(lonlat_to_epsg26986(lon, lat)); }
val epsg26986_to_lonlat_js(double x, double y) { return pair(epsg26986_to_lonlat(x, y)); }

std::string default_species_params_js() { return std::string(default_species_params_json()); }

}

EMSCRIPTEN_BINDINGS(understory_sim) {
  emscripten::function("runLocalForecast", &run_local_forecast_js);
  emscripten::function("runRemovalScenarios", &run_removal_scenarios_js);
  emscripten::function("runRegionalForecast", &run_regional_forecast_js);
  emscripten::function("syntheticScene", &synthetic_scene_js);
  emscripten::function("dispersalKernel", &dispersal_kernel_js);
  emscripten::function("readProperty", &read_property_js);
  emscripten::function("readHabitatBundle", &read_habitat_bundle_js);
  emscripten::function("patchesFromGeoJson", &patches_from_geojson_js);
  emscripten::function("lonLatToEpsg26986", &lonlat_to_epsg26986_js);
  emscripten::function("epsg26986ToLonLat", &epsg26986_to_lonlat_js);
  emscripten::function("defaultSpeciesParamsJson", &default_species_params_js);
}
