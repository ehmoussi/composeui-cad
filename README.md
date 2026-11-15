# composeui-cad

## Build the OCCT vendor

The OCCT build requires CMake, a C++ compiler, and development packages for its enabled
modules. On Ubuntu 22.04, install the build tools and dependencies for the default
configuration with:

```bash
sudo apt update
sudo apt install build-essential cmake curl tcl-dev tk-dev libfreetype6-dev \
  libx11-dev libxext-dev libxmu-dev libxi-dev libgl1-mesa-dev libegl-dev
```

Then run:

```bash
make build-occt
```

This downloads OCCT V8_0_1 if needed and builds its X11 and EGL Release configurations in
`build/occt` and `build/occt-egl`. The builds use four parallel jobs by default. To change this,
run for example `make build-occt OCCT_BUILD_JOBS=2`. Pass additional CMake options using
`OCCT_CMAKE_ARGS`.
To build and install both variants locally, run:

```bash
make install-occt
```

This installs X11 OCCT in `vendors/occt-install` and EGL OCCT in
`vendors/occt-wayland-install`. Set `OCCT_INSTALL_PREFIX` and `OCCT_EGL_INSTALL_PREFIX` to
change their installation directories. Use separate directories for the two variants.
To build or install only one variant, use `make build-occt-x11`, `make build-occt-egl`,
`make install-occt-x11`, or `make install-occt-egl`. On Linux, installed OCCT libraries use
relative runtime paths to find one another. `OCCT_INSTALL_RPATH` can override those paths.

## Run the Qt example on Linux

After installing OCCT, install the project and its development dependencies:

```bash
uv sync --group dev
uv run python -m examples.qt_window
```

The editable extension records the local OCCT library directory, so the example does not
require `LD_LIBRARY_PATH`. It requires X11 or XWayland and an OpenGL-capable display. If
OCCT was installed before the runtime paths were configured, rerun `make install-occt-x11` and
`uv sync --group dev --reinstall-package composeui-cad`. For a different OCCT installation,
configure the build to find its CMake package, for example with `CMAKE_PREFIX_PATH`; its
libraries must also be able to find their dependencies.

The editable build depends on the OCCT installation remaining at the recorded path. It is not
a portable distribution. The Linux wheel workflow repairs wheels separately with `auditwheel`.

## Run the tests on Linux

The combined test run needs both OCCT installations described above:

```bash
make test
```

`make test` builds both extension variants, runs their tests using Xvfb and software OpenGL,
and checks combined Python coverage. It requires `xvfb-run`, Xauth, and X11, GLX, and EGL
support. To use an existing X11 display instead of Xvfb, run `make test TEST_RUNNER=`.
This does not test native Wayland or GPU acceleration.

When an EGL viewer operation cannot restore the previous native EGL context and surfaces, it
raises `composeui_cad.EglContextRestoreError`, a `RuntimeError`. If the operation also failed,
the message reports both failures. The operation might already have changed the viewer; the
exception does not guarantee rollback.
