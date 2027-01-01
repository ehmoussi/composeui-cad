# Show a model in a Qt window

`QtCadWidget` is a Qt widget that shows a model. It needs the `qt` extra:

```python
from qtpy.QtWidgets import QApplication

import composeui_cad as cad

app = QApplication([])
widget = cad.QtCadWidget()
widget.set_model(cad.read_step("examples/shaft_support.step"))
widget.resize(900, 600)
widget.show()
app.exec()
```

![The model of the example file, in the colors of the file](../images/shaft-support.png)

| The user | To |
| --- | --- |
| Drags with the left button | Turn the model |
| Drags with the middle button | Move it |
| Turns the wheel | Zoom |
| Clicks | [Choose a face, an edge, or a vertex](clicks-and-colors.md) |

The model stays upright. A drag to the side turns it around its vertical axis. A drag up or down
moves the camera, which stops directly below or above the model. The z axis is the vertical one,
unless you [choose another](#choose-the-side). If the model leans, the first drag straightens it.

The widget works on Linux, on Wayland and on X11, and on Windows. If it stays empty, see [When the
3D view stays empty](opengl.md).

The next examples are lines to add before `app.exec()`, which waits until the user closes the
window.

## Choose the side

![The model from the front, from the top, and from a corner](../images/sides.png)

`set_side` takes the direction from the model to the camera, and the one that points up on the
screen:

```python
widget.set_side((0, -1, 0), (0, 0, 1))  # the front
widget.set_side((0, 0, 1), (0, 1, 0))  # the top
widget.set_side((1, -1, 1), (0, 0, 1))  # from a corner
```

- `fit_all()` shows the whole model again, from the current side.
- `set_orientation_axes(is_shown=True)` shows the x, y, and z axes in a corner. A click on an end of
  an axis looks from there.
- If the y axis of your model points up, call `set_side((1, 1, 1), (0, 1, 0))`, and add `up="y"` to
  `set_orientation_axes`. The user then turns the model around y, and a click on an axis puts y up.
  To hide the axes, pass `is_shown=False` with `up="y"`: without `up`, z points up again.
- `set_camera` places the camera exactly. `camera` gives its place, or `None` while the widget fits
  the model. `camera_moved` tells that the user moved it.

## Change what the widget draws

```python
widget.set_edges(is_shown=True, width=2, color="#000000")
widget.set_file_colors(is_shown=False)  # one color for the whole model
```

`image()` gives the picture as a `QImage`, on a white background. Call it while the window is open.
For example, this saves a picture at each click:

```python
widget.clicked.connect(lambda pick: widget.image(scale=2).save("model.png"))
```

`clear_model()` removes the model. [Clicks and colors](clicks-and-colors.md) explains how to color
some faces. The [API reference](../api/display.md) describes each function.

## Keep the window responsive

A large file can take several seconds. Read it in a thread, and give the model to the widget on the
thread of the window. These lines replace the one with `set_model`:

```python
from qtpy.QtCore import QThread, Signal


class Loader(QThread):
    loaded = Signal(object)
    failed = Signal(str)

    def run(self):
        try:
            self.loaded.emit(cad.read_step("examples/shaft_support.step"))
        except ValueError as error:
            self.failed.emit(str(error))


loader = Loader()
loader.loaded.connect(widget.set_model)
loader.failed.connect(print)
loader.start()
```

Keep a reference to the thread, and call `loader.wait()` after `app.exec()`, before the app exits.
[`examples/qt_window.py`](../../examples/qt_window.py) is a complete example, and [Threads and
servers](threads.md) gives the rules.

`read_step` also creates the triangles that the widget displays, so that the first display does less
work. The display of a large model can still block the window for a moment.
