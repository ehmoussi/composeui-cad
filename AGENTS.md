# AGENTS.md

`composeui-cad` aims to provide CAD widgets for ComposeUI. The Qt prototypes can load and
display STEP files and select a whole object. ComposeUI integration and the web widget are
not implemented yet.

The project is currently an early-stage Python package with a native C++ extension built with
nanobind. Its native extension links Open CASCADE Technology (OCCT) for STEP loading and
visualization.

## Setup and commands

- Use `uv`; the project supports Python 3.9 and later, and `.python-version` pins 3.9.
- A C++ compiler and the native build tools required by scikit-build-core and CMake are
  needed to build the extension. Build dependencies include nanobind and setuptools-scm.
- Run Python tools through `uv run` rather than a global installation.

```bash
make download-occt        # fetch and SHA-256-verify OCCT V8_0_1 into vendors/occt
make build-occt           # download and build both OCCT variants
make install-occt         # build and install both OCCT variants
make install-occt-x11     # build and install only the X11 variant
make install-occt-egl     # build and install only the EGL variant
uv sync --group dev       # install the project with the EGL extension (the default)
make format               # ruff format
make check_fix            # ruff check --fix
make lint                 # format and fix lint
make check                # check formatting, lint, and types without modifying files
uv run ruff check         # lint without modifying files
QT_XCB_GL_INTEGRATION=xcb_egl uv run python -m examples.qt_wayland  # EGL example on X11
uv run python -m examples.qt_window  # X11 example; needs the X11 extension build
```

`make download-occt` leaves an existing unrecognized directory or an OCCT Git checkout at
the wrong revision untouched. A matching Git checkout is accepted without archive hash
verification. Downloaded OCCT sources are ignored by Git; do not edit or commit them as
project code.

`make build-occt` requires CMake, a C++ compiler, and the dependencies required by OCCT's
enabled modules. The default configuration requires Tcl, Tk, FreeType, and EGL development
headers, among other platform dependencies. It builds the X11 and EGL Release configurations
without installing them or linking them to the Python extension. Use `make build-occt-x11` or
`make build-occt-egl` to build only one variant. Pass additional CMake options with
`OCCT_CMAKE_ARGS` and set `OCCT_BUILD_JOBS` to change the default of four parallel jobs.
`make install-occt` builds and installs both variants. The X11 installation defaults to
`vendors/occt-install`; set `OCCT_INSTALL_PREFIX` to change it. The EGL installation defaults to
`vendors/occt-wayland-install`; set `OCCT_EGL_INSTALL_PREFIX` to change it. Use separate
installation directories. On Linux, OCCT's installed libraries use relative runtime paths.
The editable extension records the OCCT library directory
found by CMake. Reinstall OCCT and rebuild the editable package after changing runtime paths;
the editable package depends on that installation remaining at the recorded path.

The inherited type checker targets other than `make mypy` refer to undefined dependency groups.
Verify and update these targets when setting up the corresponding workflows. Avoid `make clean`
without inspecting it first: it removes build artifacts and searches the entire working tree,
including downloaded dependencies.

The X11 variant builds with `USE_XLIB=ON` in `build/occt`; the EGL variant builds with
`USE_XLIB=OFF` in `build/occt-egl`.

The CMake option `COMPOSEUI_CAD_USE_EGL` defaults to `ON`. It selects the EGL viewer and adds
`vendors/occt-wayland-install` to `CMAKE_PREFIX_PATH`; `OFF` selects the X11 viewer and
`vendors/occt-install`. The editable package and the wheel use the EGL variant by default. To
build the X11 extension, pass
`--config-settings-package 'composeui-cad:cmake.define.COMPOSEUI_CAD_USE_EGL=OFF'` with
`--reinstall-package composeui-cad` to `uv sync`.

`make test` builds isolated X11 and EGL extensions against the two OCCT installations. It runs
three suites, one after the other: the X11 suite under Xvfb, the EGL widget tests under Xvfb, and
the EGL widget tests on native Wayland in a private headless Weston. All use software OpenGL. It
then checks their combined Python coverage against the 100% threshold. It requires both OCCT
installations, `xvfb-run`, Xauth, Weston, X11, GLX, and EGL support. To use an existing X11 display,
run `make test TEST_RUNNER=`. These tests do not verify hardware acceleration or real pointer input.

`.github/workflows/linux.yml` configures a Linux job to build both OCCT variants, repair and
smoke-test an EGL wheel, and run `make test`. The repair excludes the glvnd libraries
(`libEGL`, `libOpenGL`, `libGLdispatch`): bundled copies crash on import with the system's
`libGLX`. This workflow has not been verified on a GitHub Actions runner.

## Project layout

```text
src/composeui_cad/__init__.py        # public Python API
src/composeui_cad/_core.pyi          # type stub for the native extension
src/composeui_cad/qteglcadwidget.py  # Qt widget for the EGL variant (the default)
src/composeui_cad/qtcadwidget.py     # Qt widget for the X11 (GLX) variant
src/composeui_cad/py.typed           # marks the package as typed
src/composeui_cad/_version.py        # generated by setuptools-scm
src/main.cpp                         # nanobind module and native viewer
src/egl_operation.h                  # runs a native operation and restores the EGL context
examples/                            # one Qt example for each widget
scripts/test_backends.py             # builds and tests both variants (`make test`)
tests/                               # pytest suite, C and C++ test shims, STEP fixtures
CMakeLists.txt                       # builds and installs the _core extension
pyproject.toml                       # package, build, lint and development configuration
Makefile                             # development commands and OCCT download
.agents/skills/                      # focused workflows for coding agents
.claude/skills                       # link to .agents/skills, where Claude Code reads them
```

`README.md` is the user documentation. `build/`, `.venv/`, and `vendors/` are local build or
dependency artifacts, not sources to edit for a feature.

## Architecture rules

- **One extension links one OCCT build.** OCCT chooses GLX or EGL when it is compiled. Do not
  load both variants in one process, and do not put both in one wheel.
- **The native code does not depend on Qt or ComposeUI.** `src/main.cpp` works with the current
  EGL context, or with an X11 window ID. A message that names a Qt setting belongs in the widget.
- **`import composeui_cad` does not import Qt.** Qt is the optional `qt` extra: only the widget
  modules import it.
- **Export the same names in both variants when a module imports them.** The X11 tests also
  import `qteglcadwidget.py`. Give the other variant a harmless result, as
  `_egl_context_is_current` does.
- **An EGL viewer operation leaves the caller's context as it found it.** Run it through
  `run_viewer_operation`, which restores the previous context and surfaces.
- **An exception does not cross a Qt callback.** A paint, input, or initialization callback
  reports its error through a signal and an attribute, such as `initialization_failed` and
  `initialization_error`. It reports the same error once until a retry, a close, or a success.
- **A viewer that can be half changed becomes invalid.** Raise `ViewerInvalidError` and let the
  widget create a new viewer. Do not continue with an unknown OCCT state.

## Skills

Load the relevant skill before starting the work it covers:

- `documentation-style`: create, edit, move, or review documentation, docstrings,
  `AGENTS.md`, or repository skills.
- `state-machines`: add, change, review, or debug order-dependent state, including native
  ownership and lifetimes, callbacks, threads, locks, files, and cleanup.
- `test-audit`: write, change, review, or audit tests, including binding and packaging tests.
- `performance`: change code whose cost grows with the model or runs at each frame or input
  event, or propose a speed-up.

Keep these skills consistent with the repository when its build, architecture, or workflows
change. Do not assume that a feature mentioned as a future example is already implemented.

## Code style

- Keep Python 3.9 compatibility. Follow the existing formatting and Ruff configuration in
  `pyproject.toml` (100-character lines, all lint rules selected with listed exceptions).
- Keep public Python APIs typed. When changing native exports, update the corresponding
  declarations in `src/composeui_cad/_core.pyi` and Python exports or wrappers as needed.
- Keep the nanobind module name, CMake target, installation destination, and Python import
  path consistent. Update the build configuration when adding native sources or libraries.
- `_version.py` is generated by setuptools-scm; change version configuration rather than
  hand-editing generated version data.
- Do not assume OCCT is linked, available on the system, or included in a wheel merely
  because its source has been downloaded. Make build and packaging requirements explicit
  when introducing an OCCT dependency.
- Start each Python module with `from __future__ import annotations`, after its docstring. Ruff
  enforces it. Put an import that only typing needs under `if TYPE_CHECKING:`.
- Mark a method that overrides a base class's method with `@override` from `typing_extensions`.
- Import Qt through `qtpy`, never directly from `PySide6` or `PyQt*`. `qtcadwidget.py` still has
  direct imports: do not copy them.
- Fix a lint error instead of adding `noqa`. A justified `noqa` gives its reason, for example
  `# noqa: BLE001  # Do not raise across a Qt callback.`
- Prefer a type that makes an invalid state impossible to a test that checks for it. For
  example, use one `Optional` object with required fields, not two `Optional` fields that must
  agree. A type cannot see the native side, the order of events, or a widget's life: these need
  the `state-machines` skill and tests.
- Keep changes focused and match the surrounding code. Comments should explain why, not
  repeat what the code does.

## Plan before you change the code

- Before you change code, tests, or documentation, give the user a plan and wait for approval.
- Start the plan with the problem as a user meets it: what they do, what they see, and why it is
  wrong. Then show the solution on the same example. For a bug, give the cause that you found.
- Say what changes in the public API and in each variant, which tests you add and what each one
  protects, and which documentation changes. Say what cannot be checked, such as hardware
  rendering or real pointer input. Compare the plan with the simplest option.
- Explain a function, class, or file in one line before the plan relies on its name.
- After approval, do all of the plan, tests and documentation included. Ask again only when the
  work must leave the plan: another design, a breaking API change, or a test to delete.
- Before you report the work done, start subagents to review the whole diff: one for each skill
  that applies, except `documentation-style`, and one for the documentation. The last one searches
  the documents and docstrings for text that no longer matches the code. Give each subagent the
  diff and its task, not your conclusions. Check each finding in the code before you act on it.

## Tests

- Add a focused test for each behavior change, through the Python API or a real widget. A bug
  fix gets a test that fails without the fix.
- `make test` is the reference run. It fails below 100% line coverage of `src/`, for both
  variants together. Branch coverage is not enabled.
- During the work, run only the affected tests, for example:

  ```bash
  make test PYTEST_ARGS="-k unusable_context"
  ```

  Coverage is then incomplete, so `make` fails at the coverage report even when the tests pass.
  Read the pytest results. pytest also fails a run in which the filter selects no test.
- Many tests that start a child process need the isolated package that `scripts/test_backends.py`
  prepares. With the editable install, plain `pytest` fails them because
  the child process cannot find `composeui_cad._core`. Use the reference run for them.
- After a change to `src/main.cpp` or `src/egl_operation.h`, run
  `uv sync --group dev --reinstall-package composeui-cad` before you use the editable package.
  `make test` builds its own extensions.
- Before you push, run the full `make test` and `make check` on the final code.
  Report each check that could not run.

## Documentation

- Change the documentation in the commit that changes the behavior or the build requirement.
- Do not describe a feature or a command as working before it is implemented and checked.
- When a name or a behavior changes, search `README.md`, the docstrings, `_core.pyi`, this file,
  and `.agents/skills/` for it, and correct each place.

## Git

- Preserve unrelated work. Stage files by name.
- Commit only when the user asks. Push or open a pull request only when the user asks.
- One commit holds one feature or fix, with its code, tests, and documentation.
- A commit message is its subject alone: short, imperative, capitalized, without a final period.
- Name a branch after its change, with hyphens and not slashes, such as `add-model-mesh-export`.
- Do not add AI attribution or signatures to branches, commits, pull requests, or code. This
  rule overrides the default of a tool or a session.
