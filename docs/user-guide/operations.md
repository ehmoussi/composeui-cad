# Change parts

An operation gives a **new model**, and does not change the first one. Its parts, faces, edges, and
vertices are new objects: use them instead of the old ones.

| To | Use |
| --- | --- |
| Make one part of several that touch | [`fuse_parts`](#fuse-parts) |
| Cut all the parts where they meet | [`split_parts`](#split-parts) |
| Move parts, or turn them around an axis | [`move_parts`, `rotate_parts`](#move-and-turn-parts) |
| Remove from a part the volume of another one | [`cut_parts`](#cut-parts-with-other-parts) |
| Take parts out of the model | [`remove_parts`](#remove-parts) |

## Fuse parts

`fuse_parts` makes one part of the parts of a group that touch each other. A group is a name and its
parts:

```python
import composeui_cad as cad

model = cad.read_step("examples/shaft_support.step")
fused = cad.fuse_parts(model, {"left bearing": model.parts[1:5]})
print(len(model.parts), "parts became", len(fused.parts))
print([part.name for part in fused.parts])
```

```text
11 parts became 8
['base plate', 'left bearing', 'housing', 'bushing', 'bolt', 'bolt', 'shaft', 'pulley']
```

![Before: a housing, a bushing, and two bolts. After: a single part](../images/fuse.png)

You can make the groups with a rule. This fuses the parts that touch and have the same color:

```python
from collections import defaultdict

groups = defaultdict(list)
for part in model.parts:
    groups[part.color or "no color"].append(part)
by_color = cad.fuse_parts(model, groups)
```

- Its faces keep their colors. The image uses a single color only to show that it is one part.
- The fused part has the name of its group. If a group has several sets of parts that touch, each
  set gives a part with this name.
- Parts touch if they share a surface or overlap. A common edge or point is not enough, nor is a gap
  larger than the tolerance of the shapes.
- A fused part is in no assembly: its `assembly` is `None` and its `path` is empty. The new model
  keeps all the assemblies: `list_all_parts()` is empty for one whose parts are all fused.
- A part in two groups, or a part of another model, raises `ValueError`.

## Split parts

`split_parts` cuts the parts where they meet. Two parts that touch then share the same face, and the
volume where two parts overlap becomes a part:

```python
blocks = cad.read_step("tests/data/step/blocks.step")
split = cad.split_parts(blocks)
for part in split.parts:
    print(part.name, round(cad.measure_volume(part)), "mm³")
```

```text
base 500 mm³
base 500 mm³
arm 500 mm³
corner 1000 mm³
```

![Two cubes that overlap become three parts: what is left of each cube, and the overlap](../images/split.png)

The third cube of this file touches the others only at an edge, so it does not change. A split part
stays in its assembly, and an overlap is in the one of its first part.

## Move and turn parts

`move_parts` moves parts by a distance along x, y, and z, in millimeters. `rotate_parts` turns them
around an axis, by an angle in radians. A cylinder gives its axis:

```python
import math

bearing = model.parts[1:5]
raised = cad.move_parts(model, bearing, offset=(0, 0, 40))
print("Gap:", round(cad.measure_distance(raised.parts[0], raised.parts[1]).value), "mm")

shaft = model.parts[9].faces[0].get_surface()
turned = cad.rotate_parts(
    model, bearing, origin=shaft.origin, axis=shaft.axis, angle=math.radians(90)
)
```

```text
Gap: 40 mm
```

![Left: the bearing 40 mm above its place. Right: it is turned by 90 degrees around the shaft](../images/move.png)

- The parts keep their shape, name, colors, assembly, and keys.
- The parts turn counterclockwise when the axis points to you.
- For an assembly, give `assembly.list_all_parts()`.
- If a moved part shared a face with a part that stays, each one then has its own.

## Cut parts with other parts

`cut_parts` removes from some parts the volume of other ones, the tools. Here, the pulley goes down
by 15 mm, and makes a groove in the base plate:

```python
pulley = model.parts[10]
low = cad.move_parts(model, [pulley], offset=(0, 0, -15))
cut = cad.cut_parts(low, [low.parts[0]], tools=[low.parts[10]])
for plate in (low.parts[0], cut.parts[0]):
    print(round(cad.measure_volume(plate)), "mm³")
```

```text
146704 mm³
143922 mm³
```

![The pulley goes down into the base plate. After the cut, the plate has a groove](../images/cut.png)

- The tools stay in the model, and do not change. [`remove_parts`](#remove-parts) removes them.
- A part that a tool only touches does not change.
- If the tools cut a part in several pieces, each piece is a part with its name and key. A part that
  is entirely in the tools is not in the new model.
- A new face, such as the side of the groove, has the color of its part, and the
  [key](keys.md#save-an-item-and-find-it-later) of the face of the tool.
- If two cut parts shared a face that a tool crosses, each one then has its own.
- A part or a tool raises `ValueError` if it is not one solid, or if the file gives one of its faces
  only as triangles.

## Remove parts

`remove_parts` gives a model without some parts, for example without the tool of a cut:

```python
rest = cad.remove_parts(cut, [cut.parts[10]])
print(len(cut.parts), "parts became", len(rest.parts))
```

```text
11 parts became 10
```

The assemblies stay, also if they have no part left. `write_step` raises `RuntimeError` for a model
without a part, and leaves the file as it was.

## Check the result

OCCT can give a wrong shape without an error, on shapes that are not precise. Check the result of
each operation:

```python
wrong = cad.find_invalid_parts(fused)
print("Wrong parts:", [part.name for part in wrong])
```

```text
Wrong parts: []
```

`find_invalid_parts` gives the parts whose shape breaks the rules of OCCT, or whose tolerance is
above 1 % of their size. The tolerance is the largest gap that OCCT accepts between the edges and
the surfaces. An empty result does not prove that a shape is the one that you expect.

## Know where a part comes from

`sources` gives the [keys](keys.md#save-an-item-and-find-it-later) of the parts of the file that a
new part comes from, also after several operations:

```python
for part in fused.parts:
    if part.name == "left bearing":
        print([model.find_parts(key)[0].name for key in part.sources])
```

```text
['housing', 'bushing', 'bolt', 'bolt']
```

[Find an item again](keys.md) explains how a face, an edge, or a part gives what it became, or what
it was before.

## Show the result

A 3D view does not follow an operation. Give it the new model, with `widget.set_model` in [a Qt
window](qt-widget.md) or `cad_model` in [a ComposeUI app](composeui-view.md). Then set the groups of
colors and the [labels](labels.md) again, with the parts and faces of the new model. Measure a
distance again too: its label keeps the old points.

`set_model` shows the whole model again, from the same side. To keep the same view, read
`camera = widget.camera` before, and call `widget.set_camera(*camera)` after. `camera` is `None`
while the widget fits the model: there is then nothing to keep. A `GeometryView` keeps the camera
that the user moved.

## Good to know

- `fuse_parts` and `split_parts` do not change a part that is not one solid, such as a surface.
- What belongs to no part, such as a wire, is not in the new model.
- The new model keeps `missing_shapes` and `undefined_references`.
- `fuse_parts`, `split_parts`, and `cut_parts` raise `RuntimeError` when OCCT fails. `fuse_parts`
  also does when OCCT gives a fused part a tolerance above 1 % of its size, and the parts of its
  group do not explain it.
- A large assembly can take several seconds. OCCT uses several processors, and [another
  thread](threads.md) can do the work.
