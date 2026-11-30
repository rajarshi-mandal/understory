#pragma once

#include <cstddef>
#include <cstdint>
#include <map>
#include <span>
#include <string>
#include <vector>

namespace understory::sim::detail {

struct NpyArray {
  std::vector<std::size_t> shape;
  std::vector<float> values;
};

std::map<std::string, NpyArray> read_npz(std::span<const std::uint8_t> archive);

NpyArray read_npy(std::span<const std::uint8_t> bytes);

}
