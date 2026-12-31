---
name: state-machines
description: "Use before adding, changing, reviewing, or debugging code in composeui-cad that holds state over time, even when nobody calls it a state machine: native or Python object lifetimes, ownership, an OpenGL context that is current, lost, or recreated, a flag or optional field that says where something is in its life, Qt callbacks and events, retries, threads, locks, files, cancellation, setup and teardown, or other order-dependent operations."
---

# State Machines

Most lifecycle bugs in this package come from code that is a state machine without being written
as one. A viewer, a Qt context, and an error flag together make several states. If nobody decides
what each event does in each state, a late event takes the path of the normal case.

To decide whether to use this procedure, ask: can the result be wrong because of when an event
arrives, or which one comes first? If not, stop here. The lists below are starting points, not a
complete inventory: the method is the table.

## Find the states

Look for these signs in the Python and C++ code that the change touches:

- **Fields that change together,** such as `_viewer`, `viewer_error`, and `initialization_error`.
- **Pairs:** create and close, make current and done current, acquire and release.
- **Events that Qt can repeat, reorder, or omit.** Qt can destroy and recreate a context while it
  shows or reparents a widget. It does not call `initializeGL()` when it cannot create a context.
- **Two views of the same state.** `QOpenGLContext.currentContext()` can name a context that is no
  longer current in EGL or WGL. Check the native state before a native operation.
- **Objects with two owners or two lives:** a Python wrapper and its `QObject`, a Python `Viewer`
  and its OCCT handles, an OCCT object and the context that it borrows.
- **Work that outlives its caller:** a queued Qt event, a callback, a timer, or a thread.
- **Shared mutable data, locks, retries, and files being replaced.**

Do not guess the order of Qt's events. Record it on each platform that matters with a small
script that prints each callback.

## Write the table

Do this before the code. Keep the table in your notes or in the review.

1. **Name the states,** also those that nobody wrote down, such as "closed, cleanup pending" or
   "context lost, viewer kept".
2. **List the events, also in an unusual order:** a failed setup, a second close, a retry during
   a failure, a context destroyed after the Python wrapper, an error in a callback.
3. **Cross every state with every event.** Each cell says: do it, ignore it, refuse it, or
   "cannot happen", with the code or library contract that guarantees it. An empty cell is a bug
   that has not happened yet. Merge the states that answer every event alike.
4. **List what must never be true together,** such as an OCCT destructor that runs without its
   owning context.

For example, `QtCadWidget`, in part:

| State | Paint | Retry | Close | Context destroyed |
| --- | --- | --- | --- | --- |
| No viewer, no error | Create the viewer | Request a paint | Nothing to release | Nothing to release |
| Initialization failed | Report nothing again | Clear the error, request a paint | Clear the error | Keep the error |
| Viewer ready | Draw | Clear a paint error, request a paint | Release the viewer | Release the viewer |
| Viewer invalid | Do not draw | Release it, then request a paint | Release it | Make one final attempt, then forget it |
| Cleanup pending | Do not draw | Try cleanup again | Try cleanup again | Make one final attempt, then forget it |

Here, "Retry" is `retry_rendering()` once a viewer exists, and `retry_initialization()` before.
Write the table of the code in front of you: this one can be out of date.

## Answers that often apply

- **Each native resource has one owner at each moment.** Give it an owner on the line that creates
  it, and release it when setup fails. Check nanobind's return-value and lifetime policies before
  you expose a reference or a pointer.
- **Release GL resources only with their owning context current.** If that context is lost for
  ever, keep the resources until the process exits, as `quarantine_if_unsafe` does.
- **Restore what was there before,** not a constant: the previous context and surfaces, also when
  there was none. Report a failed restoration together with the first error.
- **Invalid is not released.** `Viewer.invalidate()` stops use; `Viewer.close()` releases. Make a
  repeated close safe.
- **A replacement context never gets the old context's viewer.**
- **Keep the last good state until the new one is ready.** The viewer prepares a new shape before
  it removes the current one. For a file, write beside it, then rename.
- **Report one failure once.** A repeated event with the same error adds no report. A retry that
  the user asks for reports again.
- **A callback must not keep its widget alive,** nor use a destroyed one. Hold a weak reference and
  check `isalive`.
- **Catch only the failure that you mean.** Do not run a callback again because it raised.
- **Operations and measurements share one lock, without the GIL.** See "Rules of the native code" in
  the `cpp-style` skill, also for a change to Python threads.
- **"No longer wanted" is not "stopped".** Dropping a result does not stop a thread. Establish who
  joins it. Do not wait for the main thread while you hold a lock or the GIL that it needs.

## Prove it

Follow the `test-audit` skill. Each test must fail without the fix, for the intended reason.

- Drive each order through the real widget: show, close, reopen, reparent, destroy.
- Cause the native failure with a shim, as `tests/egl_failure_shim.c` does. Do not replace the
  viewer with a mock that implements the behavior under test.
- Run a possible crash or deadlock in a child process with a timeout.
- Hold a race with events or barriers and use bounded waits. A fixed sleep does not prove an order.
- Test a cell answered "ignore" or "refuse" too. The test must fail if the guard goes away.

## Report

Say which state machine the change touches, which cells it adds or changes, and which orders you
checked and did not check. Before you change an existing path, find all its callers: a behavior
that looks wrong for one can be what another needs.

If the table has many states, or a bug came from a missing cell, propose to make the states
explicit, for example with one field instead of several flags that must agree. Make this a
separate change unless the fix needs it.
