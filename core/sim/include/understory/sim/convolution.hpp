#pragma once

#include <complex>
#include <cstdint>
#include <vector>

#include "understory/sim/kernels.hpp"

namespace understory::sim {

struct ConvolutionScratch {
  std::vector<double> real;
  std::vector<std::complex<double>> spectrum;
  std::vector<std::uint32_t> sources;
};

enum class ConvolutionMethod { automatic, direct, fft };

class Convolver {
 public:
  Convolver(DiscreteKernel kernel, int width, int height);

  void apply(const double* in, double* out, ConvolutionScratch& scratch,
             ConvolutionMethod method = ConvolutionMethod::automatic) const;

  [[nodiscard]] const DiscreteKernel& kernel() const { return kernel_; }
  [[nodiscard]] std::size_t fft_width() const { return nx_; }
  [[nodiscard]] std::size_t fft_height() const { return ny_; }

 private:
  void apply_direct(const double* in, double* out, const std::vector<std::uint32_t>& sources) const;
  void apply_fft(const double* in, double* out, ConvolutionScratch& scratch) const;

  DiscreteKernel kernel_;
  int width_;
  int height_;
  std::size_t nx_;
  std::size_t ny_;
  std::vector<double> kernel_spectrum_;
  double fft_cost_;
};

std::size_t good_fft_size(std::size_t target);

}
