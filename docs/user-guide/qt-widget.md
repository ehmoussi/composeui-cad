# Show a model in a Qt window

`QtCadWidget` is a Qt widget that shows a model. It needs the `qt` extra. It works on Linux, on
Wayland and on X11, and on Windows.

```python
from qtpy.QtWidgets import QApplication

import composeui_cad as cad

app = QApplication([])
widget = cad.QtCadWidget()
widget.set_model(cad.read_step("examples/shaft_support.step"))
widget.clicked.connect(lambda pick: print(pick.item, "at", pick.point))
widget.resize(900, 600)
widget.show()
app.exec()
```

The user rotates the model with the left button, moves it with the middle button, and zooms with the
wheel. A left click without a move clicks a face.

- `set_model` shows a model, and `clear_model` removes it. `fit_all` shows the whole model again.
- `set_groups` draws groups of faces in colors, and the other faces in gray: opaque by default,
  transparent, or not at all (`other_opacity`). It ignores the faces of another model: after
  `set_model`, set the groups again. The groups keep the model of their faces in memory.
- `set_file_colors` draws the model in the colors of its file, or in one color.
- `set_edges` draws the edges of the faces. `set_orientation_axes` shows the x, y, and z axes.
- `set_side` and `set_camera` place the camera. `image` gives the picture as a `QImage`.
- `clicked` and `hovered` give a `Pick`: the face under the mouse (`item`), the `point`, and the
  `part`. For example, `pick.part.faces` gives all the faces of the part that the user clicked.
  `camera_moved` tells that the user moved the camera.

The [API reference](../api/display.md) describes each of them.

## Keep the window responsive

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
`examples/qt_window.py` is a complete example. [Threads and
processes](read.md#threads-and-processes) gives the rules for another thread.

`read_step` also creates the triangles that the viewer displays, so that the first display does less
work on the thread of the window. The display of a large model can still block the window for a
moment.

## OpenGL on each system

**On Windows,** the viewer needs the OpenGL of the graphics driver. It cannot use the software
OpenGL of Qt, which Qt chooses on a computer without a driver, or when the environment variable
`QT_OPENGL` is `software`.

**On Linux,** the viewer needs an EGL context from Qt. On X11, Qt uses GLX by default. Importing
`composeui_cad.qtcadwidget` selects EGL: it sets the environment variable `QT_XCB_GL_INTEGRATION` to
`xcb_egl`, unless the variable already has a value. This choice also applies to the other OpenGL
widgets of the application and to the programs that it starts. It has no effect on Wayland.

Qt reads this variable once, when the application creates its first OpenGL, Qt Quick, or video
widget. Import `composeui_cad.qtcadwidget` before that. An import at the start of the program is
enough.

If Qt provides no context that the viewer can use, `QtCadWidget` emits `initialization_failed` and
keeps the message in `initialization_error`. A retry cannot fix this error: correct the cause, then
restart the application. On X11 and on Windows, the message says what to check. To see which OpenGL
Qt starts, run the application with `QT_LOGGING_RULES=qt.qpa.gl=true`.

With `import composeui_cad as cad`, this import happens at the first use of `cad.QtCadWidget`. If
your application shows another OpenGL widget before it uses `cad.QtCadWidget`, write `from
composeui_cad import QtCadWidget` at the top of a module that it imports first. A `GeometryView` in
a ComposeUI application does not need this.

## Failures and recovery

`QtCadWidget` exposes `viewer_error` when the viewer becomes invalid. It retains the last committed
model, the camera, the colors, and the groups. Call `retry_initialization()` or `retry_rendering()`
to recreate the viewer from that model on the next paint. After a normal paint error,
`retry_rendering()` draws again without recreating the valid viewer. Recovery does not roll back the
failed native operation.

`QtCadWidget.clear_model()` removes the model. If the removal fails, the viewer becomes invalid, and
a retry recreates it without a model.

The [native viewer](../technical-guide/viewer.md) page explains what the widget does with a viewer
that fails.
