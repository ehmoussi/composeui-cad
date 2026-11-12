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
installation directory. Neither target links OCCT to the Python extension.
