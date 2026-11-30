#include "understory/sim/synthetic_landscape.hpp"

#include <algorithm>
#include <cmath>
#include <numbers>

#include "understory/sim/convolution.hpp"
#include "understory/sim/random.hpp"

namespace understory::sim {

namespace {

constexpr double kTwoPi = 2.0 * std::numbers::pi;

double standard_normal(const Stream& stream, std::uint64_t i) {
  const double u1 = 1.0 - stream.uniform(2 * i);
  const double u2 = stream.uniform(2 * i + 1);
  return std::sqrt(-2.0 * std::log(u1)) * std::cos(kTwoPi * u2);
}

std::vector<double> gaussian_field(const GridSpec& grid, double correlation_m, const Stream& stream) {
  const int pad = static_cast<int>(std::ceil(3.0 * correlation_m / grid.cell_m));
  const int w = grid.width + 2 * pad;
  const int h = grid.height + 2 * pad;
  std::vector<double> noise(static_cast<std::size_t>(w) * h);
  for (std::size_t i = 0; i < noise.size(); ++i) noise[i] = standard_normal(stream, i);

  const DispersalKernel gaussian({{1.0, KernelComponent{KernelFamily::exponential_power, correlation_m, 2.0}}});
  const Convolver smoother(discretize(gaussian, grid.cell_m, std::min(w - 1, 3 * pad), std::min(h - 1, 3 * pad)), w, h);
  std::vector<double> smooth(noise.size());
  ConvolutionScratch scratch;
  smoother.apply(noise.data(), smooth.data(), scratch, ConvolutionMethod::fft);

  std::vector<double> field(grid.cell_count());
  for (int r = 0; r < grid.height; ++r) {
    for (int c = 0; c < grid.width; ++c) {
      field[static_cast<std::size_t>(r) * grid.width + c] = smooth[static_cast<std::size_t>(r + pad) * w + (c + pad)];
    }
  }
  double mean = 0.0;
  for (double v : field) mean += v;
  mean /= static_cast<double>(field.size());
  double var = 0.0;
  for (double v : field) var += (v - mean) * (v - mean);
  const double sd = std::sqrt(var / static_cast<double>(field.size()));
  for (double& v : field) v = (v - mean) / sd;
  return field;
}

std::vector<double> distance_to(const std::vector<std::uint8_t>& mask, const GridSpec& grid) {
  const int w = grid.width;
  const int h = grid.height;
  const double straight = grid.cell_m;
  const double diagonal = grid.cell_m * std::numbers::sqrt2;
  std::vector<double> d(mask.size());
  for (std::size_t i = 0; i < mask.size(); ++i) d[i] = mask[i] ? 0.0 : 1e30;
  auto at = [&](int r, int c) -> double& { return d[static_cast<std::size_t>(r) * w + c]; };
  for (int r = 0; r < h; ++r) {
    for (int c = 0; c < w; ++c) {
      double& v = at(r, c);
      if (c > 0) v = std::min(v, at(r, c - 1) + straight);
      if (r > 0) {
        v = std::min(v, at(r - 1, c) + straight);
        if (c > 0) v = std::min(v, at(r - 1, c - 1) + diagonal);
        if (c + 1 < w) v = std::min(v, at(r - 1, c + 1) + diagonal);
      }
    }
  }
  for (int r = h - 1; r >= 0; --r) {
    for (int c = w - 1; c >= 0; --c) {
      double& v = at(r, c);
      if (c + 1 < w) v = std::min(v, at(r, c + 1) + straight);
      if (r + 1 < h) {
        v = std::min(v, at(r + 1, c) + straight);
        if (c + 1 < w) v = std::min(v, at(r + 1, c + 1) + diagonal);
        if (c > 0) v = std::min(v, at(r + 1, c - 1) + diagonal);
      }
    }
  }
  return d;
}

double suitability(const std::string& species, double openness, double disturbance, double riparian) {
  double h = 0.25 + 0.5 * openness;
  if (species == "oriental_bittersweet") h = 0.12 + 0.6 * openness + 0.3 * disturbance;
  if (species == "burning_bush") h = 0.3 + 0.4 * (1.0 - openness) + 0.15 * disturbance;
  if (species == "tree_of_heaven") h = 0.04 + 0.15 * openness + 0.25 * disturbance + 0.45 * openness * disturbance;
  if (species == "knotweed") h = 0.03 + 0.7 * riparian + 0.25 * disturbance * openness;
  return std::clamp(h, 0.0, 1.0);
}

}

SyntheticScene make_synthetic_scene(const GridSpec& grid, const std::vector<std::string>& species,
                                    int patches_per_species, std::uint64_t seed) {
  grid.validate();
  const Stream root(seed);
  const std::size_t n = grid.cell_count();
  const double width_m = grid.width * grid.cell_m;
  const double height_m = grid.height * grid.cell_m;
  auto uniform = [&](std::uint64_t purpose, std::uint64_t i) { return root.child(purpose).uniform(i); };

  const std::vector<double> z = gaussian_field(grid, 40.0, root.child(1));

  const double stream_y0 = height_m * (0.35 + 0.3 * uniform(2, 0));
  const double amplitude = height_m * 0.08;
  const double wavelength = width_m * (0.5 + 0.3 * uniform(2, 1));
  const double phase = kTwoPi * uniform(2, 2);
  auto stream_y = [&](double x) {
    return stream_y0 + amplitude * std::sin(kTwoPi * x / wavelength + phase) +
           0.3 * amplitude * std::sin(kTwoPi * x / (0.37 * wavelength) + 2.0 * phase);
  };
  const double pond_x = width_m * 0.65;
  const double pond_y = stream_y(pond_x);
  const double trail_x0 = width_m * (0.25 + 0.2 * uniform(2, 3));
  auto trail_x = [&](double y) { return trail_x0 + 0.05 * width_m * std::sin(kTwoPi * y / height_m + phase); };
  const double half_stream = std::max(1.5, 0.75 * grid.cell_m);

  std::vector<std::uint8_t> water_mask(n, 0);
  std::vector<std::uint8_t> trail_mask(n, 0);
  for (int r = 0; r < grid.height; ++r) {
    const double y = (r + 0.5) * grid.cell_m;
    for (int c = 0; c < grid.width; ++c) {
      const double x = (c + 0.5) * grid.cell_m;
      const double px = (x - pond_x) / 30.0;
      const double py = (y - pond_y) / 18.0;
      const bool in_stream = std::abs(y - stream_y(x)) <= half_stream;
      const std::size_t i = static_cast<std::size_t>(r) * grid.width + c;
      water_mask[i] = (in_stream || px * px + py * py <= 1.0) ? 1 : 0;
      trail_mask[i] = std::abs(x - trail_x(y)) <= std::max(1.5, 0.75 * grid.cell_m) ? 1 : 0;
    }
  }
  const std::vector<double> to_water = distance_to(water_mask, grid);
  const std::vector<double> to_trail = distance_to(trail_mask, grid);

  SyntheticScene scene;
  scene.landscape.grid = grid;
  scene.landscape.water.resize(n);
  for (std::size_t i = 0; i < n; ++i) scene.landscape.water[i] = static_cast<float>(std::exp(-to_water[i] / 12.0));

  for (std::size_t s = 0; s < species.size(); ++s) {
    std::vector<float> layer(n);
    for (std::size_t i = 0; i < n; ++i) {
      const double openness = 1.0 / (1.0 + std::exp(-1.6 * z[i]));
      const double disturbance = std::exp(-to_trail[i] / 15.0);
      const double h = suitability(species[s], openness, disturbance, scene.landscape.water[i]);
      layer[i] = water_mask[i] ? 0.0f : static_cast<float>(trail_mask[i] ? 0.5 * h : h);
    }

    std::vector<double> cumulative(n);
    double total = 0.0;
    for (std::size_t i = 0; i < n; ++i) cumulative[i] = (total += std::pow(layer[i], 4.0));
    const Stream draws = root.child(100 + s);
    for (int k = 0; k < patches_per_species && total > 0.0; ++k) {
      const double target = draws.uniform(4 * static_cast<std::uint64_t>(k)) * total;
      const auto centre = static_cast<std::size_t>(
          std::upper_bound(cumulative.begin(), cumulative.end(), target) - cumulative.begin());
      const int cr = static_cast<int>(std::min(centre, n - 1) / static_cast<std::size_t>(grid.width));
      const int cc = static_cast<int>(std::min(centre, n - 1) % static_cast<std::size_t>(grid.width));
      const double radius_m = 2.0 + 3.0 * draws.uniform(4 * static_cast<std::uint64_t>(k) + 1);
      const int reach = static_cast<int>(std::ceil(radius_m / grid.cell_m));

      InitialPatch patch;
      patch.id = species[s] + "-" + std::to_string(k + 1);
      patch.species = species[s];
      patch.adults_per_cell = draws.uniform(4 * static_cast<std::uint64_t>(k) + 2) < 0.5 ? 1 : 2;
      for (int r = std::max(0, cr - reach); r <= std::min(grid.height - 1, cr + reach); ++r) {
        for (int c = std::max(0, cc - reach); c <= std::min(grid.width - 1, cc + reach); ++c) {
          const double d = std::hypot(r - cr, c - cc) * grid.cell_m;
          const std::size_t i = static_cast<std::size_t>(r) * grid.width + c;
          if ((d <= radius_m || (r == cr && c == cc)) && layer[i] > 0.0f) {
            patch.cells.push_back(static_cast<std::uint32_t>(i));
          }
        }
      }
      scene.patches.push_back(std::move(patch));
    }
    scene.landscape.habitat.emplace(species[s], std::move(layer));
  }
  return scene;
}

}
