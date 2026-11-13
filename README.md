# composeui-cad

## Build the OCCT vendor

The OCCT build requires CMake, a C++ compiler, and development packages for its enabled
modules. On Ubuntu 22.04, install the build tools and dependencies for the default
configuration with:

```bash
sudo apt update
sudo apt install build-essential cmake curl tcl-dev tk-dev libfreetype6-dev \
  libx11-dev libxext-dev libxmu-dev libxi-dev libgl1-mesa-dev
```

Then run:

```bash
make build-occt
```

This downloads OCCT V8_0_1 if needed and builds its Release configuration in `build/occt`.
The build uses four parallel jobs by default; change this with, for example,
`make build-occt OCCT_BUILD_JOBS=2`. Pass additional CMake options using `OCCT_CMAKE_ARGS`.
To build and install OCCT locally, run:

```bash
make install-occt
```

This installs OCCT in `vendors/occt-install`. Set `OCCT_INSTALL_PREFIX` to use another
installation directory. On Linux, the installed OCCT libraries use relative runtime paths to
find one another. `OCCT_INSTALL_RPATH` can override those paths.

## Run the Qt example on Linux

After installing OCCT, install the project and its development dependencies:

```bash
uv sync --group dev
uv run python -m examples.qt_window
```

The editable extension records the local OCCT library directory, so the example does not
require `LD_LIBRARY_PATH`. It requires X11 or XWayland and an OpenGL-capable display. If
OCCT was installed before the runtime paths were configured, rerun `make install-occt` and
`uv sync --group dev --reinstall-package composeui-cad`. For a different OCCT installation,
configure the build to find its CMake package, for example with `CMAKE_PREFIX_PATH`; its
libraries must also be able to find their dependencies.

The editable build depends on the OCCT installation remaining at the recorded path. It is not
a portable distribution. The Linux wheel workflow repairs wheels separately with `auditwheel`.
