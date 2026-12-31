#include "core/segfault_guard.h"

#ifndef _WIN32
#include "core/occt_threads.h"

#include <algorithm>
#include <thread>
#include <vector>

#include <OSD_SIGSEGV.hxx>
#include <Standard_ErrorHandler.hxx>

namespace
{

struct State
{
  std::vector<std::thread::id> threads;
  struct sigaction previous = {};
};

State &state()
{
  static State state;
  return state;
}

void handle(int /*signal*/)
{
  const std::vector<std::thread::id> &threads = state().threads;
  if (std::find(threads.begin(), threads.end(), std::this_thread::get_id()) != threads.end() &&
      Standard_ErrorHandler::IsInTryBlock())
  {
    Standard_ErrorHandler::Abort(OSD_SIGSEGV("OCCT crashed"));
  }
  // Not a crash that OCCT can handle: the instruction runs again and reaches the previous
  // handler.
  sigaction(SIGSEGV, &state().previous, nullptr);
}

} // namespace
#endif

SegfaultGuard::SegfaultGuard()
{
#ifndef _WIN32
  state().threads = composeui_cad::list_threads();
  struct sigaction action = {};
  action.sa_handler = handle;
  // The jump leaves the handler without a return. A stack overflow needs the alternate stack.
  action.sa_flags = SA_NODEFER | SA_ONSTACK;
  sigemptyset(&action.sa_mask);
  sigaction(SIGSEGV, &action, &state().previous);
#endif
}

SegfaultGuard::~SegfaultGuard()
{
#ifndef _WIN32
  // Keep a handler that another thread installed in the meantime, for example `faulthandler`.
  struct sigaction current = {};
  sigaction(SIGSEGV, nullptr, &current);
  if (current.sa_handler == handle)
  {
    sigaction(SIGSEGV, &state().previous, nullptr);
  }
#endif
}
