# Show a model in a ComposeUI app

`GeometryView` is a view for [ComposeUI](https://github.com/ehmoussi/composeui) apps, in a Qt window
or in a browser. It needs the `pyside6` extra for Qt, and the `web` extra for a browser:

```python
import composeui as cui

import composeui_cad as cad


@cui.define_view
class AppView(cui.MainView):
    geometry: cad.GeometryView = cui.child(
        cad.GeometryView, title="Shaft support", orientation_axes=True
    )

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.geometry.failed.connect(print)
        self.geometry.cad_model = cad.read_step("examples/shaft_support.step")


cui.run(build_main_view=AppView, default_backend=cui.RendererType.QT)
```

![The view: a bearing in colors on a transparent model, the axes, and the name of the part under the mouse](../images/geometry-view.png)

*The view with two [groups](#color-groups-of-faces), and the mouse on a part.*

The user turns the model with the left button, moves it with the middle button, and zooms with the
wheel. The model stays upright when it turns. In a browser, the arrow keys also turn it, and `+` and
`-` zoom. The save button writes a PNG image, with the title and the labels, on a white background
and at twice the size of the view. With Qt, if this fails, the reason is in the Python log.

> **The view needs a version of ComposeUI after 0.7.0,** which is not released yet. In this
> repository, `uv sync --group dev` installs it from Git. In another project, give the same Git
> source as `[tool.uv.sources]` in `pyproject.toml`.

## Show it in a browser

The same app runs in a browser, without a change. Save the code above in `app.py`, and start it with
the web backend:

```bash
uv run python app.py --backend web
```

Then open <http://127.0.0.1:8000>. `--port` changes the port. To always use a browser, write
`default_backend=cui.RendererType.WEB`.

By default, ComposeUI shows the page as a narrow column in the middle of the window. To give the
model the whole width, add this line to your `MainView`. It changes nothing with Qt:

```python
web = cui.WebPage(width=cui.PageWidth.FULL)
```

The browser receives the triangles of the model and draws them itself, with WebGL 2. The server
needs neither OpenGL nor a display. A move of the camera or a new color does not send the model
again. Each user has an `AppView` of their own, so this example reads the file for each one. To share
a model between users, read it once, outside `AppView`.

- If the browser cannot draw in 3D, or cannot load the model, it shows a message and your
  `description` instead of the model, and `failed` emits the reason.
- The browser receives the whole geometry, as triangles and lines. Do not show a model to a user who
  must not have it, even if `other_faces` hides a part of it.

The next four examples are lines to add at the end of `__attrs_post_init__`, where `self.geometry`
is the view.

## Color groups of faces

`groups` names some faces, edges, or vertices. `shown_groups` gives each of the named groups a
color, and `other_faces` draws the other faces transparent, opaque, or not at all:

```python
housing, bushing = self.geometry.cad_model.parts[1:3]
self.geometry.groups = {"housing": housing.faces, "bushing": bushing.faces}
self.geometry.shown_groups = ["housing", "bushing"]
self.geometry.other_faces = cui.OtherCells.TRANSPARENT
```

With a new model, set `groups` again: the view ignores the items of another model, but `groups`
keeps their model in memory.

## React to a click

`clicked` gives what the user clicked (`item`), its `part`, the `point` in millimeters, and the
`groups` that have it:

```python
self.geometry.clicked.connect(lambda pick: print(pick.part.name, "at", pick.point))
self.geometry.pickable = ["faces", "edges", "vertices"]
```

By default, the user can click only faces. [The same
rules](clicks-and-colors.md#what-the-user-cannot-click) as in the Qt widget apply to edges and
vertices. Enter clicks at the center of the view.

## Write names and distances

`labels` writes texts on the model, each with a line to what it names, and the lines of distances.
A text made with `cui.T` follows the language of the app:

```python
parts = self.geometry.cad_model.parts
self.geometry.labels = [
    cad.Label(cui.T("Base plate"), at=parts[0]),
    cad.DistanceLabel(cad.measure_distance(parts[1], parts[5])),
]
```

[The page about labels](labels.md) gives their rules, which are the same in the Qt widget.

## Choose the side

```python
self.geometry.camera = cui.CameraPreset.FRONT
self.geometry.up = "y"
```

- `camera` is `None` to fit the model, a `CameraPreset`, such as `FRONT`, `TOP`, or `ISO`, a
  `CameraSide` to fit it from another side, or a `MeshCamera`.
- When the user moves the camera, the view stores a `MeshCamera` and emits `camera_changed`. A new
  model does not change it: call `fit_camera()` to show the whole model again.
- `up` is the axis of the model that points up, `"z"` by default. Set it when a model appears on its
  side: the file does not give it. The user also turns the model around this axis. It does not move
  a `CameraSide` or a `MeshCamera`. After the user moved the camera, set `camera` to `None` or to a
  preset to see the model with this axis up at once.

## Give the view the whole window

By default, the view is 400 pixels high, which `height` changes. To fill the column instead, replace
the field of the first example:

```python
@cui.define_view
class AppView(cui.MainView):
    geometry: cad.GeometryView = cui.field(cui.child(cad.GeometryView, can_enlarge=True), fill=True)
```

`can_enlarge` adds a button that gives the view the whole window.

## Read a large file

Read the file in a task, so that the window stays responsive. Its `finished` signal runs on the
thread of the window, where you can set `cad_model`:

```python
import composeui as cui

import composeui_cad as cad


def read_file(job: cui.Job[cad.CadModel], path: str) -> cad.CadModel:
    return cad.read_step(path)


@cui.define_view
class AppView(cui.MainView):
    geometry: cad.GeometryView = cui.child(cad.GeometryView)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.reader = self.build_task(read_file, debounce=0)
        self.reader.finished.connect(self.show_model)
        self.reader.failed.connect(print)
        self.reader.start_latest("examples/shaft_support.step")

    def show_model(self, cad_model: cad.CadModel) -> None:
        self.geometry.cad_model = cad_model


cui.run(build_main_view=AppView, default_backend=cui.RendererType.QT)
```

[`examples/composeui_app.py`](../../examples/composeui_app.py) is a complete app, with the tree of
the parts.

## Good to know

- `failed` emits the reason when the view cannot show the model. The reason is also in the
  Python log. The view is then empty, or shows a message in a browser. It tries
  again when `cad_model` changes. To set the same model again, set `None` first. See [When the 3D
  view stays empty](opengl.md).
- The view shows an incomplete model without a warning: check
  [`missing_shapes`](damaged-files.md) in the app.
- A saved study contains `camera`, `shown_groups`, and `other_faces`. It does not contain
  `cad_model`, `groups`, `labels`, or `up`.
- `hover_texts` changes the text under the mouse. `{"face": "Face {number}"}` keeps only the line of
  a face, and an empty dictionary shows nothing.
- If the view shows the whole model, the model turns around its center of gravity. It keeps this
  center until the user zooms in on a detail, or moves the center out of the view. It then turns
  around the point under the mouse, or around the center of gravity if the mouse is beside the
  model.
- `GeometryView` has the names of `MeshView`, the ComposeUI view for meshes, where both do the same.
  It does not show results, such as fields or deformations: use a `MeshView` for them. Both can be
  on the same page. A `MeshView` needs the `vtk` extra of ComposeUI.
- The `ui` extra installs ComposeUI alone: a program can then define the view, but not show it.

The [API reference](../api/display.md) describes each attribute, such as `edges` or `file_colors`.
