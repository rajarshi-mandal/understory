#pragma once

#include <cstdint>
#include <vector>

#include "understory/sim/convolution.hpp"
#include "understory/sim/local_model.hpp"
#include "understory/sim/random.hpp"

namespace understory::sim::detail {

struct ChannelModel {
  double coefficient = 0.0;
  bool water_borne = false;
  bool clonal = false;
  Convolver convolver;
  std::vector<double> water_source_weight;
};

struct SpeciesModel {
  const SpeciesParams* params = nullptr;
  std::uint64_t stream_id = 0;
  int stages = 2;
  std::uint32_t capacity = 1;
  std::vector<double> stage_survival;
  const float* habitat = nullptr;
  std::vector<ChannelModel> channels;
  std::vector<std::uint16_t> initial_adults;
};

struct SpeciesWorkspace {
  std::vector<std::uint16_t> counts;
  std::vector<double> adults;
  std::vector<double> established;
  std::vector<double> water_sources;
  std::vector<double> rain;
  std::vector<double> lambda;
  std::vector<double> lambda_clonal;
  ConvolutionScratch scratch;
};

inline std::uint8_t removal_code(RemovalMethod method) { return static_cast<std::uint8_t>(1 + static_cast<int>(method)); }

void simulate_species(const SpeciesModel& model, const Landscape& landscape, int horizon, const Stream& stream,
                      const std::vector<std::uint8_t>& removed, SpeciesWorkspace& ws, std::uint8_t* occupancy);

}
