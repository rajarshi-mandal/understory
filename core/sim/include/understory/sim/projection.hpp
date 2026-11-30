#pragma once

#include <array>

namespace understory::sim {

std::array<double, 2> lonlat_to_epsg26986(double lon_deg, double lat_deg);

std::array<double, 2> epsg26986_to_lonlat(double x_m, double y_m);

}
