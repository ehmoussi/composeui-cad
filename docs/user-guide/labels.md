# Write names and distances on the model

This program names four parts, and shows the distance between the two housings:

```python
from qtpy.QtWidgets import QApplication

import composeui_cad as cad

app = QApplication([])
widget = cad.QtCadWidget()
model = cad.read_step("examples/shaft_support.step")
widget.set_model(model)

left, right = model.parts[1], model.parts[5]
widget.set_labels(
    [
        cad.Label("Base plate", at=model.parts[0]),
        cad.Label("Housing", at=left),
        cad.Label("Shaft", at=model.parts[9]),
        cad.Label("Pulley", at=model.parts[10]),
        cad.DistanceLabel(cad.measure_distance(left, right), color="#c84b3c"),
    ]
)
widget.resize(900, 600)
widget.show()
app.exec()
```

![The names of four parts, and a line of 82 mm between the two housings](../images/labels.png)

The labels follow the model when the user turns it. The texts do not cover each other while there is
room, and a click on a label goes to the model behind it. The image that `widget.image()` gives has
the labels too.

## Name a part, a face, or a point

`Label` takes a text and what it names: a part, a face, an edge, a vertex, or a point, which is a
tuple of x, y, and z, in millimeters. These lines name an edge and a point.
Add them before `app.exec()`:

```python
edge = model.parts[0].list_edges()[0]
widget.set_labels(
    [
        cad.Label("This edge", at=edge, color="#d97f12"),
        cad.Label("The origin", at=(0, 0, 0)),
    ]
)
```

- The label of a part goes to the largest of its faces that the camera sees. Its line can go to
  another face when the user turns the model.
- A label becomes pale when opaque parts hide what it names. A transparent part hides nothing.
- `color` is the color of the line, as `#rrggbb`. Without it, the line has the color of the text.

## Show a distance

`DistanceLabel` takes what [`measure_distance`](measures.md#measure-a-distance) gives. It draws a
line between two arrows beside the model, and writes the value in millimeters. `text` replaces the
value:

```python
gap = cad.measure_distance(left, right)
widget.set_labels([cad.DistanceLabel(gap, text=f"Gap: {gap.value:.1f} mm")])
```

## In a ComposeUI app

`GeometryView` has the same labels in its `labels` field: see [Write names and distances in a
ComposeUI app](composeui-view.md#write-names-and-distances). They do not show in a browser yet.

## Good to know

- `set_labels` replaces all the labels. `set_labels([])` removes them.
- After `set_model`, set the labels again: the widget ignores those of another model, as it does for
  the groups. A label on a point, or of a distance, stays. The old labels also keep their model in
  memory.
- An item that the view could not draw has no label.
- When there is no more room, a text can cover another one.
