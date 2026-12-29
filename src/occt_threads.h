#pragma once

#include <OSD_ThreadPool.hxx>
#include <Standard_Handle.hxx>

#ifndef _WIN32
#include <condition_variable>
#include <cstddef>
#include <mutex>
#include <system_error>
#include <thread>
#include <vector>

#include <pthread.h>
#include <unistd.h>
#endif

namespace composeui_cad
{

#ifndef _WIN32
// Holds threads until a number of them came, so that they all exist at the same time.
class ThreadGate
{
public:
  explicit ThreadGate(int missing) : _missing(missing)
  {
  }

  void wait()
  {
    std::unique_lock<std::mutex> lock(_mutex);
    --_missing;
    _changed.notify_all();
    _changed.wait(lock, [this] { return _missing <= 0; });
  }

  void open()
  {
    const std::scoped_lock lock(_mutex);
    _missing = 0;
    _changed.notify_all();
  }

private:
  std::mutex _mutex;
  std::condition_variable _changed;
  int _missing;
};

// Tell whether the system lets this process start so many threads. A container or a shared machine
// can limit them.
inline bool can_start_threads(int count)
{
  ThreadGate gate(count);
  std::vector<std::thread> threads;
  threads.reserve(static_cast<std::size_t>(count));
  bool started = true;
  try
  {
    for (int index = 0; index < count; ++index)
    {
      threads.emplace_back([&gate] { gate.wait(); });
    }
  }
  catch (const std::system_error &)
  {
    started = false;
    gate.open();
  }
  for (std::thread &thread : threads)
  {
    thread.join();
  }
  return started;
}
#endif

// Tell whether OCCT can use its threads. OCCT waits forever for a thread that does not exist: one
// that the system refused to start, or one that only the parent of a process created with `fork`
// has. Call this before each parallel work: the first call tells which process starts the threads.
inline bool can_use_threads()
{
#ifdef _WIN32
  return true;
#else
  static const pid_t owner = [] {
    const Handle(OSD_ThreadPool) &pool = OSD_ThreadPool::DefaultPool();
    // Keep the threads until the process ends: the end of a child process would also wait for them.
    pool->IncrementRefCounter();
    // The current thread is one of the pool.
    return can_start_threads(pool->NbThreads() - 1) ? getpid() : pid_t{0};
  }();
  return getpid() == owner;
#endif
}

#ifndef _WIN32
// The threads that OCCT uses for a parallel work, with the current one.
inline std::vector<pthread_t> list_threads()
{
  if (!can_use_threads())
  {
    return {pthread_self()};
  }
  OSD_ThreadPool::Launcher launcher(*OSD_ThreadPool::DefaultPool());
  const int count = launcher.NbThreads();
  std::vector<pthread_t> threads(static_cast<std::size_t>(count));
  // Each thread takes only one index, because it does not end before the others start.
  ThreadGate gate(count);
  launcher.Perform(0, count, [&](int /*thread*/, int index) {
    threads.at(static_cast<std::size_t>(index)) = pthread_self();
    gate.wait();
  });
  return threads;
}
#endif

} // namespace composeui_cad
