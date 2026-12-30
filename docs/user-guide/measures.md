# Measure

These functions measure the parts, faces, and edges of a model. Here, `cad_model` comes from
[`read_step`](read.md):

```python
part, other = cad_model.parts[:2]
cad.measure_area(part.faces)  # in square millimeters. It also takes one face
cad.measure_length(part.faces[0].list_edges())  # in millimeters. It also takes one edge
cad.measure_volume(part)  # in cubic millimeters
gap = cad.measure_distance(part, other)
print(gap.value, "mm, between", *gap.points)
```

`cad.measure_distance` takes two shapes, and each one can be a part, a face, an edge, or a vertex:

```python
cad.measure_distance(part.list_vertices()[0], other.faces[0])
```

- All that one call measures must be in the same model. Otherwise, the function raises `ValueError`.
- A face or an edge that comes twice counts once.
- The volume is `None` for a part that is not a closed solid, such as a surface.
- The distance is 0 if the shapes touch, overlap, or if one is inside a part. `points` has the point
  of each shape where the distance is the smallest.
- The distance is the one of the faces and edges, not of the whole planes or lines that they are on.
  For these, use [the surfaces and curves](faces-and-edges.md#surfaces-and-curves).
- OCCT measures the surfaces and curves, not the triangles of the display. The result is approximate
  for free-form shapes, and it is wrong for a part that `cad.find_invalid_parts` gives. The
  functions raise `RuntimeError` for a face that the file gives only as triangles, or an edge that
  it gives only as segments or that has no end.
- A distance can take about a second for complex parts, and each function waits for the current read
  or operation. Call them [from another thread](read.md#threads-and-processes) to keep a window
  responsive.
