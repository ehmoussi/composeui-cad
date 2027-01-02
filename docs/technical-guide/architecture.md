# Architecture

ComposeUI CAD has three layers. Each one works without those below it in this table:

| Layer | Code | Needs |
| --- | --- | --- |
| Geometry | `_core`, in `cpp/core/`, and `composeui_cad` | OCCT |
| Viewer | `_viewer`, in `cpp/viewer/`, and `QtCadWidget` | OCCT, EGL on Linux or WGL on Windows, Qt for the widget |
| App | `composeui_cad.app`, with `GeometryView` | ComposeUI, and Qt or a browser to show the view |

`_core` and `_viewer` are C++ extensions made with
[nanobind](https://nanobind.readthedocs.io/). Both use Open CASCADE Technology (OCCT), the CAD
library. Both also contain the code of `cpp/model/`: the model that `_core` creates and `_viewer`
displays.

## The rules between the layers

- **The geometry does not load a display library.** A script on a server can read a file.
- **The native code knows neither Qt nor ComposeUI.** The viewer draws in the current OpenGL
  context. Only `gl_context.h` and `gl_context.cpp`, in `cpp/viewer/`, know EGL and WGL.
- **`import composeui_cad` stays light.** A name that needs Qt, ComposeUI, or OpenGL loads it on its
  first use.
- **An operation gives a new model.** It works on a copy of the shapes, because another thread can
  display the first ones.

## Threads

`read_step`, the operations, and the measures release the GIL, so that a window stays responsive
when a thread calls them. They run one at a time, because some data of OCCT belongs to the whole
process. OCCT itself uses several processors inside one operation. It does not in a process created
with `fork`, nor when the system refuses new threads: it would wait for them forever. The function of
the next section does not wait for the others.

## The data for a browser

A browser cannot use `_viewer`, which needs OCCT and the OpenGL of the system, so `_core` prepares
what it draws: `make_display_data` gives the triangles that `read_step` or an operation created, the
normals of the surfaces, the lines of the edges, the vertices, the faces of each edge and vertex,
and the colors of the file. The items have the order of their numbers, so a click gives back the
number of a face.

- **`make_display_data` only reads the model,** and does not take the lock of the operations: a
  server can prepare a model while it reads another file. OCCT stores the normals in the triangles
  that it receives, so the function works on a copy of them when it needs the normals of a surface.
- **A face without a surface has no exact normal.** A file can give only its triangles, often with
  their normals. If it gives none that are usable, `create_triangles` averages those of the
  triangles around each point, before another thread can use the model. It first removes the
  triangles of a damaged file that name a missing point: OCCT does not check them.
- **The points start from the middle of the model.** A browser uses 32-bit numbers, which lose the
  details of a model far from the origin.
- **`encode_model` makes the bytes once for each model,** also when several users show it. They are
  released with the model.
- **The bytes have a form that compresses well.** `pack_rows` writes each point as its difference
  with the one before, and puts the bytes of the same rank together. gzip, which ComposeUI uses for
  each answer, then makes the answer 1.4 to 2.1 times smaller for the files of 5,000 to 31,000
  triangles that were measured, and 3.7 times for one of 376,000. A small model stays about the
  same. The browser gets the exact numbers back with `unpackRows`. ComposeUI defines this form, for
  its own 3D scenes too.

## The web view

`app/web.py` runs on the server, and the scripts of `app/static/` in the browser. ComposeUI gives
the 3D scene, which uses three.js: the camera, the mouse, the axes, and the saved image.
`geometry.js` adds the model, its colors, and what the user points at. `labels.js` draws the labels.

- **The page receives four things.** The element has the style and the camera as JSON. The model,
  the groups, and the labels have an address each, which changes with them, so the browser asks for
  the model again only when it changes.
- **An address never names two models.** The browser keeps what it receives, also after the server
  starts again. Thus the name of a model is random: see `name_model`.
- **The old image stays until all the new data is there.** Each answer of the server can replace the
  element, so the script keeps the scene and moves it into the new element.
- **The browser finds the vertex, the edge, or the face under the mouse,** as `near_items.h` does
  for Qt. The server receives its number and the point. `_read_place` refuses an item that the model
  does not have, or that `pickable` does not allow, and a point that is not three finite numbers. It
  does not check that the point is on the item.
- **The places of the labels are computed twice:** in `_labels.py` for Qt, and in `labels.js`,
  because the texts must move with each image of a drag, without the server. Change both together,
  and the sizes of `_label_layer.py` too. `tests/test_web_labels.py` compares the places.
- **The labels do not stop a drag.** To find what hides them, `labels.js` has a few milliseconds for
  each image, and continues in the next one. A label keeps its last state until then.
- **The user's camera wins,** except after a new model. The page numbers its moves. An answer with
  an older number does not move the camera back.

## The files

[`AGENTS.md`](../../AGENTS.md) and the skills of `.agents/skills/` give the rules for a change.

```text
src/composeui_cad/__init__.py        # public Python API
src/composeui_cad/_operations.py     # change, check, and write the parts of a model
src/composeui_cad/_measures.py       # measure areas, lengths, volumes, and distances
src/composeui_cad/_geometry.py       # values that describe surfaces and curves
src/composeui_cad/_numbers.py        # types of the numbers of the items, and colored groups
src/composeui_cad/_display_data.py   # bytes of a model for a viewer without OCCT
src/composeui_cad/viewer.py          # public API of the native viewer and its errors
src/composeui_cad/_core.pyi          # type stub for the geometry extension
src/composeui_cad/_viewer.pyi        # type stub for the viewer extension
src/composeui_cad/qtcadwidget.py     # Qt widget
src/composeui_cad/_labels.py         # labels and distances, and their places on the screen
src/composeui_cad/_label_layer.py    # draws the labels over the widget
src/composeui_cad/_orientation_axes.py  # draws the axes in the corner of the widget
src/composeui_cad/_up_axis.py        # turns the sides of a model that has another axis than z up
src/composeui_cad/_qt_platform.py    # selects EGL on X11, and explains a missing context
src/composeui_cad/app/view.py        # GeometryView, the view for ComposeUI, without a toolkit
src/composeui_cad/app/web.py         # its web renderer: the page, the data, and the events
src/composeui_cad/app/static/        # scripts and style of the web view
js/composeui_cad.d.ts                # types of these scripts and of their data
js/tsconfig.json                     # options of `make js-check`, which checks these types
src/composeui_cad/app/_qgeometry.py  # Qt widget of the view: title, buttons, and QtCadWidget
src/composeui_cad/app/qt.py          # its Qt renderer, which a `composeui.renderers` entry gives
src/composeui_cad/py.typed           # marks the package as typed
src/composeui_cad/_version.py        # generated by setuptools-scm
cpp/model/model.h, .cpp              # model that _core creates and _viewer displays
cpp/model/model_keys.h, .cpp         # keys of the items, their places in the file, the assemblies
cpp/model/model_edges.h, .cpp        # edges and vertices, and what they touch
cpp/model/edge_lines.h, .cpp         # the line that a viewer draws for an edge
cpp/model/model_history.h, .cpp      # earlier models, and what their items became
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
cpp/core/part_operations.h, .cpp     # changes and checks the parts of a model
cpp/core/part_measures.h, .cpp       # measures areas, lengths, volumes, and distances
cpp/core/label_points.h, .cpp        # finds the points of an item that a label can show
cpp/core/display_data.h, .cpp        # triangles, lines, and colors for a viewer without OCCT
cpp/core/packed_rows.h, .cpp         # writes these numbers in a form that compresses well
cpp/core/model_items.h, .cpp         # the parts, faces, edges, and other items that Python sees
cpp/core/shape_geometry.h, .cpp      # reads outlines, surfaces, and curves for Python
cpp/core/triangles.h, .cpp           # creates the triangles that the viewer displays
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
