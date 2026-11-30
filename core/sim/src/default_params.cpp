#include "understory/sim/default_params.hpp"

namespace understory::sim {

namespace {
#ifdef __clang__
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wc23-extensions"
#endif
constexpr char kSpeciesParamsJson[] = {
#embed "../species_params.json"
    , 0};
#ifdef __clang__
#pragma clang diagnostic pop
#endif
}

std::string_view default_species_params_json() {
  return {kSpeciesParamsJson, sizeof(kSpeciesParamsJson) - 1};
}

}
