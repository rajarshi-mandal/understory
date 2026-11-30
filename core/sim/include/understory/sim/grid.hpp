#pragma once

#include <cstddef>
#include <cstdint>

namespace understory::sim {

struct GridSpec {
  double origin_x = 0.0;
  double origin_y = 0.0;
  double cell_m = 2.0;
  int width = 0;
  int height = 0;

  [[nodiscard]] std::size_t cell_count() const {
    return static_cast<std::size_t>(width) * static_cast<std::size_t>(height);
  }
  [[nodiscard]] double cell_area_m2() const { return cell_m * cell_m; }
  [[nodiscard]] double cell_center_x(int col) const { return origin_x + (col + 0.5) * cell_m; }
  [[nodiscard]] double cell_center_y(int row) const { return origin_y - (row + 0.5) * cell_m; }

  void validate() const;
};

}
