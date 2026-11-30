#pragma once

#include <cstdint>
#include <string>
#include <vector>

#include "understory/sim/local_model.hpp"

namespace understory::sim {

struct SyntheticScene {
  Landscape landscape;
  std::vector<InitialPatch> patches;
};

SyntheticScene make_synthetic_scene(const GridSpec& grid, const std::vector<std::string>& species,
                                    int patches_per_species, std::uint64_t seed);

}
