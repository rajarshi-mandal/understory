#include "understory/sim/species.hpp"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <functional>
#include <limits>
#include <stdexcept>

#include "understory/sim/json.hpp"
#include "understory/sim/random.hpp"

namespace understory::sim {

namespace {

[[noreturn]] void fail(const std::string& path, const std::string& message) {
  throw std::invalid_argument(path + ": " + message);
}

using Sampler = std::function<double(const std::string& path, double value, double low, double high)>;

class ParamReader {
 public:
  ParamReader(std::vector<std::string> reference_keys, Sampler sampler)
      : references_(std::move(reference_keys)), sampler_(std::move(sampler)) {}

  [[nodiscard]] bool sampling() const { return static_cast<bool>(sampler_); }

  static const Json& member(const Json& object, std::string_view key, const std::string& path) {
    if (!object.is_object()) fail(path, "expected an object");
    const Json* value = object.find(key);
    if (value == nullptr) fail(path, "missing \"" + std::string(key) + "\"");
    return *value;
  }

  static const std::string& string_member(const Json& object, std::string_view key, const std::string& path) {
    const Json& value = member(object, key, path);
    if (!value.is_string()) fail(path + "." + std::string(key), "expected a string");
    return value.as_string();
  }

  double parameter(const Json& object, std::string_view key, const std::string& path) const {
    const std::string here = path + "." + std::string(key);
    const Json& node = member(object, key, path);
    if (!node.is_object()) fail(here, "expected a parameter object with value, range, units, basis, uncertain, sources");

    const Json& value_node = member(node, "value", here);
    if (!value_node.is_number()) fail(here, "value must be a number");
    const double value = value_node.as_number();

    const Json& range = member(node, "range", here);
    if (!range.is_array() || range.as_array().size() != 2 || !range.as_array()[0].is_number() ||
        !range.as_array()[1].is_number()) {
      fail(here, "range must be [low, high]");
    }
    const double lo = range.as_array()[0].as_number();
    const double hi = range.as_array()[1].as_number();
    if (!(lo <= value && value <= hi)) fail(here, "value lies outside its plausible range");

    string_member(node, "units", here);
    const std::string& basis = string_member(node, "basis", here);
    if (basis != "measured" && basis != "derived" && basis != "expert_judgment") {
      fail(here, "basis must be measured, derived or expert_judgment");
    }
    if (!member(node, "uncertain", here).is_bool()) fail(here, "uncertain must be true or false");

    const Json& sources = member(node, "sources", here);
    if (!sources.is_array() || sources.as_array().empty()) fail(here, "sources must be a non-empty array");
    for (const Json& source : sources.as_array()) {
      if (!source.is_string()) fail(here, "sources must be reference keys");
      if (std::find(references_.begin(), references_.end(), source.as_string()) == references_.end()) {
        fail(here, "unknown reference \"" + source.as_string() + "\"");
      }
    }
    return sampler_ && lo < hi ? sampler_(here, value, lo, hi) : value;
  }

  KernelComponent component(const Json& node, const std::string& path) const {
    const std::string& family_name = string_member(node, "family", path);
    KernelFamily family = KernelFamily::exponential_power;
    double shape = 1.0;
    if (family_name == "2dt") {
      family = KernelFamily::two_dt;
      shape = parameter(node, "shape", path);
    } else if (family_name == "exponential_power") {
      shape = parameter(node, "shape", path);
    } else if (family_name != "exponential") {
      fail(path + ".family", "unknown kernel family \"" + family_name + "\" (2dt, exponential_power, exponential)");
    }
    const bool has_mean = node.find("mean_distance_m") != nullptr;
    const bool has_median = node.find("median_distance_m") != nullptr;
    if (has_mean == has_median) fail(path, "give exactly one of mean_distance_m and median_distance_m");
    try {
      return has_mean ? KernelComponent::from_mean(family, parameter(node, "mean_distance_m", path), shape)
                      : KernelComponent::from_median(family, parameter(node, "median_distance_m", path), shape);
    } catch (const std::invalid_argument& e) {
      fail(path, e.what());
    }
  }

  DispersalKernel kernel(const Json& node, const std::string& path) const {
    const Json& components = member(node, "components", path);
    if (!components.is_array() || components.as_array().empty()) {
      fail(path + ".components", "expected a non-empty array");
    }
    const auto& list = components.as_array();
    std::vector<DispersalKernel::Part> parts;
    for (std::size_t i = 0; i < list.size(); ++i) {
      const std::string part_path = path + ".components[" + std::to_string(i) + "]";
      const double weight = list.size() == 1 && list[i].find("weight") == nullptr
                                ? 1.0
                                : parameter(list[i], "weight", part_path);
      parts.push_back({weight, component(list[i], part_path)});
    }
    if (sampling()) {
      double total = 0.0;
      for (const auto& part : parts) total += part.weight;
      for (auto& part : parts) part.weight /= total;
    }
    double max_distance = std::numeric_limits<double>::infinity();
    if (node.find("max_distance_m") != nullptr) max_distance = parameter(node, "max_distance_m", path);
    try {
      return DispersalKernel(std::move(parts), max_distance);
    } catch (const std::invalid_argument& e) {
      fail(path, e.what());
    }
  }

 private:
  std::vector<std::string> references_;
  Sampler sampler_;
};

SpeciesParams parse_species(const std::string& key, const Json& node, const ParamReader& reader) {
  const std::string path = "species." + key;
  SpeciesParams s;
  s.key = key;
  s.scientific_name = ParamReader::string_member(node, "scientific_name", path);

  const std::string demo_path = path + ".demography";
  const Json& demography = ParamReader::member(node, "demography", path);
  double maturity = reader.parameter(demography, "years_to_maturity", demo_path);
  if (reader.sampling()) maturity = std::max(1.0, std::round(maturity));
  if (maturity != std::floor(maturity)) fail(demo_path + ".years_to_maturity", "must be a whole number of years");
  s.years_to_maturity = static_cast<int>(maturity);
  s.fecundity = reader.parameter(demography, "fecundity", demo_path);
  s.seedling_survival = reader.parameter(demography, "seedling_survival", demo_path);
  s.juvenile_survival = reader.parameter(demography, "juvenile_survival", demo_path);
  s.adult_survival = reader.parameter(demography, "adult_survival", demo_path);
  s.max_density_per_m2 = reader.parameter(demography, "max_density_per_m2", demo_path);
  s.resprout_probability = reader.parameter(demography, "resprout_probability", demo_path);
  s.resprout_probability_young = reader.parameter(demography, "resprout_probability_young", demo_path);
  if (demography.find("resprout_probability_treated") != nullptr) {
    s.resprout_probability_treated = reader.parameter(demography, "resprout_probability_treated", demo_path);
  }

  if (const Json* habitat = node.find("habitat")) {
    s.sdm_reference_suitability = reader.parameter(*habitat, "sdm_reference_suitability", path + ".habitat");
    if (!(s.sdm_reference_suitability > 0.0 && s.sdm_reference_suitability < 1.0)) {
      fail(path + ".habitat.sdm_reference_suitability", "must lie in (0, 1)");
    }
  }

  const Json& channels = ParamReader::member(node, "dispersal", path);
  if (!channels.is_array()) fail(path + ".dispersal", "expected an array of channels");
  for (std::size_t i = 0; i < channels.as_array().size(); ++i) {
    const Json& ch = channels.as_array()[i];
    const std::string ch_path = path + ".dispersal[" + std::to_string(i) + "]";
    DispersalChannel channel;
    channel.name = ParamReader::string_member(ch, "channel", ch_path);
    channel.propagules_per_adult =
        channel.name == "seed" ? s.fecundity : reader.parameter(ch, "propagules_per_adult", ch_path);
    channel.establishment_probability = reader.parameter(ch, "establishment_probability", ch_path);
    if (const Json* water = ch.find("water_borne")) {
      if (!water->is_bool()) fail(ch_path + ".water_borne", "expected true or false");
      channel.water_borne = water->as_bool();
    }
    if (const Json* clonal = ch.find("clonal")) {
      if (!clonal->is_bool()) fail(ch_path + ".clonal", "expected true or false");
      channel.clonal = clonal->as_bool();
    }
    if (channel.clonal && channel.water_borne) fail(ch_path, "a channel cannot be both clonal and water-borne");
    try {
      channel.kernel = reader.kernel(ParamReader::member(ch, "kernel", ch_path), ch_path + ".kernel");
    } catch (const JsonError& e) {
      fail(ch_path + ".kernel", e.what());
    }
    s.channels.push_back(std::move(channel));
  }
  try {
    s.validate();
  } catch (const std::invalid_argument& e) {
    fail(path, e.what());
  }
  return s;
}

}

std::uint32_t SpeciesParams::capacity_per_cell(double cell_area_m2) const {
  const double k = std::round(max_density_per_m2 * cell_area_m2);
  return static_cast<std::uint32_t>(std::clamp(k, 1.0, 1000.0));
}

void SpeciesParams::validate() const {
  auto probability = [](double p, const char* name) {
    if (!(p >= 0.0 && p <= 1.0)) throw std::invalid_argument(std::string(name) + " must be a probability");
  };
  if (key.empty()) throw std::invalid_argument("species key must not be empty");
  if (years_to_maturity < 1 || years_to_maturity > 30) {
    throw std::invalid_argument("years_to_maturity must be between 1 and 30");
  }
  if (!(fecundity >= 0.0) || !std::isfinite(fecundity)) throw std::invalid_argument("fecundity must be >= 0");
  probability(seedling_survival, "seedling_survival");
  probability(juvenile_survival, "juvenile_survival");
  probability(adult_survival, "adult_survival");
  probability(resprout_probability, "resprout_probability");
  probability(resprout_probability_young, "resprout_probability_young");
  if (resprout_probability_treated) probability(*resprout_probability_treated, "resprout_probability_treated");
  if (!(max_density_per_m2 > 0.0) || !std::isfinite(max_density_per_m2)) {
    throw std::invalid_argument("max_density_per_m2 must be positive");
  }
  for (const auto& channel : channels) {
    if (!(channel.propagules_per_adult >= 0.0) || !std::isfinite(channel.propagules_per_adult)) {
      throw std::invalid_argument("channel " + channel.name + ": propagules_per_adult must be >= 0");
    }
    probability(channel.establishment_probability, "establishment_probability");
    if (channel.kernel.parts().empty()) throw std::invalid_argument("channel " + channel.name + " has no kernel");
  }
}

namespace {

std::vector<SpeciesParams> parse_catalog(std::string_view json_text, Sampler sampler) {
  Json root;
  try {
    root = Json::parse(json_text);
  } catch (const JsonError& e) {
    throw std::invalid_argument(std::string("species params JSON: ") + e.what());
  }
  if (!root.is_object()) fail("$", "expected an object");

  std::vector<std::string> reference_keys;
  const Json& references = ParamReader::member(root, "references", "$");
  if (!references.is_object()) fail("references", "expected an object of citations");
  for (const auto& ref : references.as_object()) {
    if (!ref.value.is_string() || ref.value.as_string().empty()) fail("references." + ref.key, "expected a citation");
    reference_keys.push_back(ref.key);
  }
  const ParamReader reader(std::move(reference_keys), std::move(sampler));

  const Json& species = ParamReader::member(root, "species", "$");
  if (!species.is_object()) fail("species", "expected an object keyed by species");
  std::vector<SpeciesParams> out;
  for (const auto& entry : species.as_object()) out.push_back(parse_species(entry.key, entry.value, reader));
  return out;
}

double triangular(double u, double low, double mode, double high) {
  const double split = (mode - low) / (high - low);
  return u < split ? low + std::sqrt(u * (high - low) * (mode - low))
                   : high - std::sqrt((1.0 - u) * (high - low) * (high - mode));
}

std::uint64_t path_hash(const std::string& path) {
  std::uint64_t h = 0xCBF29CE484222325ULL;
  for (const char c : path) {
    h ^= static_cast<unsigned char>(c);
    h *= 0x100000001B3ULL;
  }
  return h;
}

}

SpeciesCatalog SpeciesCatalog::from_json(std::string_view json_text) {
  SpeciesCatalog catalog;
  for (SpeciesParams& s : parse_catalog(json_text, nullptr)) catalog.add(std::move(s));
  catalog.json_ = std::string(json_text);
  return catalog;
}

SpeciesCatalog SpeciesCatalog::sample(const Stream& stream) const {
  if (json_.empty()) throw std::invalid_argument("parameter draws need a catalog loaded from species_params.json");
  const Sampler draw = [&stream](const std::string& path, double value, double low, double high) {
    const double u = stream.child(path_hash(path)).uniform(0);
    if (low > 0.0 && high / low >= 4.0) return std::exp(triangular(u, std::log(low), std::log(value), std::log(high)));
    return triangular(u, low, value, high);
  };
  SpeciesCatalog catalog;
  for (SpeciesParams& s : parse_catalog(json_, draw)) catalog.add(std::move(s));
  catalog.json_ = json_;
  return catalog;
}

void SpeciesCatalog::add(SpeciesParams species) {
  species.validate();
  if (find(species.key) != nullptr) throw std::invalid_argument("duplicate species \"" + species.key + "\"");
  species_.push_back(std::move(species));
}

const SpeciesParams* SpeciesCatalog::find(std::string_view key) const {
  for (const auto& s : species_) {
    if (s.key == key) return &s;
  }
  return nullptr;
}

const SpeciesParams& SpeciesCatalog::at(std::string_view key) const {
  const SpeciesParams* s = find(key);
  if (s == nullptr) throw std::out_of_range("unknown species \"" + std::string(key) + "\"");
  return *s;
}

}
