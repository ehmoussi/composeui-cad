#pragma once

#ifndef _WIN32
#include <thread>
#include <vector>
#endif

namespace composeui_cad
{

// Tell whether OCCT can use its threads. OCCT waits forever for a thread that does not exist: one
// that the system refused to start, or one that only the parent of a process created with `fork`
// has. Call this before each parallel work: the first call tells which process starts the threads.
bool can_use_threads();

#ifndef _WIN32
// The threads that OCCT uses for a parallel work, with the current one.
std::vector<std::thread::id> list_threads();
#endif

} // namespace composeui_cad
