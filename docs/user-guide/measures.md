# Measure

```python
import composeui_cad as cad

model = cad.read_step("examples/shaft_support.step")
base = model.parts[0]
print("Volume:", round(cad.measure_volume(base)), "mm³")
print("Area:", round(cad.measure_area(base.faces)), "mm²")
print("Edges of the first face:", cad.measure_length(base.faces[0].list_edges()), "mm")
```

```text
Volume: 146704 mm³
Area: 31254 mm²
Edges of the first face: 120.0 mm
```

`measure_area` also takes one face, and `measure_length` one edge. A face or an edge that comes
twice counts once.

## Measure a distance

`measure_distance` gives the shortest distance between two parts, faces, edges, or vertices, and the
two points where it is:

```python
gap = cad.measure_distance(model.parts[1], model.parts[5])
print(gap.value, "mm, between", *gap.points)
```

```text
82.0 mm, between (-41.0, -28.0, 22.0) (41.0, -28.0, 22.0)
```

![The two housings of the model, with a line of 82 mm between them](../images/distance.png)

[`DistanceLabel`](labels.md#show-a-distance) shows this distance in the 3D view, with a line beside
the model.

The distance is 0 if the two touch, overlap, or if one is inside a part. A bolt in its hole is not
inside the part that has the hole.

It is the distance between the faces and edges themselves, not between the whole planes or lines
that they are on. For these, use [the surfaces and
curves](faces-and-edges.md#know-the-surface-of-a-face).

## Good to know

- The volume is `None` for a part that is not a closed solid, such as a surface.
- All that one call measures must be in the same model. Otherwise, the function raises `ValueError`.
- OCCT measures the surfaces and curves, not the triangles of the display. The result is approximate
  for a free-form shape. It is wrong for a part that
  [`cad.find_invalid_parts`](operations.md#check-the-result) gives.
- The functions raise `RuntimeError` for a face that the file gives only as triangles, and for an
  edge that it gives only as segments or that has no end.
- A distance can take about a second for complex parts, and each measure waits for the current read
  or operation. Call them [from another thread](threads.md) to keep a window responsive.
