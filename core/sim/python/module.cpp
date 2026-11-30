#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <functional>
#include <map>
#include <optional>

#include "understory/sim.hpp"
#include "understory/sim/default_params.hpp"

namespace py = pybind11;
using namespace understory::sim;

namespace {

template <class T>
using CArray = py::array_t<T, py::array::c_style | py::array::forcecast>;

GridSpec grid_from_dict(const py::dict& d) {
  GridSpec g;
  const auto origin = d["origin"].cast<std::vector<double>>();
  if (origin.size() != 2) throw std::invalid_argument("grid origin must be [x0, y0]");
  g.origin_x = origin[0];
  g.origin_y = origin[1];
  g.cell_m = d["cell_m"].cast<double>();
  g.width = d["width"].cast<int>();
  g.height = d["height"].cast<int>();
  g.validate();
  return g;
}

py::dict grid_to_dict(const GridSpec& g) {
  py::dict d;
  d["crs"] = "EPSG:26986";
  d["origin"] = py::make_tuple(g.origin_x, g.origin_y);
  d["cell_m"] = g.cell_m;
  d["width"] = g.width;
  d["height"] = g.height;
  return d;
}

template <class T>
std::vector<T> layer_from(const py::handle& obj, const GridSpec& g, const std::string& name) {
  const CArray<T> a = CArray<T>::ensure(obj);
  if (!a) throw std::invalid_argument(name + " must be array-like");
  const bool grid_shaped = a.ndim() == 2 && a.shape(0) == g.height && a.shape(1) == g.width;
  const bool flat = a.ndim() == 1 && static_cast<std::size_t>(a.shape(0)) == g.cell_count();
  if (!grid_shaped && !flat) {
    throw std::invalid_argument(name + " must have shape (height, width) = (" + std::to_string(g.height) + ", " +
                                std::to_string(g.width) + ")");
  }
  return std::vector<T>(a.data(), a.data() + a.size());
}

py::array_t<float> stack(const std::vector<const std::vector<float>*>& layers, const GridSpec& g) {
  py::array_t<float> out({static_cast<py::ssize_t>(layers.size()), static_cast<py::ssize_t>(g.height),
                          static_cast<py::ssize_t>(g.width)});
  float* dst = out.mutable_data();
  for (const auto* layer : layers) dst = std::copy(layer->begin(), layer->end(), dst);
  return out;
}

const SpeciesCatalog& default_catalog() {
  static const SpeciesCatalog catalog = SpeciesCatalog::from_json(default_species_params_json());
  return catalog;
}

py::dict summary_arrays(const LocalForecast& f, const std::function<const InvasionSummary&(const LocalForecastYear&)>& pick) {
  const auto horizon = static_cast<py::ssize_t>(f.years.size());
  std::vector<const std::vector<float>*> maps;
  py::array_t<double> expected(horizon), se(horizon), ci90({horizon, static_cast<py::ssize_t>(2)});
  for (py::ssize_t y = 0; y < horizon; ++y) {
    const InvasionSummary& s = pick(f.years[static_cast<std::size_t>(y)]);
    maps.push_back(&s.p_invaded);
    expected.mutable_at(y) = s.expected_m2;
    se.mutable_at(y) = s.se_m2;
    ci90.mutable_at(y, 0) = s.ci90_lo_m2;
    ci90.mutable_at(y, 1) = s.ci90_hi_m2;
  }
  py::dict d;
  d["p_invaded"] = stack(maps, f.grid);
  d["expected_invaded_m2"] = expected;
  d["se_m2"] = se;
  d["ci90_m2"] = ci90;
  return d;
}

Landscape landscape_from(const py::dict& grid, const py::dict& habitat, const py::object& water) {
  Landscape land;
  land.grid = grid_from_dict(grid);
  for (const auto& [key, layer] : habitat) {
    const auto name = key.cast<std::string>();
    land.habitat.emplace(name, layer_from<float>(layer, land.grid, "habitat[\"" + name + "\"]"));
  }
  if (!water.is_none()) land.water = layer_from<float>(water, land.grid, "water");
  return land;
}

std::vector<InitialPatch> patches_from(const py::list& patches, const GridSpec& grid) {
  std::vector<InitialPatch> initial;
  for (const auto& item : patches) {
    const auto p = item.cast<py::dict>();
    InitialPatch patch;
    patch.id = p["id"].cast<std::string>();
    patch.species = p["species"].cast<std::string>();
    const CArray<std::int64_t> cells = CArray<std::int64_t>::ensure(p["cells"]);
    if (!cells || cells.ndim() != 1) throw std::invalid_argument("patch cells must be a 1-D array of cell indices");
    for (py::ssize_t i = 0; i < cells.shape(0); ++i) {
      const std::int64_t c = cells.at(i);
      if (c < 0 || static_cast<std::size_t>(c) >= grid.cell_count()) {
        throw std::invalid_argument("patch \"" + patch.id + "\": cell index outside the grid");
      }
      patch.cells.push_back(static_cast<std::uint32_t>(c));
    }
    if (p.contains("adults_per_cell")) patch.adults_per_cell = p["adults_per_cell"].cast<std::uint32_t>();
    initial.push_back(std::move(patch));
  }
  return initial;
}

EnsembleOptions ensemble_options(int horizon_years, int n_sims, std::uint64_t seed, int n_threads,
                                 int parameter_draws) {
  EnsembleOptions options;
  options.horizon_years = horizon_years;
  options.n_sims = n_sims;
  options.seed = seed;
  options.n_threads = n_threads;
  options.parameter_draws = parameter_draws;
  return options;
}

std::map<std::string, RemovalMethod, std::less<>> methods_from(const std::optional<py::dict>& methods) {
  std::map<std::string, RemovalMethod, std::less<>> out;
  if (!methods) return out;
  for (const auto& [id, method] : *methods) {
    out.emplace(id.cast<std::string>(), removal_method_from_name(method.cast<std::string>()));
  }
  return out;
}

py::dict run_local(const py::dict& grid, const py::dict& habitat, const py::list& patches, const py::object& water,
                   const std::optional<SpeciesCatalog>& catalog, int horizon_years, int n_sims, std::uint64_t seed,
                   const std::vector<std::string>& removed_patch_ids, const std::optional<py::dict>& removal_methods,
                   bool attribution, int n_threads, int parameter_draws) {
  const Landscape land = landscape_from(grid, habitat, water);
  const std::vector<InitialPatch> initial = patches_from(patches, land.grid);
  LocalForecastOptions options;
  static_cast<EnsembleOptions&>(options) = ensemble_options(horizon_years, n_sims, seed, n_threads, parameter_draws);
  options.removed_patch_ids = removed_patch_ids;
  options.removal_methods = methods_from(removal_methods);
  options.attribution = attribution;

  LocalForecast f;
  {
    const py::gil_scoped_release release;
    f = run_local_forecast(catalog ? *catalog : default_catalog(), land, initial, options);
  }

  py::dict out = summary_arrays(f, [](const LocalForecastYear& y) -> const InvasionSummary& { return y.all_species; });
  out["grid"] = grid_to_dict(f.grid);
  out["n_sims"] = f.n_sims;
  out["species"] = f.species;
  py::array_t<int> years(static_cast<py::ssize_t>(f.years.size()));
  for (std::size_t y = 0; y < f.years.size(); ++y) years.mutable_at(static_cast<py::ssize_t>(y)) = f.years[y].year;
  out["years"] = years;
  py::dict by_species;
  for (std::size_t s = 0; s < f.species.size(); ++s) {
    by_species[py::str(f.species[s])] =
        summary_arrays(f, [s](const LocalForecastYear& y) -> const InvasionSummary& { return y.by_species[s]; });
  }
  out["by_species"] = by_species;
  py::dict prevented;
  py::dict prevented_se;
  py::dict methods;
  for (const PatchValue& v : f.patches) {
    methods[py::str(v.id)] = std::string(removal_method_name(v.method));
    if (v.removed) continue;
    prevented[py::str(v.id)] = py::array_t<double>(static_cast<py::ssize_t>(v.prevented_m2.size()), v.prevented_m2.data());
    prevented_se[py::str(v.id)] =
        py::array_t<double>(static_cast<py::ssize_t>(v.prevented_se_m2.size()), v.prevented_se_m2.data());
  }
  out["patch_prevented_m2"] = prevented;
  out["patch_prevented_se_m2"] = prevented_se;
  out["patch_removal_methods"] = methods;
  out["removed_patch_ids"] = removed_patch_ids;
  return out;
}

std::vector<std::vector<Removal>> scenarios_from(const py::sequence& scenarios,
                                                 const std::map<std::string, RemovalMethod, std::less<>>& methods) {
  std::vector<std::vector<Removal>> out;
  for (const py::handle scenario : scenarios) {
    std::vector<Removal> removals;
    for (const py::handle item : scenario) {
      if (py::isinstance<py::str>(item)) {
        const auto id = item.cast<std::string>();
        const auto m = methods.find(id);
        removals.emplace_back(id, m == methods.end() ? RemovalMethod::cut : m->second);
      } else {
        const auto [id, method] = item.cast<std::pair<std::string, std::string>>();
        removals.emplace_back(id, removal_method_from_name(method));
      }
    }
    out.push_back(std::move(removals));
  }
  return out;
}

py::dict run_scenarios(const py::dict& grid, const py::dict& habitat, const py::list& patches,
                       const py::sequence& scenarios, const py::object& water,
                       const std::optional<SpeciesCatalog>& catalog, int horizon_years, int n_sims,
                       std::uint64_t seed, int n_threads, int parameter_draws,
                       const std::optional<py::dict>& removal_methods) {
  const Landscape land = landscape_from(grid, habitat, water);
  const std::vector<InitialPatch> initial = patches_from(patches, land.grid);
  const EnsembleOptions options = ensemble_options(horizon_years, n_sims, seed, n_threads, parameter_draws);
  const std::vector<std::vector<Removal>> removals = scenarios_from(scenarios, methods_from(removal_methods));
  ScenarioAreas a;
  {
    const py::gil_scoped_release release;
    a = run_removal_scenarios(catalog ? *catalog : default_catalog(), land, initial, removals, options);
  }
  const std::vector<py::ssize_t> shape{static_cast<py::ssize_t>(a.n_scenarios), a.n_sims, a.horizon_years};
  py::array_t<double> invaded(shape);
  std::copy(a.invaded_m2.begin(), a.invaded_m2.end(), invaded.mutable_data());
  py::dict by_species;
  const std::size_t n_species = a.species.size();
  for (std::size_t s = 0; s < n_species; ++s) {
    py::array_t<double> one(shape);
    double* dst = one.mutable_data();
    for (std::size_t row = 0; row < a.invaded_m2.size(); ++row) dst[row] = a.invaded_m2_by_species[row * n_species + s];
    by_species[py::str(a.species[s])] = one;
  }
  py::array_t<int> years(a.horizon_years);
  for (int y = 0; y < a.horizon_years; ++y) years.mutable_at(y) = y + 1;
  py::dict out;
  out["invaded_m2"] = invaded;
  out["invaded_m2_by_species"] = by_species;
  out["species"] = a.species;
  out["years"] = years;
  out["n_sims"] = a.n_sims;
  out["scenarios"] = scenarios;
  return out;
}

py::dict synthetic(int width, int height, double cell_m, std::vector<double> origin,
                   const std::optional<std::vector<std::string>>& species, int patches_per_species, std::uint64_t seed) {
  if (origin.size() != 2) throw std::invalid_argument("origin must be [x0, y0]");
  const GridSpec g{origin[0], origin[1], cell_m, width, height};
  const std::vector<std::string> keys =
      species ? *species : std::vector<std::string>{"oriental_bittersweet", "burning_bush", "tree_of_heaven", "knotweed"};
  SyntheticScene scene;
  {
    const py::gil_scoped_release release;
    scene = make_synthetic_scene(g, keys, patches_per_species, seed);
  }
  py::dict habitat;
  for (const auto& [key, layer] : scene.landscape.habitat) {
    habitat[py::str(key)] = stack({&layer}, g)[py::int_(0)];
  }
  py::list patches;
  for (const InitialPatch& p : scene.patches) {
    py::dict d;
    d["id"] = p.id;
    d["species"] = p.species;
    d["cells"] = py::array_t<std::int64_t>(static_cast<py::ssize_t>(p.cells.size()),
                                            std::vector<std::int64_t>(p.cells.begin(), p.cells.end()).data());
    d["adults_per_cell"] = p.adults_per_cell;
    patches.append(d);
  }
  py::dict out;
  out["grid"] = grid_to_dict(g);
  out["habitat"] = habitat;
  out["water"] = stack({&scene.landscape.water}, g)[py::int_(0)];
  out["patches"] = patches;
  return out;
}

py::array_t<double> dispersal_kernel(const std::string& species, const std::string& channel, double cell_m,
                                     int radius_cells, const std::optional<SpeciesCatalog>& catalog) {
  const SpeciesParams& s = (catalog ? *catalog : default_catalog()).at(species);
  for (const DispersalChannel& c : s.channels) {
    if (c.name != channel) continue;
    const DiscreteKernel k = discretize(c.kernel, cell_m, radius_cells, radius_cells);
    const auto side = static_cast<py::ssize_t>(k.row_length());
    py::array_t<double> out({static_cast<py::ssize_t>(2 * k.radius_y + 1), side});
    std::copy(k.weights.begin(), k.weights.end(), out.mutable_data());
    return out;
  }
  throw std::invalid_argument("species \"" + species + "\" has no channel \"" + channel + "\"");
}

std::vector<double> per_draw(const py::object& obj, std::size_t n_draws, std::size_t width, const std::string& name) {
  const CArray<double> a = CArray<double>::ensure(obj);
  if (!a || a.ndim() > 2 || (a.ndim() >= 1 && static_cast<std::size_t>(a.shape(a.ndim() - 1)) != width) ||
      (a.ndim() == 0 && width != 1)) {
    throw std::invalid_argument(name + " must have shape (" + std::to_string(width) + ",) or (n_draws, " +
                                std::to_string(width) + ")");
  }
  if (a.ndim() == 2 && static_cast<std::size_t>(a.shape(0)) != n_draws) {
    throw std::invalid_argument(name + " has a different number of draws than baseline");
  }
  if (a.ndim() == 2) return std::vector<double>(a.data(), a.data() + a.size());
  std::vector<double> out;
  for (std::size_t d = 0; d < n_draws; ++d) out.insert(out.end(), a.data(), a.data() + a.size());
  return out;
}

template <class Enum>
Enum enum_from(const std::string& value, std::initializer_list<std::pair<const char*, Enum>> options,
               const std::string& name) {
  for (const auto& [label, e] : options) {
    if (value == label) return e;
  }
  throw std::invalid_argument("unknown " + name + " \"" + value + "\"");
}

py::dict run_regional(const py::object& baseline, const py::object& infested, const py::list& features,
                      const py::object& coefficients, const py::object& year_effects, const std::string& link,
                      int horizon_years, int n_sims, std::uint64_t seed, int n_threads) {
  RegionalModelInput in;
  const CArray<double> eta = CArray<double>::ensure(baseline);
  if (!eta || eta.ndim() < 1 || eta.ndim() > 2) throw std::invalid_argument("baseline must be (n_towns,) or (n_draws, n_towns)");
  in.n_towns = static_cast<int>(eta.shape(eta.ndim() - 1));
  in.baseline.assign(eta.data(), eta.data() + eta.size());
  const std::size_t n_draws = eta.ndim() == 2 ? static_cast<std::size_t>(eta.shape(0)) : 1;
  const auto n = static_cast<std::size_t>(in.n_towns);

  const CArray<bool> inf = CArray<bool>::ensure(infested);
  if (!inf || inf.ndim() != 1) throw std::invalid_argument("infested must be (n_towns,) booleans");
  for (py::ssize_t i = 0; i < inf.shape(0); ++i) in.infested.push_back(inf.at(i) ? 1 : 0);

  for (const auto& item : features) {
    const auto f = item.cast<py::dict>();
    PressureFeature feature;
    feature.matrix = layer_from<double>(f["matrix"], GridSpec{0, 0, 1, static_cast<int>(n), static_cast<int>(n)},
                                        "feature matrix");
    feature.aggregate = enum_from<PressureAggregate>(
        f.contains("aggregate") ? f["aggregate"].cast<std::string>() : "sum",
        {{"sum", PressureAggregate::sum}, {"min", PressureAggregate::min}}, "aggregate");
    feature.transform = enum_from<PressureTransform>(
        f.contains("transform") ? f["transform"].cast<std::string>() : "identity",
        {{"identity", PressureTransform::identity}, {"log1p", PressureTransform::log1p}, {"log", PressureTransform::log}},
        "transform");
    feature.center = f.contains("center") ? f["center"].cast<double>() : 0.0;
    feature.scale = f.contains("scale") ? f["scale"].cast<double>() : 1.0;
    feature.empty_value = f.contains("empty_value") ? f["empty_value"].cast<double>() : 0.0;
    in.features.push_back(std::move(feature));
  }
  if (!in.features.empty()) {
    if (coefficients.is_none()) throw std::invalid_argument("coefficients are required with features");
    in.coefficients = per_draw(coefficients, n_draws, in.features.size(), "coefficients");
  }
  if (!year_effects.is_none()) {
    in.year_effects = per_draw(year_effects, n_draws, static_cast<std::size_t>(horizon_years), "year_effects");
  }
  in.link = enum_from<HazardLink>(
      link, {{"logit", HazardLink::logit}, {"cloglog", HazardLink::cloglog}, {"additive", HazardLink::additive}},
      "link");

  RegionalOptions options;
  options.horizon_years = horizon_years;
  options.n_sims = n_sims;
  options.seed = seed;
  options.n_threads = n_threads;

  RegionalForecast f;
  {
    const py::gil_scoped_release release;
    f = run_regional_forecast(in, options);
  }
  const auto towns = static_cast<py::ssize_t>(n);
  const auto h = static_cast<py::ssize_t>(f.horizon_years);
  py::dict out;
  py::array_t<double> p({h, towns});
  std::copy(f.p_infested_by_year.begin(), f.p_infested_by_year.end(), p.mutable_data());
  out["p_infested_by_year"] = p;
  out["next_year_mean"] = py::array_t<double>(towns, f.next_year_mean.data());
  out["next_year_ci90"] = py::make_tuple(py::array_t<double>(towns, f.next_year_lo.data()),
                                         py::array_t<double>(towns, f.next_year_hi.data()));
  out["infested_towns_mean"] = py::array_t<double>(h, f.infested_towns_mean.data());
  out["infested_towns_ci90"] = py::make_tuple(py::array_t<double>(h, f.infested_towns_lo.data()),
                                              py::array_t<double>(h, f.infested_towns_hi.data()));
  out["n_sims"] = f.n_sims;
  return out;
}

}

py::dict property_dict(const HabitatBundle& geodata, const Landscape& land) {
  const auto plane = [&](const std::vector<float>& values) {
    return py::object(stack({&values}, geodata.grid)[py::int_(0)]);
  };
  py::dict bands;
  for (const auto& [name, values] : geodata.bands) bands[py::str(name)] = plane(values);
  py::dict habitat;
  for (const auto& [species, values] : land.habitat) habitat[py::str(species)] = plane(values);
  py::dict out;
  out["property_id"] = geodata.property_id;
  out["grid"] = grid_to_dict(geodata.grid);
  out["bands"] = bands;
  out["habitat"] = habitat;
  out["water"] = land.water.empty() ? py::object(py::none()) : plane(land.water);
  return out;
}

py::dict bundle_to_dict(const HabitatBundle& bundle, double riparian_scale_m) {
  return property_dict(bundle, bundle.landscape(riparian_scale_m));
}

py::dict read_bundle(const py::object& path, const py::object& sidecar_json, const py::object& npz,
                     double riparian_scale_m) {
  HabitatBundle bundle;
  if (!path.is_none()) {
    const auto p = py::str(path).cast<std::string>();
    const py::gil_scoped_release release;
    bundle = read_habitat_bundle(p);
  } else {
    if (sidecar_json.is_none() || npz.is_none()) {
      throw std::invalid_argument("pass a path, or both sidecar_json and npz bytes");
    }
    const auto sidecar = sidecar_json.cast<std::string>();
    const auto bytes = npz.cast<py::bytes>().cast<std::string>();
    const py::gil_scoped_release release;
    bundle = read_habitat_bundle(sidecar, std::span(reinterpret_cast<const std::uint8_t*>(bytes.data()), bytes.size()));
  }
  return bundle_to_dict(bundle, riparian_scale_m);
}

py::dict load_property(const std::string& property_id, const py::object& data_dir,
                       const std::optional<std::string>& source, const std::optional<SpeciesCatalog>& catalog,
                       double riparian_scale_m) {
  const auto dir = py::str(data_dir).cast<std::string>();
  const std::optional<HabitatSource> chosen =
      source ? std::optional(habitat_source_from_name(*source)) : std::nullopt;
  PropertyData data;
  {
    const py::gil_scoped_release release;
    data = read_property(dir, property_id, catalog ? *catalog : default_catalog(), chosen, riparian_scale_m);
  }
  py::dict out = property_dict(data.geodata, data.landscape);
  out["source"] = std::string(habitat_source_name(data.source));
  py::dict species_sources;
  for (const auto& [species, chosen] : data.species_sources) {
    species_sources[py::str(species)] = std::string(habitat_source_name(chosen));
  }
  out["species_sources"] = species_sources;
  py::dict evidence;
  for (const auto& [species, e] : data.evidence) {
    py::dict one;
    one["auc"] = e.auc;
    one["auc_ci95_low"] = e.auc_ci_low;
    one["rules_auc"] = e.rules_auc;
    one["learned_preferred"] = learned_habitat_preferred(e);
    evidence[py::str(species)] = one;
  }
  out["evidence"] = evidence;
  return out;
}

py::list patches_from_geojson_py(const std::string& geojson, const py::dict& grid,
                                 const std::optional<SpeciesCatalog>& catalog, const std::string& property_id,
                                 double default_point_area_m2) {
  PatchImportOptions options;
  options.property_id = property_id;
  options.default_point_area_m2 = default_point_area_m2;
  const std::vector<InitialPatch> patches =
      patches_from_geojson(geojson, grid_from_dict(grid), catalog ? *catalog : default_catalog(), options);
  py::list out;
  for (const InitialPatch& p : patches) {
    py::dict d;
    d["id"] = p.id;
    d["species"] = p.species;
    d["cells"] = py::array_t<std::int64_t>(static_cast<py::ssize_t>(p.cells.size()),
                                            std::vector<std::int64_t>(p.cells.begin(), p.cells.end()).data());
    d["adults_per_cell"] = p.adults_per_cell;
    out.append(d);
  }
  return out;
}

py::tuple project(const py::object& a, const py::object& b, bool forward) {
  const CArray<double> u = CArray<double>::ensure(a);
  const CArray<double> v = CArray<double>::ensure(b);
  if (!u || !v || u.size() != v.size()) throw std::invalid_argument("coordinates must be arrays of equal size");
  py::array_t<double> p(u.size());
  py::array_t<double> q(u.size());
  for (py::ssize_t i = 0; i < u.size(); ++i) {
    const auto r = forward ? lonlat_to_epsg26986(u.data()[i], v.data()[i]) : epsg26986_to_lonlat(u.data()[i], v.data()[i]);
    p.mutable_data()[i] = r[0];
    q.mutable_data()[i] = r[1];
  }
  if (u.ndim() == 0) return py::make_tuple(p.at(0), q.at(0));
  return py::make_tuple(p.reshape(std::vector<py::ssize_t>(u.shape(), u.shape() + u.ndim())),
                        q.reshape(std::vector<py::ssize_t>(u.shape(), u.shape() + u.ndim())));
}

PYBIND11_MODULE(_core, m) {
  py::class_<SpeciesCatalog>(m, "SpeciesCatalog")
      .def_static("from_json", &SpeciesCatalog::from_json, py::arg("json_text"))
      .def_static("default", [] { return default_catalog(); })
      .def_property_readonly("species", [](const SpeciesCatalog& c) {
        std::vector<std::string> keys;
        for (const auto& s : c.all()) keys.push_back(s.key);
        return keys;
      })
      .def("capacity_per_cell", [](const SpeciesCatalog& c, const std::string& key, double cell_m) {
        return c.at(key).capacity_per_cell(cell_m * cell_m);
      }, py::arg("species"), py::arg("cell_m") = 2.0)
      .def("mean_dispersal_m", [](const SpeciesCatalog& c, const std::string& key) {
        py::dict d;
        for (const auto& ch : c.at(key).channels) d[py::str(ch.name)] = ch.kernel.mean_distance();
        return d;
      }, py::arg("species"));

  m.def("default_species_params_json", [] { return std::string(default_species_params_json()); });

  m.def("run_local_forecast", &run_local, py::arg("grid"), py::arg("habitat"), py::arg("patches"), py::kw_only(),
        py::arg("water") = py::none(), py::arg("catalog") = py::none(), py::arg("horizon_years") = 5,
        py::arg("n_sims") = 200, py::arg("seed") = 0, py::arg("removed_patch_ids") = std::vector<std::string>{},
        py::arg("removal_methods") = py::none(), py::arg("attribution") = true, py::arg("n_threads") = 0,
        py::arg("parameter_draws") = 0);

  m.def("run_removal_scenarios", &run_scenarios, py::arg("grid"), py::arg("habitat"), py::arg("patches"),
        py::arg("scenarios"), py::kw_only(), py::arg("water") = py::none(), py::arg("catalog") = py::none(),
        py::arg("horizon_years") = 5, py::arg("n_sims") = 200, py::arg("seed") = 0, py::arg("n_threads") = 0,
        py::arg("parameter_draws") = 0, py::arg("removal_methods") = py::none());

  m.def("synthetic_scene", &synthetic, py::arg("width") = 400, py::arg("height") = 400, py::arg("cell_m") = 2.0,
        py::arg("origin") = std::vector<double>{0.0, 0.0}, py::arg("species") = py::none(),
        py::arg("patches_per_species") = 3, py::arg("seed") = 0);

  m.def("load_property", &load_property, py::arg("property_id"), py::arg("data_dir") = "data/processed/lexington",
        py::kw_only(), py::arg("source") = py::none(), py::arg("catalog") = py::none(),
        py::arg("riparian_scale_m") = kRiparianScaleM);

  m.def("read_habitat_bundle", &read_bundle, py::arg("path") = py::none(), py::kw_only(),
        py::arg("sidecar_json") = py::none(), py::arg("npz") = py::none(), py::arg("riparian_scale_m") = kRiparianScaleM);

  m.def("patches_from_geojson", &patches_from_geojson_py, py::arg("geojson"), py::arg("grid"), py::kw_only(),
        py::arg("catalog") = py::none(), py::arg("property_id") = "", py::arg("default_point_area_m2") = 25.0);

  m.def("lonlat_to_epsg26986", [](const py::object& lon, const py::object& lat) { return project(lon, lat, true); },
        py::arg("lon"), py::arg("lat"));
  m.def("epsg26986_to_lonlat", [](const py::object& x, const py::object& y) { return project(x, y, false); },
        py::arg("x"), py::arg("y"));
  m.def("disc_cells", [](const py::dict& grid, double x, double y, double area_m2) {
          const std::vector<std::uint32_t> cells = disc_cells(grid_from_dict(grid), x, y, area_m2);
          return py::array_t<std::int64_t>(static_cast<py::ssize_t>(cells.size()),
                                           std::vector<std::int64_t>(cells.begin(), cells.end()).data());
        }, py::arg("grid"), py::arg("x"), py::arg("y"), py::arg("area_m2"));

  m.def("dispersal_kernel", &dispersal_kernel, py::arg("species"), py::arg("channel") = "seed",
        py::arg("cell_m") = 2.0, py::arg("radius_cells") = 50, py::arg("catalog") = py::none());

  m.def("run_regional_forecast", &run_regional, py::arg("baseline"), py::arg("infested"), py::kw_only(),
        py::arg("features") = py::list(), py::arg("coefficients") = py::none(), py::arg("year_effects") = py::none(),
        py::arg("link") = "logit", py::arg("horizon_years") = 5, py::arg("n_sims") = 4000, py::arg("seed") = 0,
        py::arg("n_threads") = 0);
}
