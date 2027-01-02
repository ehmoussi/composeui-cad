---
name: test-audit
description: "Use when writing, changing, reviewing, or auditing composeui-cad tests, including Python-to-C++ bindings, Qt widgets, packaging, native lifetimes, concurrency, and property-based tests. Focus on independent behavioral evidence and avoid redundant implementation-coupled tests."
---

# Test Audit

`make test` runs all the tests on X11, then the widget tests on native Wayland, with software
OpenGL. `AGENTS.md` ("Tests") gives the commands, and `docs/technical-guide/development.md`
("Run the tests") their limits. Do not claim that a CI workflow
or hardware rendering works until it is checked.

## Authoring gate

Before you add a test, answer these questions. A missing answer means: do not add it yet.

1. What observable behavior or independent contract does it protect?
2. What credible regression makes it fail?
3. Why do existing tests not catch that failure? Prefer a new `parametrize` case to a
   near-duplicate test.
4. Does it need production code that no production caller needs? If so, test at the real boundary.
5. If timing matters, how does it prove that the intended order occurred?
6. Can a type make the failure impossible? If so, change the type instead (`AGENTS.md`, "Code
   style").

A refactor that preserves behavior should not break the test. A regression test must fail on the
code before the fix, for the intended reason.

## Choose the boundary

- **Widget behavior:** a real `QtCadWidget` with `qtbot`. Act with Qt mouse
  and window events, not direct handler calls. Assert on the rendered image, the signals, and the
  public attributes.
- **Native behavior:** the Python API. Check return values, types, errors, and edge cases with
  expected results that do not come from the code under test.
- **Web view:** a page in Chromium, with `open_page` of `tests/web.py`. Act with the mouse of the
  page. Assert on its pixels, and on the signals of the view. Requests that a page never sends, such
  as a false number, go to the server directly. For the labels, `tests/test_web_labels.py` records
  what the script draws, and compares the places with those of Qt.
- **Qt platform or OpenGL integration:** a child process for each case. Qt reads
  `QT_QPA_PLATFORM` when the application starts, and `QT_XCB_GL_INTEGRATION` when it first needs
  OpenGL. Set or remove them explicitly: a child process inherits `xcb` or `wayland` from its
  suite, and `xcb_egl` from the widget module that the test imports. The Wayland suite has
  no `DISPLAY`: skip a case that needs X11.
- **Native failure:** a small `LD_PRELOAD` shim that makes one real call fail, such as
  `tests/egl_failure_shim.c` or `tests/occt_display_failure_shim.cpp`. Load it with `add_shim` of
  `tests/preload.py`, so that `make test-memory-errors` still works.
- **Crash, deadlock, or destruction order:** a child process with a timeout. Assert on its return
  code, and show its output on failure.
- **Windows:** `scripts/test_windows_wheel.py` lists the files that run there, on the wheel. Read the
  native context with `tests/native_context.py`. Mark a test that needs EGL, X11, or `LD_PRELOAD`.
- **Build or packaging:** a real build or an installed wheel, outside the source tree. A test in
  the source tree can miss a missing library.

Check that both suites report a new widget test as passed. A case that needs X11 passes only in the
X11 suite. The Wayland suite runs only the files in `WAYLAND_TESTS` of `scripts/test_backends.py`:
add a new file that creates a widget.

Keep `src/composeui_cad/_core.pyi` consistent with `core.cpp`, `item_bindings.h`,
`locked_operations.h`, and `display_data.h` in `cpp/core/`, and `_viewer.pyi` with `viewer.cpp` and
`native_viewer.h` in `cpp/viewer/`. Static checks complement runtime tests; neither proves the
other.

## Wait for the result, not for time

- Wait on the state or signal that the test reads: `qtbot.waitUntil(...)`,
  `qtbot.waitSignal(...)`, `with qtbot.wait_exposed(widget): widget.show()`, or
  `QTest.qWaitForWindowExposed(...)` in a child process, and check its result. Without `with`,
  `qtbot.wait_exposed(...)` does not wait.
- `grabFramebuffer()` draws at once. `update()` only requests a paint. On the `offscreen` platform,
  `repaint()` can return without calling `paintGL()`.
- For threads, use joins, events, barriers, or bounded condition waits. A fixed sleep does not
  prove an order.
- On Wayland, a window can still be unexposed after `processEvents()`. Wait for its exposure before
  you use what the first paint creates.
- Fix a flaky test from a failure that you can cause. Do not hide it with a retry.

## Property-based tests

Use one when a pure rule, a round trip, or another implementation gives a useful oracle.
Hypothesis is not a project dependency: add it only when the task authorizes it. Do not use it for
rendered widgets, which are too slow for many inputs. Keep each input that found a bug as a fixed
case, and do not discard unexpected exceptions.

## Junk patterns

Reject a new test that matches one of these, and look for them in an audit:

- no assertion, or an assertion only that code ran, to raise coverage;
- a value set and read back without passing through the widget or the native code;
- an expected value that the code under test produced;
- a mock that implements the behavior that the test checks;
- an assertion on private calls that a real widget test already covers;
- a copied list of exports, fields, or build options that must change with each refactor;
- an exact copy of a message, when only one part of it is the contract;
- a test that passes for an unrelated reason, such as a skip or an error from another guard;
- a name that promises more than the inputs exercise;
- a fixed pause before reading the result of asynchronous work.

A private function or a patch is acceptable when no real event can reach a defensive path. Say why
in a comment.

## Audit existing tests

Read the full test, its production owner, callers, neighboring tests, and history before you
remove it. For each candidate, record:

- its name and location, and the failure that it can detect;
- the stronger test that remains, or why none is needed;
- the production or support code that the removal unlocks;
- the risk, and the command that validates the change.

Keep a test of an independent contract or a credible regression even if it is slow or looks like
another one. Keep tests of public API, errors, object lifetime, context restoration, Python 3.9
compatibility, and packaging. If a test fails before your change, treat it as a possible product
bug. For a broad audit, report the evidence of each test that you delete.

## Validation

1. Run the affected tests, as `AGENTS.md` ("Tests") describes.
2. Break the protected code temporarily and check that the test fails for the intended reason.
   Restore the code without discarding other work.
3. For a timing test, delay the work or hold it with an event. The test must still pass.
4. Run `make test-memory-errors` after a change of C++ code that uses pointers, indices, or
   lifetimes.
5. Run `make check` and `git diff --check`. `make check-python` is enough when no C or C++ changes.
6. The CI of the pull request runs the full `make test`: do not run it before. Say until
   then that the full suite and the coverage did not run. Once it ran, compare its passed and
   skipped counts with those of `main`, and explain a difference.
7. Report the checks that ran and those that could not. Coverage is a signal, not proof of a
   useful assertion.
