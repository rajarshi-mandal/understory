#include "understory/sim/projection.hpp"

#include <cmath>
#include <numbers>

namespace understory::sim {

namespace {

constexpr double kA = 6378137.0;
constexpr double kInverseFlattening = 298.257222101;
constexpr double kDegree = std::numbers::pi / 180.0;
constexpr double kLat1 = (42.0 + 41.0 / 60.0) * kDegree;
constexpr double kLat2 = (41.0 + 43.0 / 60.0) * kDegree;
constexpr double kLat0 = 41.0 * kDegree;
constexpr double kLon0 = -71.5 * kDegree;
constexpr double kFalseEasting = 200000.0;
constexpr double kFalseNorthing = 750000.0;

struct Lambert {
  double e;
  double n;
  double af;
  double rho0;

  double m(double lat) const { return std::cos(lat) / std::sqrt(1.0 - e * e * std::sin(lat) * std::sin(lat)); }
  double t(double lat) const {
    const double es = e * std::sin(lat);
    return std::tan(std::numbers::pi / 4.0 - lat / 2.0) / std::pow((1.0 - es) / (1.0 + es), e / 2.0);
  }

  Lambert() {
    const double f = 1.0 / kInverseFlattening;
    e = std::sqrt(2.0 * f - f * f);
    n = (std::log(m(kLat1)) - std::log(m(kLat2))) / (std::log(t(kLat1)) - std::log(t(kLat2)));
    af = kA * m(kLat1) / (n * std::pow(t(kLat1), n));
    rho0 = af * std::pow(t(kLat0), n);
  }
};

const Lambert& lambert() {
  static const Lambert l;
  return l;
}

}

std::array<double, 2> lonlat_to_epsg26986(double lon_deg, double lat_deg) {
  const Lambert& l = lambert();
  const double rho = l.af * std::pow(l.t(lat_deg * kDegree), l.n);
  const double theta = l.n * (lon_deg * kDegree - kLon0);
  return {kFalseEasting + rho * std::sin(theta), kFalseNorthing + l.rho0 - rho * std::cos(theta)};
}

std::array<double, 2> epsg26986_to_lonlat(double x_m, double y_m) {
  const Lambert& l = lambert();
  const double dx = x_m - kFalseEasting;
  const double dy = l.rho0 - (y_m - kFalseNorthing);
  const double rho = std::copysign(std::hypot(dx, dy), l.n);
  const double t = std::pow(rho / l.af, 1.0 / l.n);
  const double theta = std::atan2(dx, dy);
  double lat = std::numbers::pi / 2.0 - 2.0 * std::atan(t);
  for (int i = 0; i < 15; ++i) {
    const double es = l.e * std::sin(lat);
    const double next = std::numbers::pi / 2.0 - 2.0 * std::atan(t * std::pow((1.0 - es) / (1.0 + es), l.e / 2.0));
    if (std::abs(next - lat) < 1e-14) {
      lat = next;
      break;
    }
    lat = next;
  }
  return {(theta / l.n + kLon0) / kDegree, lat / kDegree};
}

}
