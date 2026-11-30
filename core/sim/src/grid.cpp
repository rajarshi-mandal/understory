#include "understory/sim/grid.hpp"

#include <cmath>
#include <stdexcept>

namespace understory::sim {

void GridSpec::validate() const {
  if (width <= 0 || height <= 0) {
    throw std::invalid_argument("grid width and height must be positive");
  }
  if (static_cast<double>(width) * height > 4.0e7) {
    throw std::invalid_argument("grid has more than 40 million cells");
  }
  if (!(cell_m > 0.0) || !std::isfinite(cell_m)) {
    throw std::invalid_argument("grid cell_m must be a positive number of metres");
  }
  if (!std::isfinite(origin_x) || !std::isfinite(origin_y)) {
    throw std::invalid_argument("grid origin must be finite");
  }
}

}
