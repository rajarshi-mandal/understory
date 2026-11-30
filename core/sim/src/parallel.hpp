#pragma once

#include <algorithm>
#include <atomic>
#include <cstddef>
#include <exception>
#include <mutex>
#include <thread>
#include <vector>

namespace understory::sim::detail {

inline unsigned resolve_threads(int requested, std::size_t n_tasks) {
#if defined(__EMSCRIPTEN__) && !defined(__EMSCRIPTEN_PTHREADS__)
  (void)requested;
  (void)n_tasks;
  return 1;
#else
  const unsigned hardware = std::max(1u, std::thread::hardware_concurrency());
  const unsigned wanted = requested > 0 ? static_cast<unsigned>(requested) : hardware;
  return static_cast<unsigned>(std::clamp<std::size_t>(n_tasks, 1, wanted));
#endif
}

template <class Fn>
void parallel_for(std::size_t n_tasks, unsigned n_workers, Fn&& fn) {
  if (n_workers <= 1) {
    for (std::size_t task = 0; task < n_tasks; ++task) fn(task, 0u);
    return;
  }
  std::atomic<std::size_t> next{0};
  std::atomic<bool> failed{false};
  std::exception_ptr error;
  std::mutex error_mutex;

  auto work = [&](unsigned worker) {
    while (!failed.load(std::memory_order_relaxed)) {
      const std::size_t task = next.fetch_add(1, std::memory_order_relaxed);
      if (task >= n_tasks) return;
      try {
        fn(task, worker);
      } catch (...) {
        const std::lock_guard<std::mutex> lock(error_mutex);
        if (!error) error = std::current_exception();
        failed.store(true, std::memory_order_relaxed);
      }
    }
  };

  std::vector<std::thread> threads;
  threads.reserve(n_workers - 1);
  for (unsigned worker = 1; worker < n_workers; ++worker) threads.emplace_back(work, worker);
  work(0);
  for (auto& thread : threads) thread.join();
  if (error) std::rethrow_exception(error);
}

}
