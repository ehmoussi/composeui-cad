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

By default, the native extension uses the EGL variant of OCCT in
`vendors/occt-wayland-install`. Install it with `make install-occt-egl`, then install the
project and its development dependencies:

```bash
uv sync --group dev
```

The EGL viewer needs an EGL context from Qt. On Wayland, run:

```bash
uv run python -m examples.qt_wayland
```

On X11, Qt uses GLX by default. Select Qt's EGL integration with an environment variable:

```bash
QT_XCB_GL_INTEGRATION=xcb_egl uv run python -m examples.qt_wayland
```

An application can also set this variable in `os.environ` before it creates `QApplication`. If
Qt provides no EGL context, or no OpenGL context at all, `QtEglCadWidget` emits
`initialization_failed` and keeps the message in `initialization_error`. On X11, the message names
the variable to set. A retry cannot fix this error: restart the application with the variable set.

The `QtEglCadWidget` widget in this example is experimental. The tests run it on X11 and on native
Wayland, with software OpenGL only.

The editable extension records the local OCCT library directory, so the example does not
require `LD_LIBRARY_PATH`. If OCCT was installed before the runtime paths were configured,
rerun `make install-occt-egl` and `uv sync --group dev --reinstall-package composeui-cad`. For a
different OCCT installation, configure the build to find its CMake package, for example with
`CMAKE_PREFIX_PATH`; its libraries must also be able to find their dependencies.

### Use the X11 variant

The `QtCadWidget` widget needs the X11 (GLX) variant of OCCT in `vendors/occt-install` and Qt's
`xcb` platform. It requires X11 or XWayland. Install that variant with `make install-occt-x11`,
then rebuild the extension without EGL:

```bash
uv sync --group dev --reinstall-package composeui-cad \
  --config-settings-package 'composeui-cad:cmake.define.COMPOSEUI_CAD_USE_EGL=OFF'
uv run python -m examples.qt_window
```

A later `uv sync` keeps this build. To return to the EGL variant, run
`uv sync --group dev --reinstall-package composeui-cad`.

The editable build depends on the OCCT installation remaining at the recorded path. It is not
a portable distribution. The Linux wheel workflow builds the wheel with the EGL variant and
repairs it separately with `auditwheel`. The wheel does not include the GL vendor-neutral
dispatch libraries `libEGL.so.1`, `libOpenGL.so.0`, and `libGLdispatch.so.0`. The system must
provide them, for example with the Ubuntu packages `libegl1` and `libopengl0`.

## Viewer failures and recovery

When replacing a model, the native viewer prepares the new shape before removing the current
shape. If preparation fails and candidate cleanup succeeds, the current shape remains in the
viewer. Cleanup, removal, fitting, and other native operation failures invalidate the viewer and
raise `composeui_cad.ViewerInvalidError`, a `RuntimeError`. EGL restoration failures also
invalidate the viewer, but retain their `EglContextRestoreError` type.

`Viewer.is_valid` reports whether operations are allowed. An invalid or closed viewer rejects
display, drawing, picking, and view controls. `Viewer.invalidate()` blocks use without releasing
resources. `Viewer.close()` releases resources and is safe to repeat; an EGL viewer requires its
owning native context to be current for cleanup.

Both Qt widgets expose `viewer_error` and clear selection when the viewer becomes invalid.
They retain the last committed model. Call `retry_initialization()` to recreate the viewer from
that model. For `QtEglCadWidget`, `retry_rendering()` also recreates an invalid viewer; a normal
paint error retries rendering without recreating a valid viewer. Recovery does not roll back the
failed native operation.

Deleting an EGL widget, directly or through its parent, also attempts to release its viewer
before the native context is destroyed. This cleanup does not require a live Python widget wrapper.
If the EGL widget cannot acquire its context during cleanup, it retains the invalid native viewer.
Retry or close attempts cleanup again before releasing it. Context destruction makes one final
attempt; a recreated Qt context never reuses the old viewer. If the owning context is permanently
unavailable, native resources are deliberately retained until process exit, rather than invoking
OCCT destructors through a dead or unrelated context. This fallback can retain CPU memory and
driver resources; it is not successful cleanup.

## Run the tests on Linux

The combined test run needs both OCCT installations described above:

```bash
make test
```

`make test` builds both extension variants, then runs three test suites with software OpenGL:

- the X11 variant on X11;
- the EGL variant on X11;
- the EGL variant on native Wayland, in a private headless Weston compositor.

It then checks their combined Python coverage. It requires `xvfb-run`, Xauth, Weston, and X11, GLX,
and EGL support. On Ubuntu, install the display servers with `sudo apt install xvfb xauth weston`.
To use an existing X11 display instead of Xvfb, run `make test TEST_RUNNER=`. The Wayland suite
always uses its own compositor. These tests do not check GPU acceleration or a real mouse.

EGL viewer operations restore the previous native context and surfaces, including an initially
unbound context. If restoration fails, the operation raises
`composeui_cad.EglContextRestoreError`, a `RuntimeError`. If the operation also failed,
the message reports both failures. The operation might already have changed the viewer; the
exception does not guarantee rollback.
