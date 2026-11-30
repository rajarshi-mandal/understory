#include "understory/sim/convolution.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>

#define POCKETFFT_NO_MULTITHREADING
#include "../third_party/pocketfft/pocketfft_hdronly.h"

namespace understory::sim {

namespace {

using Complex = std::complex<double>;
constexpr std::ptrdiff_t kRealBytes = sizeof(double);
constexpr std::ptrdiff_t kComplexBytes = sizeof(Complex);

constexpr double kFftCostFactor = 2.0;

}

std::size_t good_fft_size(std::size_t target) {
  for (std::size_t n = std::max<std::size_t>(target, 1);; ++n) {
    std::size_t m = n;
    for (std::size_t p : {2, 3, 5, 7}) {
      while (m % p == 0) m /= p;
    }
    if (m == 1) return n;
  }
}

Convolver::Convolver(DiscreteKernel kernel, int width, int height)
    : kernel_(std::move(kernel)), width_(width), height_(height) {
  if (width_ <= 0 || height_ <= 0) throw std::invalid_argument("convolution grid must be non-empty");
  if (kernel_.radius_x >= width_ || kernel_.radius_y >= height_) {
    throw std::invalid_argument("kernel radius must be smaller than the grid");
  }
  nx_ = good_fft_size(static_cast<std::size_t>(width_ + kernel_.radius_x));
  ny_ = good_fft_size(static_cast<std::size_t>(height_ + kernel_.radius_y));
  const std::size_t nxc = nx_ / 2 + 1;

  std::vector<double> padded(nx_ * ny_, 0.0);
  for (int dy = -kernel_.radius_y; dy <= kernel_.radius_y; ++dy) {
    const std::size_t row = static_cast<std::size_t>((dy + static_cast<long>(ny_)) % static_cast<long>(ny_));
    for (int dx = -kernel_.radius_x; dx <= kernel_.radius_x; ++dx) {
      const std::size_t col = static_cast<std::size_t>((dx + static_cast<long>(nx_)) % static_cast<long>(nx_));
      padded[row * nx_ + col] = kernel_.at(dx, dy);
    }
  }
  std::vector<Complex> spectrum(ny_ * nxc);
  const double scale = 1.0 / (static_cast<double>(nx_) * static_cast<double>(ny_));
  pocketfft::r2c<double>({ny_, nx_}, {static_cast<std::ptrdiff_t>(nx_) * kRealBytes, kRealBytes},
                         {static_cast<std::ptrdiff_t>(nxc) * kComplexBytes, kComplexBytes}, {0, 1},
                         pocketfft::FORWARD, padded.data(), spectrum.data(), scale);
  kernel_spectrum_.resize(spectrum.size());
  for (std::size_t i = 0; i < spectrum.size(); ++i) kernel_spectrum_[i] = spectrum[i].real();

  const double n_total = static_cast<double>(nx_) * static_cast<double>(ny_);
  fft_cost_ = kFftCostFactor * n_total * std::log2(n_total);
}

void Convolver::apply(const double* in, double* out, ConvolutionScratch& scratch,
                      ConvolutionMethod method) const {
  const std::size_t n = static_cast<std::size_t>(width_) * static_cast<std::size_t>(height_);
  scratch.sources.clear();
  for (std::size_t i = 0; i < n; ++i) {
    if (in[i] != 0.0) scratch.sources.push_back(static_cast<std::uint32_t>(i));
  }
  if (scratch.sources.empty()) {
    std::fill(out, out + n, 0.0);
    return;
  }
  if (method == ConvolutionMethod::automatic) {
    const double footprint = static_cast<double>(kernel_.row_length()) * (2.0 * kernel_.radius_y + 1.0);
    const double direct_cost = footprint * static_cast<double>(scratch.sources.size());
    method = direct_cost <= fft_cost_ ? ConvolutionMethod::direct : ConvolutionMethod::fft;
  }
  if (method == ConvolutionMethod::direct) {
    apply_direct(in, out, scratch.sources);
  } else {
    apply_fft(in, out, scratch);
  }
}

void Convolver::apply_direct(const double* in, double* out, const std::vector<std::uint32_t>& sources) const {
  const std::size_t n = static_cast<std::size_t>(width_) * static_cast<std::size_t>(height_);
  std::fill(out, out + n, 0.0);
  const int rx = kernel_.radius_x;
  const int ry = kernel_.radius_y;
  for (const std::uint32_t source : sources) {
    const int sy = static_cast<int>(source / static_cast<std::uint32_t>(width_));
    const int sx = static_cast<int>(source % static_cast<std::uint32_t>(width_));
    const double value = in[source];
    const int dy_lo = std::max(-ry, -sy);
    const int dy_hi = std::min(ry, height_ - 1 - sy);
    const int dx_lo = std::max(-rx, -sx);
    const int dx_hi = std::min(rx, width_ - 1 - sx);
    for (int dy = dy_lo; dy <= dy_hi; ++dy) {
      double* out_row = out + static_cast<std::size_t>(sy + dy) * width_ + sx;
      const double* k_row = kernel_.weights.data() + static_cast<std::size_t>(dy + ry) * kernel_.row_length() + rx;
      for (int dx = dx_lo; dx <= dx_hi; ++dx) out_row[dx] += value * k_row[dx];
    }
  }
}

void Convolver::apply_fft(const double* in, double* out, ConvolutionScratch& scratch) const {
  const std::size_t nxc = nx_ / 2 + 1;
  const std::size_t width = static_cast<std::size_t>(width_);
  const std::size_t height = static_cast<std::size_t>(height_);
  scratch.real.resize(nx_ * ny_);
  scratch.spectrum.resize(ny_ * nxc);
  double* real = scratch.real.data();
  Complex* spectrum = scratch.spectrum.data();

  const std::size_t row_lo = scratch.sources.front() / width;
  const std::size_t row_hi = scratch.sources.back() / width + 1;
  for (std::size_t r = row_lo; r < row_hi; ++r) {
    std::copy(in + r * width, in + (r + 1) * width, real + r * nx_);
    std::fill(real + r * nx_ + width, real + (r + 1) * nx_, 0.0);
  }

  const pocketfft::stride_t real_strides = {static_cast<std::ptrdiff_t>(nx_) * kRealBytes, kRealBytes};
  const pocketfft::stride_t complex_strides = {static_cast<std::ptrdiff_t>(nxc) * kComplexBytes, kComplexBytes};

  pocketfft::r2c<double>({row_hi - row_lo, nx_}, real_strides, complex_strides, 1, pocketfft::FORWARD,
                         real + row_lo * nx_, spectrum + row_lo * nxc, 1.0);
  std::fill(spectrum, spectrum + row_lo * nxc, Complex(0.0));
  std::fill(spectrum + row_hi * nxc, spectrum + ny_ * nxc, Complex(0.0));
  pocketfft::c2c<double>({ny_, nxc}, complex_strides, complex_strides, {0}, pocketfft::FORWARD, spectrum, spectrum,
                         1.0);

  const double* kernel_spectrum = kernel_spectrum_.data();
  for (std::size_t i = 0; i < ny_ * nxc; ++i) spectrum[i] *= kernel_spectrum[i];

  pocketfft::c2c<double>({ny_, nxc}, complex_strides, complex_strides, {0}, pocketfft::BACKWARD, spectrum, spectrum,
                         1.0);
  pocketfft::c2r<double>({height, nx_}, complex_strides, real_strides, 1, pocketfft::BACKWARD, spectrum, real, 1.0);

  for (std::size_t r = 0; r < height; ++r) {
    const double* src = real + r * nx_;
    double* dst = out + r * width;
    for (std::size_t c = 0; c < width; ++c) dst[c] = std::max(0.0, src[c]);
  }
}

}
