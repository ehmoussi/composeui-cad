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
the X11 suite and the EGL widget tests under Xvfb with Qt's X11 platform and software OpenGL,
then checks their combined Python coverage against the 100% threshold. It requires both OCCT
installations, `xvfb-run`, Xauth, X11, GLX, and EGL support. To use an existing X11 display, run
`make test TEST_RUNNER=`. These tests do not verify native Wayland or hardware acceleration.

`.github/workflows/linux.yml` configures a Linux job to build both OCCT variants, repair and
smoke-test an EGL wheel, and run `make test`. The repair excludes the glvnd libraries
(`libEGL`, `libOpenGL`, `libGLdispatch`): bundled copies crash on import with the system's
`libGLX`. This workflow has not been verified on a GitHub Actions
runner.

## Project layout

```text
src/composeui_cad/__init__.py  # public Python wrapper
src/composeui_cad/_core.pyi    # type stub for the native extension
src/composeui_cad/py.typed     # marks the package as typed
src/composeui_cad/_version.py  # generated by setuptools-scm
src/main.cpp                   # nanobind module and native implementation
CMakeLists.txt                 # builds and installs the _core extension
pyproject.toml                 # package, build, lint and development configuration
Makefile                       # development commands and OCCT download
.agents/skills/                # focused workflows for coding agents
```

`README.md` describes OCCT setup. The `tests/` directory contains the current test suite.
`build/`, `.venv/`, and `vendors/occt/` are local build or dependency artifacts, not sources
to edit for a feature.

## Skills

Load the relevant skill before starting the work it covers:

- `documentation-style`: create, edit, move, or review documentation, docstrings,
  `AGENTS.md`, or repository skills.
- `state-machines`: add, change, review, or debug order-dependent state, including native
  ownership and lifetimes, callbacks, threads, locks, files, and cleanup.
- `test-audit`: write, change, review, or audit tests, including binding and packaging tests.

Keep these skills consistent with the repository when its build, architecture, or workflows
change. Do not assume that a feature mentioned as a future example is already implemented.

## Implementation and style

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
- Keep changes focused and match the surrounding code. Comments should explain why, not
  repeat what the code does.

## Tests and documentation

- Add focused tests for behavior changes, including tests through the Python API for native
  bindings. Run the relevant tests and lint checks; report any checks that could not run.
- Coverage is configured to fail below 100% in `pyproject.toml`. `make test` runs the suite
  with coverage.
- Document user-facing behavior and build requirements when they are introduced. Do not
  describe unimplemented features or commands as working.

## Git

- Preserve unrelated work; stage files by name if asked to make a commit.
- Use short, imperative commit subjects and keep each commit focused. Do not add AI
  attribution or signatures to commits or pull requests.
- Push or open a pull request only when the user asks.
