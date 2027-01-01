# React to a click, and color faces

This program prints the part that the user clicks, and colors it:

```python
from qtpy.QtWidgets import QApplication

import composeui_cad as cad

app = QApplication([])
widget = cad.QtCadWidget()
model = cad.read_step("examples/shaft_support.step")
widget.set_model(model)


def show_part(pick):
    print(pick.part.name, "at", pick.point)
    widget.set_groups([cad.FaceGroup(pick.part.faces, "#d97f12", "#d97f12")])


widget.clicked.connect(show_part)
widget.resize(900, 600)
widget.show()
app.exec()
```

`clicked` gives a `Pick`: the `item` under the mouse, its `part`, and the `point`, in millimeters.
`hovered` gives a `Pick` when the mouse rests on the model, then `None` when it is no longer there.

In a ComposeUI app, `GeometryView` has the same features with other names: see [Show a model in a
ComposeUI app](composeui-view.md#color-groups-of-faces).

## Color groups of faces

A `FaceGroup` has faces, their color, and the one to use on a dark background. The
other faces become gray, and `other_opacity` draws them opaque, which is the default, transparent,
or not at all. Add these lines before `app.exec()`, which waits until the user closes the window:

```python
housing, bushing = model.parts[1:3]
widget.set_groups(
    [
        cad.FaceGroup(housing.faces, "#2f6fb5", "#2f6fb5"),
        cad.FaceGroup(bushing.faces, "#d97f12", "#d97f12"),
    ],
    other_opacity=0.2,
)
```

![A housing and a bushing in colors. The other parts are gray, then transparent, then hidden](../images/other-faces.png)

`widget.set_groups([])` gives the model its own colors again.

## Let the user click edges and vertices

The user clicks only faces by default. This lets them click an edge, and prints its length. Put it
in place of `show_part` and the line that connects it:

```python
widget.set_pickable(faces=True, edges=True)


def show_length(pick):
    if isinstance(pick.item, cad.Edge):
        print(cad.measure_length(pick.item), "mm")
        widget.set_groups([cad.FaceGroup([], "#c84b3c", "#c84b3c", edges=[pick.item])])


widget.clicked.connect(show_length)
```

![An edge of the base in red, with its length: 160 mm](../images/clicked-edge.png)

Add `vertices=True` for the vertices. A click within 5 pixels of a vertex gives the vertex. Else, a
click within 5 pixels of an edge gives the edge.

## What the user cannot click

- An edge or a vertex behind a face, even a transparent one.
- What is only on hidden faces, with `other_opacity=0`.
- An edge where the surface continues smoothly: between the two halves of a cylinder, or where the
  side of a full cylinder closes. The widget draws such an edge only in a group.

An edge or a vertex that a group draws can always be clicked, unless a face is in front of it. The
other edges can be clicked even when the widget does not draw them, for example after
`set_edges(is_shown=False)`.

## Good to know

- After `set_model`, set the groups again: the widget ignores the items of another model. The old
  groups also keep their model in memory.
- An item of several groups has the color of the last one.
- A group draws its edges three times as wide as the others, and its vertices as points. Both sizes
  follow the `width` of `set_edges`.
- While the groups have edges or vertices but no face, the faces keep their own colors, and
  `other_opacity` has no effect.
- `pick.part` is `None` for an edge that is in no part, such as a wire of the file.
- The first search of an edge or a vertex in a large model can block the window for a moment.
