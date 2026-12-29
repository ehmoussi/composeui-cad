# composeui-cad

`composeui-cad` is checked only on Linux. The viewer requires EGL, which Windows and macOS do not
provide.

## Scope

`composeui-cad` aims to let a Python application open, display, query, and transform existing CAD
geometry. The application does not need to use Open CASCADE Technology (OCCT), the CAD library
behind it.

Today, the package loads STEP files, displays a model in a Qt widget or in a
[ComposeUI](https://github.com/ehmoussi/composeui) view, tells which face the user clicks, and shows
groups of faces in color. It gives the parts of the file, with their names and colors. It fuses the
parts that touch or overlap, cuts the parts where they meet, finds the parts with a wrong shape,
measures areas, volumes, and distances, and writes STEP and BREP files.

These features are planned, and are not available yet:

- **Display:** the ComposeUI view on the web.
- **Interaction:** selection of parts and edges, and access to the mouse events and to temporary
  drawings, so that an application can build its own tools.
- **Transformations:** operations on existing parts, such as move and cut.

The package does not aim at these features for now. This can change if applications need them:

- the design of new geometry, such as sketches, extrusions, and fillets;
- meshing for simulation;
- direct access to OCCT classes.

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

This downloads OCCT V8_0_1 if needed and builds it in `build/occt-egl`. The build uses EGL, which
works on Wayland and on X11, and not GLX. It uses four parallel jobs by default. To change this,
run for example `make build-occt OCCT_BUILD_JOBS=2`. Pass additional CMake options using
`OCCT_CMAKE_ARGS`.

To build and install OCCT locally, run:

```bash
make install-occt
```

This installs OCCT in `vendors/occt-egl-install`. Set `OCCT_INSTALL_PREFIX` to change this
directory. On Linux, installed OCCT libraries use relative runtime paths to find one another.
`OCCT_INSTALL_RPATH` can override those paths.

## Run the Qt example on Linux

The native extensions use the OCCT installation in `vendors/occt-egl-install`. Install it with
`make install-occt`, then install the project and its development dependencies:

```bash
uv sync --group dev
```

Then run the example, on Wayland or on X11:

```bash
uv run python -m examples.qt_window
```

The viewer needs an EGL context from Qt. On X11, Qt uses GLX by default. Importing
`composeui_cad.qtcadwidget` selects EGL: it sets the environment variable `QT_XCB_GL_INTEGRATION` to
`xcb_egl`, unless the variable already has a value. This choice also applies to the other OpenGL
widgets of the application and to the programs that it starts. It has no effect on Wayland.

Qt reads this variable once, when the application creates its first OpenGL, Qt Quick, or video
widget. Import `composeui_cad.qtcadwidget` before that. An import at the start of the program is
enough.

If Qt provides no EGL context, or no OpenGL context at all, `QtCadWidget` emits
`initialization_failed` and keeps the message in `initialization_error`. A retry cannot fix this
error: correct the cause, then restart the application. On X11, the message says what to check. To
see which integration Qt starts, run the application with `QT_LOGGING_RULES=qt.qpa.gl=true`.

This example uses the `QtCadWidget` widget. `examples/composeui_app.py` is a ComposeUI application.
It shows a list of files, the model, and the tree of its parts. It can fuse the parts of the same
color, split the parts where they meet, and save the result as a STEP file:

```bash
uv run python -m examples.composeui_app
```

To add more models to this list, download ten
[sample files from the STEP Tools site](https://www.steptools.com/docs/stpfiles/), some of them
assemblies, and eleven
[files with colors from NIST](https://www.nist.gov/ctl/smart-connected-systems-division/smart-connected-manufacturing-systems-group/mbe-pmi-0).
The download is about 24 MB. If the example is already open, restart it to see them:

```bash
make download-step-examples
```

The command checks the SHA-256 of each file and writes the missing files to `vendors/step-examples`,
which Git ignores. If it reports a wrong SHA-256 for a file in this directory, delete the file and
run the command again.

The files are not part of this project. NIST allows the use of its files without restrictions. Their
use here does not imply that NIST endorses this project. Some files of the STEP Tools site come from
other organizations. The
[terms of the STEP Tools site](https://www.steptools.com/copyright.html) allow informational,
non-commercial use only, and each copy must include their copyright notice. These terms do not
mention the sample files specifically.

The automated tests run the widget on X11 and on native Wayland, with software OpenGL only.

The editable extensions record the local OCCT library directory, so the example does not
require `LD_LIBRARY_PATH`. If OCCT was installed before the runtime paths were configured,
rerun `make install-occt` and `uv sync --group dev --reinstall-package composeui-cad`. For a
different OCCT installation, configure the build to find its CMake package, for example with
`CMAKE_PREFIX_PATH`. That installation must use EGL (`USE_XLIB=OFF`), and its libraries must also be
able to find their dependencies.

The editable build depends on the OCCT installation remaining at the recorded path. It is not
a portable distribution. The Linux wheel workflow builds the wheel and repairs it separately with
`auditwheel`. The wheel does not include the GL vendor-neutral
dispatch libraries `libEGL.so.1`, `libOpenGL.so.0`, and `libGLdispatch.so.0`. The system must
provide them, for example with the Ubuntu packages `libegl1` and `libopengl0`. Only the viewer and
the Qt widget load them. `import composeui_cad` and `read_step` do not, but they still need the
FreeType and Fontconfig libraries, which OCCT uses.

## Import the package

`import composeui_cad as cad` gives all the public names, such as `cad.read_step`,
`cad.QtCadWidget`, and `cad.GeometryView`. The names that need Qt, OpenGL, or ComposeUI load them on
their first use, and the import does not. If a name needs an extra that is not installed, its first
use raises an `ImportError` that names the extra.

On X11, the module of `QtCadWidget` makes Qt use EGL. Qt reads this choice when it first needs
OpenGL. If your application shows another OpenGL widget before it uses `cad.QtCadWidget`, write
`from composeui_cad import QtCadWidget` at the top of a module that it imports first. A
`GeometryView` in a ComposeUI application does not need this.

## Load a STEP file

`read_step` returns the shapes of a STEP file as one `CadModel`. It raises `ValueError` if the file
cannot be read or if it gives nothing to display.

OCCT can convert some shapes and fail on others, for example in a damaged file. `read_step` then
returns the model without an error, and `missing_shapes` counts the missing shapes by type:

```python
import composeui_cad as cad

cad_model = cad.read_step("assembly.step")
if cad_model.missing_shapes:
    print("Incomplete model:", cad_model.missing_shapes)  # for example {"face": 2, "solid": 1}
```

- `"solid"`: the model omits the whole solid.
- `"surface"`: the model omits a whole surface, which is a group of faces that belongs to no solid.
- `"face"`: the model omits the face, which leaves a hole.
- `"edge"`: the model omits the edge. It keeps the faces that use it, but their shape can be wrong,
  even without a `"boundary"` entry.
- `"boundary"`: the outline of a face, or of a hole in it, is missing or incomplete in the file. The
  model keeps the face, but its shape can be wrong. For example, the face can be much too large.

A type without a missing shape has no key, so use for example `missing_shapes.get("face", 0)`. The
dictionary is empty when `read_step` finds no loss. This does not prove that the model is correct:
other losses can go unreported. For example, `read_step` does not check coordinates, tessellated
geometry, or an outline that the file defines but OCCT cannot convert.
`QtCadWidget` displays an incomplete model without a warning: check `missing_shapes` in the
application.

`undefined_references` counts the references in the file to an entity that the file does not define.
If it is not 0, the file is damaged, for example by a manual change. The model can still be
complete, because the reference can belong to data that `read_step` does not use.

### Parts, names, and colors

`parts` gives the parts of the model, in the order of the file:

```python
for number, part in enumerate(cad_model.parts):
    print(number, part.path, part.name, part.color, part.faces)
# for example 3 ('as1-ug', 'LB_ASSEM', 'NBA3') nut None (29, 30, 31, 32, 33, 34, 35)
```

- `name` is the name in the file. Names are not unique: a file can give the same one to all its
  parts. Use the number of the part to identify it. A part without a name takes the one of the
  assembly above it, which is then not in `path`. `name` is `None` if none of them has a name.
- `path` gives the names of the assemblies that contain the part, from the whole model. It omits an
  assembly without a name.
- `faces` gives the numbers of its faces. `cad_model.part_of_face(face)` gives the number of the
  part that has a face. Parts can share a face, for example after `cad.split_parts`: this is then
  the number of the first one. The view also uses the first one, for the color and the name.
- `color` is the color that the file gives to most of its faces, as `#rrggbb`, or `None`: many files
  have no color. `face_colors` gives the color of each face that differs, or `None` for a face
  without a color in a part that has one.

A part with several solids gives one for each of them, and one for its faces outside the solids. A
part without a face, such as a wire, is not in `parts`. If a damaged file loses its names or its
colors, the shapes stay. `read_step` does not read the other files that an assembly can name.

### Fuse, split, and check parts

`cad.fuse_parts` makes one part of the parts of a group that touch each other. A group is a name and
the numbers of its parts. For example, this fuses the parts that have the same color:

```python
from collections import defaultdict

groups = defaultdict(list)
for number, part in enumerate(cad_model.parts):
    groups[part.color or "no color"].append(number)
fused = cad.fuse_parts(cad_model, groups)
for part in fused.parts:
    print(part.name, "comes from the parts", part.sources)
```

`cad.split_parts(cad_model)` cuts the parts where they meet. Two parts that touch then share the
same face, and the volume where parts overlap becomes a part. `sources` gives all the parts that a
new part comes from.

- Both return a new model and do not change the first one. The numbers of the parts and of the faces
  are new, so compute your groups of faces again.
- A fused part has the name of its group and is in no assembly: its `path` is empty. If a group has
  several sets of parts that touch, each set gives a part with this name.
- Parts touch if they share a surface or overlap. A common edge or point is not enough, nor is a gap
  larger than the tolerance of the shapes.
- A part that is not one solid, such as a surface, does not change. What belongs to no part, such as
  a wire, is not in the new model. The new model keeps `missing_shapes` and `undefined_references`.
- OCCT can fail on shapes that are not precise. The functions then raise `RuntimeError`.
- OCCT can also give a wrong shape without an error. `cad.find_invalid_parts(model)` gives the
  numbers of the parts whose shape breaks its rules, or whose tolerance is above 1 % of their size.
  The tolerance is the largest gap that OCCT accepts between the edges and the surfaces. Call it on
  the result of each operation.
- `cad.fuse_parts` raises `RuntimeError` if OCCT gives a fused part such a tolerance, and the parts
  of its group do not explain it.
- A large assembly can take several seconds. OCCT uses several processors, and the functions release
  the GIL as `read_step` does.

### Measure

```python
cad.measure_area(cad_model, part.faces)  # in square millimeters
cad.measure_volume(cad_model, 3)  # of the part 3, in cubic millimeters
gap = cad.measure_distance(cad_model, 3, 7)
print(gap.value, "mm, between", *gap.points)
```

- The volume is `None` for a part that is not a closed solid, such as a surface.
- The distance is 0 if the parts touch, overlap, or if one is inside the other. `points` has the
  point of each part where the distance is the smallest.
- OCCT measures the surfaces, not the triangles of the display. The result is approximate for
  free-form surfaces, and it is wrong for a part that `cad.find_invalid_parts` gives. The functions
  raise `RuntimeError` for a face that the file gives only as triangles.
- A distance can take about a second for complex parts, and each function waits for the current read
  or operation. Call them from another thread to keep a window responsive.

### Write a file

```python
cad.write_step(fused, "fused.step")
cad.write_step(cad_model, "grouped.step", groups)
cad.write_brep(cad.split_parts(cad_model), "split.brep")
```

`write_step` writes the parts with their names, their colors, and the assemblies of `path`. The
order of the parts can change, and two assemblies with the same path become one. With groups, the
parts of each group are in one assembly with its name, instead of their own assemblies. The lengths
are in millimeters. The file does not have what belongs to no part, such as a wire, nor what
`read_step` does not read, such as dimensions and tolerances. An incomplete model gives no warning:
check `missing_shapes`.

STEP cannot share a face between two parts: each one has its own copy. `write_brep` writes the
format of OCCT, which keeps the shared faces and the wires, but no name and no color.

Both write a temporary file beside the target. An existing file is replaced only when the new one is
complete.

### Keep the window responsive

A large file can take several seconds. `read_step` releases Python's global lock (the GIL), so
another thread can call it. Give the model to the widget on the thread of the window. In this
example, `widget` is a `QtCadWidget`:

```python
from qtpy.QtCore import QThread, Signal

import composeui_cad as cad


class Loader(QThread):
    loaded = Signal(object)
    failed = Signal(str)

    def run(self):
        try:
            self.loaded.emit(cad.read_step("assembly.step"))
        except ValueError as error:
            self.failed.emit(str(error))


loader = Loader()
loader.loaded.connect(widget.set_model)
loader.failed.connect(print)
loader.start()
```

Keep a reference to the thread, and call `loader.wait()` before the application exits.
`examples/qt_window.py` is a complete example. Reads, operations on parts, measurements, and writes
run one after the other. Do not fork the process during one of them: the next one in the child
process would wait forever. With `multiprocessing`, use the `spawn` method.

`read_step` also creates the triangles that the viewer displays, so that the first display does less
work on the thread of the window. The display of a large model can still block the window for a
moment.

### Files that crash OCCT

OCCT crashes on some damaged files. On Linux, `read_step` lets OCCT turn an invalid memory access
during the conversion into missing shapes. If nothing is left to display, it raises `ValueError`.
This protection has limits:

- A crash while OCCT reads the names or the colors loses only these.
- The memory that OCCT used for the lost shapes is not released.
- It does not cover a crash while OCCT parses the file, fuses, splits, checks, or writes parts, a
  crash in the viewer, or another type of crash. These still end the process.
- OCCT can also crash while it creates the triangles of a face. `read_step` then keeps the face, but
  the viewer can display it incompletely, and `missing_shapes` does not count it.
- It is not checked on macOS. Windows has no protection.

## Show a model in a ComposeUI application

`GeometryView` is a view for ComposeUI applications. It needs the `pyside6` extra. The `ui` extra
installs ComposeUI without Qt: an application can then define the view, but not show it. Only the Qt
backend shows the view.

`GeometryView` needs a version of ComposeUI after 0.7.0. That version is not released yet. In this
repository, `uv sync --group dev` installs it from Git. In another project, give the same Git source
as `[tool.uv.sources]` in `pyproject.toml`.

```python
import composeui as cui

import composeui_cad as cad


@cui.define_view
class AppView(cui.MainView):
    geometry: cad.GeometryView = cui.child(cad.GeometryView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.geometry.failed.connect(print)
        self.geometry.cad_model = cad.read_step("assembly.step")


cui.run(build_main_view=AppView, default_backend=cui.RendererType.QT)
```

The user rotates the model with the left button, moves it with the middle button, and zooms with the
wheel. A model that is whole on the screen turns around the center of gravity of its surface. A fit
puts this center in the middle of the view: the model then turns in place. If a part of the model is
outside the view, the model turns around the point under the mouse at the start of the drag, or
around the center of gravity if the mouse is beside the model. Hidden faces do not count. A left
click without a move clicks a face. `GeometryView` has the names of `MeshView`, the ComposeUI view
for meshes, where both do the same. It does not show results, such as fields or deformations: use a
`MeshView` for them.

- `cad_model` is the model shown. Set it to `None` to empty the view. A saved study does not contain
  it.
- `edges`, `edge_width`, and `edge_color` draw the edges of the faces, except between two faces that
  continue each other smoothly. The background follows the theme.
- `file_colors` draws the model in the colors of its file, while no group is shown. The faces
  without a color in the file have the color of the view, which follows the theme. With `False`, all
  the faces have it.
- `camera` is `None` to fit the model, a `CameraPreset`, such as `FRONT`, `TOP`, or `ISO`, or a
  `CameraSide` to fit it from a side, or a `MeshCamera`. When the user moves the camera, the view
  stores a `MeshCamera` and emits `camera_changed`. A saved study contains it. A new model does not
  change it: call `fit_camera()` to show the whole model again, from the same side.
- `up` is the axis of the model that points up: `"z"` by default, `"y"`, or `"x"`. Set it when a
  model appears on its side: `read_step` does not give the axis. It applies when `camera` is `None`
  or a preset, and when the user clicks an axis. It does not change the points of the model. A
  `CameraSide` or a `MeshCamera` has its own direction up, and the view stores a `MeshCamera` when
  the user moves the camera. To apply a new `up` then, set `camera` to `None` or to a preset. A
  saved study does not contain `up`.
- `orientation_axes` shows the x, y, and z axes. A click on an end of an axis looks from there.
- `title` and `description` name the view. `can_enlarge` adds a button that gives the view the whole
  window. The save button writes a PNG image, with the title, on a white background and at twice the
  size of the view. If this fails, the reason is in the Python log.
- `clicked` emits a `GeometryPick`: the number of the `face`, the `point`, the groups of the face,
  and the number of its `part` in `cad_model.parts`. The point is in millimeters: `read_step`
  converts the lengths of the file. The face numbers start at 0. They can change with the file or
  with the version of `composeui-cad`. Enter clicks at the center of the view.
- `hover_texts` changes the text shown where the mouse rests. By default, it gives the name of the
  part, if it has one, the face number, and the point. `{"face": "Face {number}"}` keeps one line,
  and an empty dictionary shows nothing.
- `groups` names groups of faces, `shown_groups` gives each of the named groups a color, and
  `other_faces` draws the other faces transparent, opaque, or not at all (`OtherCells`):

  ```python
  self.geometry.groups = {"inlet": [4, 5], "wall": [0, 1, 2]}
  self.geometry.shown_groups = ["inlet", "wall"]
  ```

  To show one part, use its faces: `groups = {"nut": list(cad_model.parts[3].faces)}`.
  A saved study contains `shown_groups` and `other_faces`, but not `groups`: set `groups` again.
- `failed` emits the reason when the view cannot show the model. The reason is also in the Python
  log. The view tries again when `cad_model` changes. To set the same model again, set `None` first.
  When a new model fails, the view becomes empty. Without an EGL context, each try fails: correct
  the cause, then restart the application.
- `height` is the height in pixels, 400 by default. It has no effect if the field fills the column:

  ```python
  geometry: cad.GeometryView = attrs.field(
      default=cui.child(cad.GeometryView), metadata={cui.FILL: True}
  )
  ```

`examples/composeui_app.py` reads the files in a task, so that the window stays responsive. Set
`cad_model` on the thread of the window: the `finished` signal of a task runs there. The view shows
an incomplete model without a warning: check `missing_shapes` in the application.

The view can share a page with a `MeshView`, which needs the `vtk` extra of ComposeUI. ComposeUI
imports the renderer of the view before it creates its first widget. This import selects EGL for the
whole application, as the import of `composeui_cad.qtcadwidget` does. The renderer loads the viewer
when the view first shows.

## Viewer failures and recovery

When replacing a model, the native viewer prepares the new shape before removing the current
shape. If preparation fails and candidate cleanup succeeds, the current shape remains in the
viewer. Cleanup, removal, fitting, and other native operation failures invalidate the viewer and
raise `composeui_cad.viewer.ViewerInvalidError`, a `RuntimeError`. EGL restoration failures also
invalidate the viewer, but retain their `EglContextRestoreError` type.

The native viewer and its errors are also in the module `composeui_cad.viewer`. Importing it, or
using `cad.Viewer` or one of these errors, loads EGL and OpenGL.

`Viewer.is_valid` reports whether operations are allowed. An invalid or closed viewer rejects
display, removal of the model, drawing, picking, and view controls. `Viewer.invalidate()` blocks use
without releasing resources. `Viewer.close()` releases resources and is safe to repeat. It requires
the viewer's owning native context to be current.

`QtCadWidget.clear_model()` removes the model. If the removal fails, the viewer becomes invalid, and
a retry recreates it without a model.

`QtCadWidget` exposes `viewer_error` when the viewer becomes invalid. It retains the last committed
model, the camera, the colors, and the groups. Call `retry_initialization()` or `retry_rendering()`
to recreate the viewer from that model on the next paint. After a normal paint error,
`retry_rendering()` draws again without recreating the valid viewer. Recovery does not roll back the
failed native operation.

Deleting the widget, directly or through its parent, also attempts to release its viewer
before the native context is destroyed. This cleanup does not require a live Python widget wrapper.
If the widget cannot acquire its context during cleanup, it retains the invalid native viewer.
Retry or close attempts cleanup again before releasing it. Context destruction makes one final
attempt; a recreated Qt context never reuses the old viewer. If the owning context is permanently
unavailable, native resources are deliberately retained until process exit, rather than invoking
OCCT destructors through a dead or unrelated context. This fallback can retain CPU memory and
driver resources; it is not successful cleanup.

## Run the tests on Linux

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

Viewer operations restore the previous native context and surfaces, including an initially
unbound context. If restoration fails, the operation raises
`composeui_cad.viewer.EglContextRestoreError`, a `RuntimeError`. If the operation also failed,
the message reports both failures. The operation might already have changed the viewer; the
exception does not guarantee rollback.

## Check the code

`make check` checks the formatting, the lint rules, and the types of the Python code, then the
formatting and the lint rules of the C and C++ code. The C++ checks need the OCCT installation. To
check only one language, run `make check-python` or `make check-cpp`. `make format` formats both.
