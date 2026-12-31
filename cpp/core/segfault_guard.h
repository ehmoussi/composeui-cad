#pragma once

#ifndef _WIN32
#include <signal.h> // IWYU pragma: export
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
  SegfaultGuard();
  ~SegfaultGuard();

  SegfaultGuard(const SegfaultGuard &) = delete;
  SegfaultGuard &operator=(const SegfaultGuard &) = delete;
  SegfaultGuard(SegfaultGuard &&) = delete;
  SegfaultGuard &operator=(SegfaultGuard &&) = delete;
};
