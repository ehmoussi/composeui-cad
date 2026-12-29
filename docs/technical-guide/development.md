# Development

## Set up the repository

The project needs Linux, [uv](https://docs.astral.sh/uv/), a C++ compiler, and a build of Open
CASCADE Technology (OCCT).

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
- To build OCCT without installing it, run `make build-occt`.

The native extensions use the OCCT installation in `vendors/occt-egl-install`. Install the project
and its development dependencies:

```bash
uv sync --group dev
make hooks
```

`make hooks` makes Git check the branch and the message of each commit.

### Another installation of OCCT

The editable extensions record the local OCCT library directory, so a program that uses them does
not require `LD_LIBRARY_PATH`. If OCCT was installed before the runtime paths were configured, rerun
`make install-occt` and `uv sync --group dev --reinstall-package composeui-cad`. For a different
OCCT installation, configure the build to find its CMake package, for example with
`CMAKE_PREFIX_PATH`. That installation must use EGL (`USE_XLIB=OFF`), and its libraries must also be
able to find their dependencies.

The editable build depends on the OCCT installation remaining at the recorded path. It is not
a portable distribution. The Linux wheel workflow builds the wheel and repairs it separately with
`auditwheel`. The wheel does not include the GL vendor-neutral
dispatch libraries `libEGL.so.1`, `libOpenGL.so.0`, and `libGLdispatch.so.0`. The system must
provide them, for example with the Ubuntu packages `libegl1` and `libopengl0`. Only the viewer and
the Qt widget load them. `import composeui_cad` and `read_step` do not, but they still need the
FreeType and Fontconfig libraries, which OCCT uses.

## Run the tests

The test run needs the OCCT installation described above:

```bash
make test
```

`make test` builds the native extensions, then runs the tests with software OpenGL:

- all the tests on X11;
- the widget tests on native Wayland, in a private headless Weston compositor.

It then checks their combined Python coverage. It requires `xvfb-run`, Xauth, Weston, and X11, GLX,
and EGL support. Some tests check that the widget rejects a GLX context. On Ubuntu, install the
display servers with `sudo apt install xvfb xauth weston`.
To use an existing X11 display instead of Xvfb, run `make test TEST_RUNNER=`. The Wayland suite
always uses its own compositor. These tests do not check GPU acceleration or a real mouse.

## Check the code

`make check` checks the formatting, the lint rules, and the types of the Python code, then the
formatting and the lint rules of the C and C++ code. The C++ checks need the OCCT installation. To
check only one language, run `make check-python` or `make check-cpp`. `make format` formats both.

`make typecheck` runs mypy, and Pyright and Pyrefly on the tests.

## Build the documentation

```bash
make docs         # into docs/_build/html; a warning fails the build
make screenshots  # the images of docs/images, under Xvfb
```

The API reference comes from the docstrings, so the build needs the installed extensions.

## Send a change

Every change goes through a pull request. Its CI runs the checks and the full suite on each
supported Python. A user-visible change adds a line to [the changelog](../../CHANGELOG.md).
