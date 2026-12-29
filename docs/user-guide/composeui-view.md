# Show a model in a ComposeUI app

`GeometryView` is a view for ComposeUI applications. It needs the `pyside6` extra. The
`ui` extra installs ComposeUI without Qt: an application can then define the view, but not show it.
Only the Qt backend shows the view.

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
  When a new model fails, the view becomes empty. Without a context that
  [the viewer can use](qt-widget.md#opengl-on-each-system), each try fails: correct the cause, then
  restart the application.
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
imports the renderer of the view before it creates its first widget. On X11, this import selects EGL
for the whole application, as the import of `composeui_cad.qtcadwidget` does. The renderer loads the
viewer when the view first shows.
