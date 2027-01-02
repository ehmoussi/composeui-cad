# Development

## Set up the repository

To work on the project, you need Linux, [uv](https://docs.astral.sh/uv/), a C++ compiler, and a
build of Open CASCADE Technology (OCCT).

The build of OCCT requires CMake and development packages for its enabled modules. On Ubuntu,
install them, then get the repository:

```bash
sudo apt update
sudo apt install git build-essential cmake curl tcl-dev tk-dev libfreetype6-dev \
  libx11-dev libxext-dev libxmu-dev libxi-dev libgl1-mesa-dev libegl-dev libxcb-cursor0
git clone https://github.com/ehmoussi/composeui-cad
cd composeui-cad
```

Qt needs `libxcb-cursor0` on X11. Then build and install OCCT:

```bash
make install-occt
```

This downloads OCCT V8_0_1 if needed, builds it in `build/occt-egl`, and installs it in
`vendors/occt-egl-install`. The build uses EGL, which works on Wayland and on X11, and not GLX.

- It uses four parallel jobs by default. To change this, run for example
  `make install-occt OCCT_BUILD_JOBS=2`.
- `OCCT_CMAKE_ARGS` gives more options to CMake, and `OCCT_INSTALL_PREFIX` changes the directory.
- On Linux, the installed libraries use relative runtime paths to find one another.
  `OCCT_INSTALL_RPATH` can override those paths.
- To build OCCT without installing it, run `make build-occt`. To only get its sources, run
  `make download-occt`. It checks the SHA-256 of the archive. It does not touch a directory of
  `vendors/occt` that it does not know, nor a Git checkout at another revision. It accepts a
  checkout at the right revision without this check.
- The build first applies the patches in `patches/occt/`, with the command `patch`. One
  releases the messages of the syntax errors of a STEP file. The other releases the memory of an
  array that another one replaces, which the view does each time its size changes. With an OCCT that
  does not have both, `tests/test_memory.py` fails: run `make install-occt` again.
- The license of OCCT requires a notice with the date in each changed file. Put it in the patch, and
  name the file in `licenses/README.md`. Check each patch again when the version of OCCT changes.

The native extensions use the OCCT installation in `vendors/occt-egl-install`. Install the project
and its development dependencies:

```bash
uv sync --group dev
make hooks
```

`make hooks` makes Git check the branch and the message of each commit, and refuse one on `main`.

After a change to a C++ file or to the runtime paths, run
`uv sync --group dev --reinstall-package composeui-cad` before you use the editable package.

### Another installation of OCCT

The editable extensions record the local OCCT library directory, so a program that uses them does
not require `LD_LIBRARY_PATH`. If OCCT was installed before the runtime paths were configured, rerun
`make install-occt` and `uv sync --group dev --reinstall-package composeui-cad`. For a different
OCCT installation, configure the build to find its CMake package, for example with
`CMAKE_PREFIX_PATH`. That installation must use EGL (`USE_XLIB=OFF`), and its libraries must also be
able to find their dependencies.

The editable build depends on the OCCT installation remaining at the recorded path. It is not a
portable distribution.

## The wheels

`.github/workflows/wheels.yml` builds the wheels with [cibuildwheel](https://cibuildwheel.pypa.io/).
Each wheel holds OCCT and its license. This build of OCCT has no FreeType, which OCCT uses only to
draw text. The CI of a pull request builds the wheels of the oldest and the newest Python.
`[tool.cibuildwheel]` in `pyproject.toml` has the options of the wheels. The options of OCCT for
Windows are in the workflow, and the key of its cache contains them.

- **On Linux,** the build uses the `manylinux_2_28` image: the wheels need glibc 2.28 or newer.
  `scripts/check_wheel.py` then checks them in a small container.
- **On Windows,** `scripts/test_windows_wheel.py` tests the wheel itself, because `make test` needs
  Linux. The runner has no graphics driver, so the script downloads Mesa, a software OpenGL, and
  gives it to Qt and to OCCT. The one of PySide6 is too old for OCCT. On a computer with a graphics
  driver, `--gpu` uses it. A card can then change a pixel by one level between two images, which
  some tests refuse.

A wheel for Linux does not hold the libraries `libEGL.so.1`, `libGL.so.1`, `libOpenGL.so.0`, and
`libGLdispatch.so.0`: bundled copies crash on import with the system's `libGLX`. The system must
provide them, for example with the Ubuntu packages `libegl1`, `libgl1`, and `libopengl0`. Only the
viewer and the Qt widget load them: the geometry works without them.

## Run the tests

The test run needs the OCCT installation described above:

```bash
make test
```

`make test` builds the native extensions, then runs the tests with software OpenGL:

- all the tests on X11;
- the widget tests on native Wayland, in a private headless Weston compositor.

It then checks that their combined Python coverage is 100%. The run also fails when nanobind writes
`leaked` at the end of a pytest process: something still keeps the objects that it lists, such as a
model. A test that starts a child process checks its output itself.

pytest-xdist runs each suite on four processes. To run a test on one process, for example to debug
it, use `make test PYTEST_ARGS="-n 0"`.

`tests/test_web.py` and `tests/test_web_labels.py` open the web view in Chromium, which Playwright
controls and the processor draws. Install it once with `make install-browser`. If system libraries
are missing, use `make install-browser BROWSER_ARGS=--with-deps`, which needs `sudo`. These tests do
not check Firefox, Safari, or a graphics card.

`make test` requires `xvfb-run`, Xauth, Weston, and X11, GLX, and EGL support. Some tests check that
the widget rejects a GLX context. On Ubuntu, install the display servers with `sudo apt install xvfb
xauth weston`. To use an existing X11 display instead of Xvfb, run `make test TEST_RUNNER=`. The
Wayland suite always uses its own compositor. These tests do not check GPU acceleration or a real
mouse.

## Find memory errors

```bash
make test-memory-errors
```

A memory error in C++ often shows nothing where it happens: the program can crash later, somewhere
else. `make test-memory-errors` builds the native extensions with three tools of GCC, then runs
the tests on X11:

- **AddressSanitizer** finds a use of memory outside an array, or after its release.
- **UBSan** finds an invalid operation, such as an integer that overflows.
- **The assertions of its C++ library** find an index outside a container, such as a `std::vector`.

The first error stops the process, and the test fails. The output gives the error, the line of the
code, and its callers. The command builds the extensions in `build/test-memory-errors`, and leaves
out `tests/test_memory.py` and the tests in a browser. The CI of a pull request runs it too.

A test that preloads a shim uses `add_shim` of `tests/preload.py`: the libraries of these tools must
stay the first.

`make test-memory-errors` needs GCC and what `make test` needs. It does not find:

- an error inside OCCT, which is not built with these tools;
- the line of a segmentation fault, which the tests must see as such. pytest gives the Python code
  that caused it;
- leaks of C++ memory: `tests/test_memory.py` looks for them in `make test`;
- an error that only Wayland or Windows causes.

## Check the code

`make check` checks the formatting, the lint rules, and the types of the Python code, then the
formatting and the lint rules of the C and C++ code. The C++ checks need the OCCT installation. To
check only one language, run `make check-python` or `make check-cpp`. `make format` formats both.
`make check_fix` corrects what Ruff can, and `make lint` does both.

`make check-cpp` configures the extensions in `build/lint`. clang-tidy reads the compiler options of
each `.cpp` file of `cpp/` from there. The `Makefile` gives the options of the files in `tests/`.
`.clang-tidy` also enables stricter compiler warnings, and has checks of its own: against loops that
hide a standard algorithm, loops that copy what they read, code in a header, numbers of items
without their type, and pairs and tuples outside the bindings.

The lint rules limit a C++ function to 40 lines and to a cognitive complexity of 10. They
also refuse the code of a function in a header, except a template, a `constexpr` function, or a very
short function. A `NOLINT` must name its checks and give its reason.

`make typecheck` runs mypy, Pyright, and Pyrefly in their strict modes, on the package, the
examples, the scripts, `docs/screenshots.py`, and the tests. It then runs `make js-check`.

`make js-check` checks the types of the scripts of the web view with the compiler of TypeScript, in
its strict mode. It changes no script: the browser reads them as they are. Write their types in
JSDoc comments, and those of the data that the server sends in `js/composeui_cad.d.ts`. The types of
the page and of the 3D scenes come from ComposeUI, at the commit that `uv.lock` names. The command
downloads the compiler and these types into `vendors/`. It works on Linux, without Node.

## Compare the performance

```bash
make measure
```

`make measure` builds the current sources and the commit of `main` where the branch starts. It runs
the main operations of both, such as reading a file or clicking an edge, and compares the number of
instructions. This number varies by about 1%, much less than a time. It does not include the release
of the models that an operation receives. Run `git fetch origin` first. The report is also in
`build/measure/report.md`.

- A mark `<--` shows a change of more than 3%. Correct it, or explain it in the pull request.
- The last line compares the work to list the edges of a model and of one with twice the parts. A
  mark there shows that this work grows much faster than the model.
- "fails before" shows an operation that the older version cannot run. The output gives the reason.
- `MEASURE_ARGS="--base <commit>"` compares with an older commit of the branch.

The command needs OCCT, `xvfb-run`, and Xauth, as `make test` does. It also needs the counter of
instructions of the processor, which many virtual machines do not have. Without this counter,
install Valgrind 3.22 or newer, which Ubuntu 24.04 has, with `sudo apt install valgrind`. Then use
`MEASURE_ARGS="--cachegrind"`. This is slower, and runs only the operations that need no display.
The CI of a pull request does this, and writes the report in the summary of its run.

Both versions use the installed OCCT. The report does not show the effect of another build of OCCT,
of parallel work, or of a graphics card.

## Build the documentation

```bash
make docs         # into docs/_build/html; a warning fails the build
make screenshots  # the images of docs/images, under Xvfb
```

The API reference comes from the docstrings, so the build needs the installed extensions.

## Send a change

Every change goes through a pull request. A user-visible change adds a line to
[the changelog](../../CHANGELOG.md).

`.github/workflows/ci.yml` runs on each pull request, on Ubuntu 24.04 except for the Windows wheels:

- `make check` and `make typecheck`;
- `make test` on each Python from 3.9 to 3.14, and `make test-memory-errors` on 3.9;
- the wheels of two Pythons, and the build of the documentation site;
- the job `measure`, on a pull request only: it informs, and blocks nothing.

A push to `main` also publishes the site on GitHub Pages. The job `occt` builds OCCT once, without
its Draw module, and puts it in the cache. The key of this cache follows only `occt.mk` and
`patches/occt/`, so keep there what changes the build of OCCT, and nothing else.

`.github/workflows/pull-request.yml` checks the branch name and the commits, as `make hooks` does.

## Release a version

`.github/workflows/release.yml` publishes the wheels to PyPI with
[Trusted Publishing](https://docs.pypi.org/trusted-publishers/): PyPI trusts the workflow, so the
repository stores no token. It publishes no source archive, because `pip` would then try to build
the package without OCCT on the other systems.

Before the first release:

1. Wait for ComposeUI 0.8, and change the extras, as [the roadmap](../../ROADMAP.md) says. Until
   then, the install from TestPyPI fails, and the workflow stops before PyPI.
2. On [PyPI](https://pypi.org/manage/account/publishing/) and on
   [TestPyPI](https://test.pypi.org/manage/account/publishing/), add a publisher for the project
   `composeui-cad`: the owner `ehmoussi`, the repository `composeui-cad`, the workflow
   `release.yml`, and the environment `pypi` (`testpypi` on TestPyPI).
3. In the settings of the repository, check that the two environments `pypi` and `testpypi` have a
   reviewer. Allow only the tags `v*` in `pypi`: a tag on another branch runs the workflow of that
   branch.
4. In `README.md` and `docs/getting-started.md`, replace the build from source with
   `pip install composeui-cad`.

To release a version, for example 0.2.0:

1. In a pull request, give the version its entry in `CHANGELOG.md`: put `## [0.2.0] - 2027-01-20`,
   with the date of the day, below `## [Unreleased]`.
2. Once the pull request is merged, run the Release workflow by hand on `main`, in the Actions of
   the repository, and approve the deployment to `testpypi`. This dry run publishes a development
   version, such as `0.1.1.dev12`, and stops after its install from TestPyPI. Let it finish before
   you push the tag: one release runs at a time.
3. Tag the commit of `main`, and push the tag. A merge makes new commits: those of the branch of the
   pull request are not in the history of `main`.

   ```bash
   git fetch origin
   git tag -a v0.2.0 -m v0.2.0 origin/main
   git push origin v0.2.0
   ```

4. In the run of the Release workflow, approve the deployment to `testpypi`, then the one to `pypi`.

For a tag, the workflow does these steps in this order:

- It checks that the commit is on `main`, and runs the tests again.
- It builds and checks the wheels. Their version must be the one of the tag, and `CHANGELOG.md` must
  have a dated entry for it.
- It publishes to TestPyPI, and installs the version from there on Linux, without an extra and with
  each one. It does not install the wheels for Windows, which the build tests. TestPyPI can list a
  new version late: the install waits up to 20 minutes.
- It publishes to PyPI, then creates the release on GitHub with the changelog entry and the wheels.

If a job fails, use "Re-run failed jobs". "Re-run all jobs" builds the wheels again, and TestPyPI
keeps the first ones: the workflow then stops.

PyPI never accepts the number of a version twice: a mistake in a release needs a new version.
