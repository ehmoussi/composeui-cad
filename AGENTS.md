# AGENTS.md

`composeui-cad` aims to provide CAD widgets for ComposeUI. The Qt widgets can load and display STEP
files with their colors, give the face, edge, or vertex that the user clicks, and color groups of
them. The package also fuses, splits, measures, and writes the parts of a model. `GeometryView`
shows a model in a ComposeUI application with Qt. The web view is not implemented yet.

The project is currently an early-stage Python package with two native C++ extensions built with
nanobind. Both link Open CASCADE Technology (OCCT): `_core` reads, changes, and writes models, and
`_viewer` displays them.

## Setup and commands

- Use `uv`; the project supports Python 3.9 and later, and `.python-version` pins 3.9.
- A C++ compiler and the native build tools required by scikit-build-core and CMake are
  needed to build the extensions. Build dependencies include nanobind and setuptools-scm.
- Run Python tools through `uv run` rather than a global installation.

```bash
make download-occt        # fetch and SHA-256-verify OCCT V8_0_1 into vendors/occt
make build-occt           # download and build OCCT
make install-occt         # build and install OCCT
uv sync --group dev       # install the project with its native extensions
make format               # ruff format, and clang-format for C and C++
make check_fix            # ruff check --fix
make lint                 # format, and fix Python lint
make check                # check formatting, lint, and types without modifying files
make check-python         # the same, for Python only
make check-cpp            # check C and C++: clang-format, clang-tidy, and the NOLINT comments
make typecheck            # mypy, Pyright, and Pyrefly
make test-memory-errors   # run the tests on X11 with C++ code that finds its memory errors
make measure              # compare the work of the main operations with the start of the branch
make hooks                # check each commit's branch and message
make docs                 # build the documentation site in docs/_build/html
make screenshots          # make the images of the documentation again
uv run ruff check         # lint without modifying files
uv run python -m examples.qt_window  # Qt example, on Wayland or X11
uv run python -m examples.composeui_app  # a list of models in a ComposeUI application
make download-step-examples  # add sample STEP files to that list, in vendors/step-examples
```

`make download-occt` leaves an existing unrecognized directory or an OCCT Git checkout at
the wrong revision untouched. A matching Git checkout is accepted without archive hash
verification. Downloaded OCCT sources are ignored by Git; do not edit or commit them as
project code.

`make build-occt` applies the patches in `patches/occt/` to these sources first. Ask the user before
you add one. The license of OCCT requires a notice with the date in each changed file: put it in the
patch, and name the file in `licenses/README.md`. Check each patch again when the version of OCCT
changes.

`make build-occt` requires CMake, a C++ compiler, and the dependencies required by OCCT's
enabled modules. The default configuration requires Tcl, Tk, FreeType, and EGL development
headers, among other platform dependencies. It builds an OCCT Release configuration that uses EGL
(`USE_XLIB=OFF`) in `build/occt-egl`, without installing it or linking it to the native extensions.
Pass additional CMake options with `OCCT_CMAKE_ARGS` and set `OCCT_BUILD_JOBS` to change the
default of four parallel jobs. `make install-occt` also installs it, by default in
`vendors/occt-egl-install`; set `OCCT_INSTALL_PREFIX` to change it. On Linux, OCCT's installed
libraries use relative runtime paths. The editable extensions record the OCCT library directory
found by CMake. Reinstall OCCT and rebuild the editable package after changing runtime paths;
the editable package depends on that installation remaining at the recorded path.

`make check-cpp` configures the extensions in `build/lint`, so it requires the OCCT installation.
clang-tidy reads the compiler options of each `.cpp` file in `cpp/` from there. The `Makefile` gives
the options of the files in `tests/`. `.clang-tidy` also enables stricter compiler warnings, and has
checks of its own: against loops that hide a standard algorithm, loops that copy what they read,
code in a header, numbers of items without their type, and pairs and tuples outside the bindings.

`make typecheck` runs mypy, Pyright, and Pyrefly in their strict modes, on the package, the
examples, the scripts, `docs/screenshots.py`, and the tests. Avoid `make clean` without inspecting
it first: it removes build artifacts and searches the entire working tree, including downloaded
dependencies.

CMake adds `vendors/occt-egl-install` to `CMAKE_PREFIX_PATH`. The viewer cannot use an OCCT
build with `USE_XLIB=ON`, which uses GLX.

`make test` builds isolated extensions against the OCCT installation. It runs two suites, one after
the other: all the tests under Xvfb, then the widget tests on native Wayland in a private headless
Weston. Both use software OpenGL. pytest-xdist runs each suite on four processes. It then checks
their combined Python coverage against the 100% threshold. It also fails, after the tests, when
nanobind writes `leaked` at the end of a pytest process: a test that starts a child process checks
its output itself. It requires the OCCT installation, `xvfb-run`, Xauth, Weston, and X11, GLX, and
EGL support. To use an existing X11 display, run `make test TEST_RUNNER=`. To run a test on one
process, for example to debug it, use `PYTEST_ARGS="-n 0"`. These tests do not verify hardware
acceleration or real pointer input.

`make test-memory-errors` runs the tests on X11, without `tests/test_memory.py`, with extensions
built in `build/test-memory-errors` with AddressSanitizer, UBSan, and the assertions of libstdc++.
The first use of memory outside an object or after its release, or the first invalid operation, such
as an integer that overflows, stops the process and shows the line of the code. Run it after a
change of C++ code that uses pointers, indices, or lifetimes. It needs GCC and what `make test`
needs. It does not see an error inside OCCT or a leak of C++ memory, and a segmentation fault gives
no line of C++. A test that preloads a shim uses `add_shim` of `tests/preload.py`: the libraries of
these tools must stay the first.

`make measure` builds the current sources and the commit of `main` where the branch starts, and
compares the instructions of the main operations. It marks a change of more than 3%, and a list of
the edges whose work grows much faster than the model. Run it after a change that the `performance`
skill covers. Correct each mark, or explain it in the pull request. It needs what `make test` needs
on X11, and the counter of instructions of the processor. Without this counter, `make measure
MEASURE_ARGS="--cachegrind"` uses Valgrind 3.22 or newer, for the operations without a display. Both
versions use the installed OCCT, so it does not see a change of its patches or of its version. It
does not see lost parallelism, the release of the models that an operation receives, or the work of
a graphics card either.

`make hooks` sets Git to use `.githooks/`: they refuse a commit on `main` and a commit message or a
branch name that does not follow "Commits".

`.github/workflows/ci.yml` runs on each pull request, on Ubuntu 24.04: `make check` and
`make typecheck`, `make test` on each Python from 3.9 to 3.14, `make test-memory-errors` on 3.9, the
wheels of two Pythons, and the build of the documentation site. On a pull request, the job
`measure` also runs `make measure` with Cachegrind, and writes its report in the summary of the run.
It informs, and blocks nothing. A push to `main` also publishes the site on GitHub Pages. The job
`occt` builds OCCT once, without its Draw module, and puts it in the cache. The key of this cache
follows only `occt.mk` and `patches/occt/`, so keep there what changes the build of OCCT, and
nothing else.
`.github/workflows/pull-request.yml` checks the branch name and the commits.

`.github/workflows/wheels.yml` builds the wheels, with a build of OCCT of their own, without
FreeType. On Linux, it uses the `manylinux_2_28` image, then checks them in a small container. On
Windows, `scripts/test_windows_wheel.py` tests the installed wheel with a software OpenGL. The
options of OCCT for Windows are in this workflow, and the key of its cache contains them.
`[tool.cibuildwheel]` in `pyproject.toml` has the options of the wheels. On Linux, their repair
excludes the glvnd libraries (`libEGL`, `libOpenGL`, `libGLdispatch`): bundled copies crash on
import with the system's `libGLX`. `.github/workflows/release.yml` publishes a version to PyPI from
a tag. Never push a tag or start this workflow: the user releases.

## Project layout

```text
src/composeui_cad/__init__.py        # public Python API
src/composeui_cad/_operations.py     # fuse, split, check, and write the parts of a model
src/composeui_cad/_measures.py       # measure areas, lengths, volumes, and distances
src/composeui_cad/_geometry.py       # values that describe surfaces and curves
src/composeui_cad/_numbers.py        # types of the numbers of the items, and colored groups for the viewer
src/composeui_cad/viewer.py          # public API of the native viewer and its errors
src/composeui_cad/_core.pyi          # type stub for the geometry extension
src/composeui_cad/_viewer.pyi        # type stub for the viewer extension
src/composeui_cad/qtcadwidget.py     # Qt widget
src/composeui_cad/_orientation_axes.py  # draws the axes in the corner of the widget
src/composeui_cad/_up_axis.py        # turns the sides of a model that has another axis than z up
src/composeui_cad/_qt_platform.py    # selects EGL on X11, and explains a missing context
src/composeui_cad/app/view.py        # GeometryView, the view for ComposeUI, without a toolkit
src/composeui_cad/app/_qgeometry.py  # Qt widget of the view: title, buttons, and QtCadWidget
src/composeui_cad/app/qt.py          # its Qt renderer, which a `composeui.renderers` entry gives
src/composeui_cad/py.typed           # marks the package as typed
src/composeui_cad/_version.py        # generated by setuptools-scm
cpp/model/model.h, .cpp              # model that _core creates and _viewer displays
cpp/model/model_keys.h, .cpp         # keys of the items, their places in the file, the assemblies
cpp/model/model_edges.h, .cpp        # edges and vertices, and what they touch
cpp/model/number.h                   # numbers of the items, with one type for each type of item
cpp/model/number_caster.h            # converts these numbers from and to a Python int
cpp/model/part_faces.h, .cpp         # colors of the faces, and helpers for the shapes of the parts
cpp/model/occt_handle.h              # creates an OCCT object that a handle owns
cpp/core/core.cpp                    # _core extension: what Python sees of a model, without OpenGL
cpp/core/item_bindings.h, .cpp       # what the Python classes of the items have in common
cpp/core/locked_operations.h, .cpp   # reads a file, and runs one operation at a time
cpp/core/nameless_shapes.h           # stops OCCT from naming the shapes that have no name
cpp/core/missing_shapes.h, .cpp      # counts what OCCT could not read in a file
cpp/core/part_reader.h, .cpp         # reads the parts and assemblies of a file: names, colors, keys
cpp/core/part_writer.h, .cpp         # writes a STEP or BREP file
cpp/core/part_operations.h, .cpp     # fuses, splits, and checks the parts of a model
cpp/core/part_measures.h, .cpp       # measures areas, lengths, volumes, and distances
cpp/core/model_items.h, .cpp         # the parts, faces, edges, and other items that Python sees
cpp/core/shape_geometry.h, .cpp      # reads outlines, surfaces, and curves for Python
cpp/core/triangles.h                 # creates the triangles that the viewer displays
cpp/core/occt_threads.h, .cpp        # tells whether OCCT can use its threads, and lists them
cpp/core/segfault_guard.h, .cpp      # lets OCCT turn a crash into a failed shape
cpp/viewer/viewer.cpp                # _viewer extension: what Python sees of the viewer
cpp/viewer/native_viewer.h, .cpp     # native viewer, with OpenGL: its life, and what it displays
cpp/viewer/viewer_camera.cpp         # its camera: fit, zoom, and rotation
cpp/viewer/viewer_picks.cpp          # its picks: the face, edge, or vertex under the pointer
cpp/viewer/style.h, .cpp             # colors, edges, and groups of the displayed model
cpp/viewer/meshes.h, .cpp            # triangles of the faces shown, to fit, rotate, and pick
cpp/viewer/gl_context.h, .cpp        # borrows the current OpenGL context, with EGL or WGL
cpp/viewer/gl_operation.h, .cpp      # runs a native operation and restores the OpenGL context
cpp/viewer/near_items.h, .cpp        # finds the edges and vertices near a place of the screen
cpp/viewer/face_wall.h, .cpp         # tells whether a face hides a point
cpp/viewer/marked_shape.h, .cpp      # draws the edges and vertices of the groups
examples/                            # Qt and ComposeUI examples, and the assembly that they show
docs/                                # documentation site, with Sphinx, MyST, and Furo
scripts/download_step_examples.py    # downloads and verifies the sample STEP files
scripts/check_wheel.py               # uses an installed wheel, without a display
scripts/test_backends.py             # builds the extensions, and runs the tests with them
scripts/test_windows_wheel.py        # tests the installed package on Windows
scripts/check_nolint.py              # refuses a NOLINT without a check or a reason
scripts/measure.py                   # compares the work of two versions (`make measure`)
scripts/measured_operations.py       # counts the instructions of operations
scripts/measured_geometry.py         # the operations that need no display
scripts/measured_widget.py           # the operations of the widget
tests/                               # pytest suite, C and C++ test shims, STEP fixtures
CMakeLists.txt                       # builds and installs _core and _viewer
.clang-format, .clang-tidy           # C and C++ formatting and lint; tests/.clang-tidy relaxes it
pyproject.toml                       # package, build, lint and development configuration
LICENSE, licenses/                   # MIT license of the package, and the licenses of OCCT
CHANGELOG.md, ROADMAP.md             # changes that users see, and what comes next
.githooks/                           # checks of a commit (`make hooks`), which the CI also runs
.github/                             # CI, and its shared setup in actions/setup
patches/occt/                        # corrections of OCCT, which its build applies
Makefile                             # development commands, and the download of STEP examples
occt.mk                              # version and build of OCCT, which the Makefile includes
.agents/skills/                      # focused workflows for coding agents
.claude/skills                       # link to .agents/skills, where Claude Code reads them
```

`README.md` is the first page that a newcomer reads, and `docs/` is the user documentation.
`build/`, `.venv/`, and `vendors/` are local build or dependency artifacts, not sources to edit for
a feature.

## Architecture rules

- **The viewer uses EGL on Linux,** on Wayland and on X11, **and WGL on Windows.** Only
  `cpp/viewer/gl_context.h` and its `.cpp` know them. Import `_viewer` only in `viewer.py`, which
  gives a clear error without it. On Linux, OCCT chooses GLX or EGL when it is compiled, so link
  `_viewer` to an OCCT build with `USE_XLIB=OFF`. On X11, importing `qtcadwidget.py` makes Qt use
  EGL. Qt reads this choice when it first needs OpenGL, so keep it at import.
- **The native code does not depend on Qt or ComposeUI.** The C++ class `Viewer` works
  with the current OpenGL context. A message that names a Qt setting belongs in the widget.
- **Geometry does not depend on the display.** `_core` and `import composeui_cad` must not load EGL,
  OpenGL, or `_viewer`, so that a program can read a file on a system without them. The viewer can
  depend on `_core`, never the reverse. In `cpp/`, `core/` and `viewer/` include `model/`, and never
  each other.
- **`composeui_cad` gives every public name.** Users write `import composeui_cad as cad`. Add a new
  one to `__all__`, and to `_LAZY_NAMES` if its module needs Qt, ComposeUI, or the display
  libraries: it then loads on its first use.
- **`import composeui_cad` does not import Qt.** The optional `qt` and `pyside6` extras install it.
  Only the widget module and `app/qt.py` import it.
- **Only `composeui_cad.app` imports ComposeUI,** the optional `ui` and `pyside6` extras. The widget
  and the geometry work without it. `app/view.py` imports no toolkit.
- **ComposeUI imports `app/qt.py` at the start of a Qt application that contains a `GeometryView`,**
  before the first widget, also for a page that the user never opens. On X11, this module selects
  EGL. Its renderer imports the widget and the viewer's libraries only when the view first shows.
- **A viewer operation leaves the caller's context as it found it.** Run it through
  `run_viewer_operation`, which restores the previous context and surfaces.
- **An exception does not cross a Qt callback.** A paint, input, or initialization callback
  reports its error through a signal and an attribute, such as `initialization_failed` and
  `initialization_error`. It reports the same error once until a retry, a close, or a success.
- **`read_step`, operations, and measurements run without the GIL, one at a time.** Their C++ code
  must not use a Python object. They take their common lock after they release the GIL, through
  `run_operation` for an operation: the other order can block every thread.
- **Treat each memory leak as a bug, and check with a test that there is none.** ComposeUI will use
  the package in a web server, whose process runs for a long time. Add each new operation on a model
  to `tests/test_memory.py`, which repeats it and counts the memory that it keeps. Do the same there
  for each new operation of the widget. Also test that a closed widget releases its model, as
  `tests/test_model_lifetime.py` does. A nanobind `leaked` message at exit, or memory that grows
  when the same work is repeated, needs its cause, a fix, and a test that fails without the fix.
  Never call one harmless without this measure.
- **OCCT uses its own threads only through `can_use_threads`.** OCCT waits forever for a thread that
  does not exist, in a process created with `fork` or when the system limits them. Give its result
  to each parallel setting of OCCT.
- **`SegfaultGuard` protects code that holds no OCCT lock.** A crash jumps over C++ destructors, so
  a lock would stay closed. `STEPControl_Reader::ReadFile` holds one and stays outside the guard.
- **`PartReader` never converts a shape again, and never reads another file.** The conversion of the
  shapes stays the one of `STEPControl_Reader`, so the numbers of the faces do not change. Names and
  colors come after it, each protected on its own: a damaged color must not lose the shapes.
- **An operation on parts works on a copy of the shapes, and gives a new model.** OCCT can change
  the shapes that it receives, while another thread displays them. A measurement reads the shapes in
  place: call only functions of OCCT that do not change them.
- **A part, a face, an edge, or another item of the Python API is a model and a number.** Python
  creates one when a program reads it. It keeps its model alive, and the model never keeps it. A
  number alone means nothing outside its model: a public function takes the object, and refuses one
  of another model. A widget ignores it. Only `_core.pyi` and `_viewer.pyi` functions take numbers.
  A property only reads what the model stores: a search is a `list_` or `find_` method, a conversion
  is a `get_` method, and a measurement is a `measure_` function.
- **A number has the type of its item,** such as `FaceNumber`, in C++ (`cpp/model/number.h`) and in
  Python (`_numbers.py`), so a compiler or a type checker refuses an edge in place of a face. It
  starts from 0. OCCT counts from 1: only `ItemShapes` converts these numbers. Create a number from
  an `int` only where Python or OCCT gives it, and from a place in the list of all the items with
  `Number::at`.
- **A key identifies an object in its file, and an operation keeps it.** It holds the numbers of the
  STEP entities. Where they are missing or not enough, it adds a place in the file, never a number
  of the model, which an operation changes. A new operation gives each new part and face its
  origins, from the history of OCCT. Keep numbers for each face, not a text: `make_face_key` and
  `make_boundary_key` create it when Python reads it. Users save keys, so a change of their format
  is a breaking change.
- **A model finds its edges and vertices on their first use,** through `CadModel::boundaries()`. Do
  not use it while you read a file. The key of an edge or a vertex is the one of a face and its rank
  there in the file, or only a rank for one that is in no face. An operation follows them with the
  history of OCCT, and never counts the ranks again. One that it creates has no key.
- **A new file replaces the old one only when it is complete.** Write beside the target, then rename
  it.
- **The Python widget holds the camera, the colors, and the groups.** Qt can destroy the context and
  its viewer at any time. `_create_viewer` gives this state to the next viewer.
- **A viewer that can be half changed becomes invalid.** Raise `ViewerInvalidError` and let the
  widget create a new viewer. Do not continue with an unknown OCCT state.

## Skills

Load the relevant skill before starting the work it covers:

- `documentation-style`: create, edit, move, or review documentation, docstrings,
  `AGENTS.md`, or repository skills.
- `state-machines`: add, change, review, or debug order-dependent state, including native
  ownership and lifetimes, callbacks, threads, locks, files, and cleanup.
- `cpp-style`: write, change, or review C++ code.
- `test-audit`: write, change, review, or audit tests, including binding and packaging tests.
- `performance`: change code whose cost grows with the model or runs at each frame or input
  event, or propose a speed-up.

Keep these skills consistent with the repository when its build, architecture, or workflows
change. Do not assume that a feature mentioned as a future example is already implemented.

## Code style

- Keep Python 3.9 compatibility. Follow the existing formatting and Ruff configuration in
  `pyproject.toml` (100-character lines, all lint rules selected with listed exceptions).
- Keep public Python APIs typed. When changing native exports, update the corresponding
  declarations in `src/composeui_cad/_core.pyi` or `_viewer.pyi` and Python exports or wrappers as
  needed.
- Keep each nanobind module name, CMake target, installation destination, and Python import
  path consistent. Update the build configuration when adding native sources or libraries.
- `_version.py` is generated by setuptools-scm; change version configuration rather than
  hand-editing generated version data.
- Do not assume OCCT is linked, available on the system, or included in a wheel merely
  because its source has been downloaded. Make build and packaging requirements explicit
  when introducing an OCCT dependency.
- Start each Python module with `from __future__ import annotations`, after its docstring. Ruff
  enforces it. Put an import that only typing needs under `if TYPE_CHECKING:`.
- Mark a method that overrides a base class's method with `@override` from `typing_extensions`.
- Import Qt through `qtpy`, never directly from `PySide6` or `PyQt*`.
- Do not name a parameter `model`, `view`, or `main_view` in a method that receives a signal's
  argument through ComposeUI. ComposeUI reserves these names and does not pass the argument.
- **Never make a check less strict without the user's agreement.** mypy, Pyright, and Pyrefly stay
  strict, and Ruff keeps `ALL`. Do not change a mode, turn off a rule, add an exception, or remove a
  file from a check, in `pyproject.toml`, the `Makefile`, `.github/`, or a comment for a whole file.
  Correct the code, even if a new version of a tool finds many errors. If you cannot, show the user
  the error and the exception that you propose, and wait for the answer.
- Correct a type instead of adding `type: ignore`. When a library gives no types, name its function
  once with a type, as `tests/approx.py` does.
- Fix a lint error instead of adding `noqa`. A justified `noqa` gives its reason, for example
  `# noqa: BLE001  # Do not raise across a Qt callback.`
- For C and C++, follow `.clang-format` and `.clang-tidy`, which enables whole families of checks.
  `.clang-tidy` also limits a function to 40 lines and to a cognitive complexity of 10. Fix a
  finding instead of adding `NOLINT`. A justified `NOLINT` names the check and gives its reason, and
  `scripts/check_nolint.py` refuses one that does not. Ask the user before you add one or remove a
  check from the configuration.
- Create an OCCT object that a `Handle` owns with `make_handle<T>(...)`, not with `new`.
- Prefer a type that makes an invalid state impossible to a test that checks for it. For
  example, use one `Optional` object with required fields, not two `Optional` fields that must
  agree. A type cannot see the native side, the order of events, or a widget's life: these need
  the `state-machines` skill and tests.
- Keep changes focused and match the surrounding code. Comments should explain why, not
  repeat what the code does.

## Plan before you change the code

- Before you change code, give the user a plan and wait for approval. A change to tests or
  documentation alone needs none.
- Start the plan with the problem as a user meets it: what they do, what they see, and why it is
  wrong. Then show the solution on the same example. For a bug, give the cause that you found.
- Say what changes in the public API, which tests you add and what each one
  protects, and which documentation changes. Say what cannot be checked, such as hardware
  rendering or real pointer input. Compare the plan with the simplest option.
- Explain a function, class, or file in one line before the plan relies on its name.
- After approval, do all of the plan. Never ask for permission to change tests or documentation:
  write those that the change needs, also when the plan did not name them. Ask again only when the
  work must leave the plan: another design, or a change of the public API that the plan did not name.
- Before you report the work done, start subagents to review the whole diff: one for each skill
  that applies, except `documentation-style`, one for the documentation, and one for the checks. The
  one for the documentation searches the documents and docstrings for text that no longer matches
  the code. The one for the checks looks for a check that the diff makes less strict: a mode or a
  rule of mypy, Pyright, Pyrefly, Ruff, clang-format, or clang-tidy, a file that a check no longer
  reads, a coverage threshold, or a new `noqa`, `type: ignore`, or `NOLINT`. Report each
  check made less strict to the user, unless they already agreed to it. The one for `performance`
  also looks for ways to make the changed code faster or use less memory, and not only for what
  became slower. Give each subagent the diff and its task, not your conclusions. Check each finding
  in the code before you act on it.

## Tests

- Add a focused test for each behavior change, through the Python API or a real widget. A bug
  fix gets a test that fails without the fix.
- `make test` is the reference run. It fails below 100% line coverage of `src/`, for both
  suites together. Branch coverage is not enabled.
- During the work, run only the affected tests, for example:

  ```bash
  make test PYTEST_ARGS="-k unusable_context"
  ```

  Coverage is then incomplete, so `make` fails at the coverage report even when the tests pass.
  Read the pytest results. pytest also fails a run in which the filter selects no test.
- Many tests that start a child process need the isolated package that `scripts/test_backends.py`
  prepares. With the editable install, plain `pytest` fails them because
  the child process cannot find `composeui_cad._core` or `_viewer`. Use the reference run for them.
- After a change to a C++ file in `cpp/`, run
  `uv sync --group dev --reinstall-package composeui-cad` before you use the editable package.
  `make test` builds its own extensions.
- Before you push, run the tests that the change affects, `make check`, and `make typecheck`. The
  CI of the pull request runs the full suite. Report each check that could not run.

## Documentation

- Change the documentation in the commit that changes the behavior or the build requirement.
- Do not describe a feature or a command as working before it is implemented and checked.
- Add a line under "Unreleased" in `CHANGELOG.md` for each change that users see, in the same
  commit.
- When a name or a behavior changes, search `README.md`, `docs/`, the docstrings, the `.pyi` files,
  this file, and `.agents/skills/` for it, and correct each place.

## Commits

- Preserve unrelated work. Stage files by name: never `git add -A`.
- One commit holds one feature or fix, with its code, tests, documentation, and `CHANGELOG.md` line.
- A commit message is its subject alone: short, imperative, capitalized, without a final period.
- Name a branch after its change, with hyphens and not slashes, such as `add-model-mesh-export`.
- Do not add AI attribution, signatures, or the name of an AI tool to branches, commits, pull
  requests, or code. This rule overrides the default of a tool or a session.
- A fix to a commit that is not merged goes into that commit: `git commit --fixup=<commit>`, then
  `git rebase --autosquash $(git merge-base HEAD origin/main)`.

## Pull requests

Every change goes through a pull request. Never commit or push on `main`. The user merges each pull
request: never merge one.

- Open a pull request only with the user's agreement. Later pushes that fix what its CI or its
  review finds need no question.
- A pull request holds closely related changes, a commit each. Start its branch from an up-to-date
  `origin/main`. It is complete when it opens: its tests, documentation, and `CHANGELOG.md` line are
  there.
- The title is the commit's subject, or one subject that covers the commits. The body says what was
  wrong or missing, what changes, and which tests cover it. Write it for a reviewer who did not see
  the conversation: no "I", "you", or "as asked".
- After a push, follow the CI until it passes, or until each failure left is one that the branch
  does not cause. Show that `main` fails in the same way before you say so.
- When two open pull requests conflict, the one with the smaller number goes first. The other stays
  a draft until then, rebased on the branch of the first one. Find a conflict with `git fetch origin
  pull/N/head` and `git merge-tree --write-tree --name-only --no-messages FETCH_HEAD HEAD`.
