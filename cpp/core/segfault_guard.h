#pragma once

#ifndef _WIN32
#include "core/occt_threads.h"

#include <algorithm>
#include <vector>

#include <pthread.h>
#include <signal.h>

#include <OSD_SIGSEGV.hxx>
#include <Standard_ErrorHandler.hxx>
#endif

// OCCT dereferences a null pointer when it converts some damaged STEP files. Its conversion code
// can turn this crash into a failed shape, but only while a signal handler asks for it. While this
// guard lives, a crash of the thread that created it, or of a thread of OCCT, goes to OCCT. The
// handler belongs to the whole process, so the caller must hold a lock that allows one guard at a
// time.
//
// OCCT jumps over the destructors between the crash and its `try` block, so the guarded code must
// not hold a lock of OCCT. `STEPControl_Reader::ReadFile` holds one: call it before.
class SegfaultGuard
{
public:
  SegfaultGuard()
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
  ~SegfaultGuard()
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

  SegfaultGuard(const SegfaultGuard &) = delete;
  SegfaultGuard &operator=(const SegfaultGuard &) = delete;
  SegfaultGuard(SegfaultGuard &&) = delete;
  SegfaultGuard &operator=(SegfaultGuard &&) = delete;

#ifndef _WIN32
private:
  struct State
  {
    std::vector<pthread_t> threads;
    struct sigaction previous = {};
  };

  static State &state()
  {
    static State state;
    return state;
  }

  static void handle(int /*signal*/)
  {
    const std::vector<pthread_t> &threads = state().threads;
    if (std::any_of(threads.begin(), threads.end(),
                    [](pthread_t thread) { return pthread_equal(pthread_self(), thread) != 0; }) &&
        Standard_ErrorHandler::IsInTryBlock())
    {
      Standard_ErrorHandler::Abort(OSD_SIGSEGV("OCCT crashed"));
    }
    // Not a crash that OCCT can handle: the instruction runs again and reaches the previous
    // handler.
    sigaction(SIGSEGV, &state().previous, nullptr);
  }
#endif
};
