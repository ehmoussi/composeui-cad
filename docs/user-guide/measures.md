# Measure

These functions measure a model. Here, `cad_model` comes from [`read_step`](read.md), and `part` is
one of its `parts`:

```python
cad.measure_area(cad_model, part.faces)  # in square millimeters
cad.measure_volume(cad_model, 3)  # of the part 3, in cubic millimeters
gap = cad.measure_distance(cad_model, 3, 7)
print(gap.value, "mm, between", *gap.points)
```

- The volume is `None` for a part that is not a closed solid, such as a surface.
- The distance is 0 if the parts touch, overlap, or if one is inside the other. `points` has the
  point of each part where the distance is the smallest.
- OCCT measures the surfaces, not the triangles of the display. The result is approximate for
  free-form surfaces, and it is wrong for a part that `cad.find_invalid_parts` gives. The functions
  raise `RuntimeError` for a face that the file gives only as triangles.
- A distance can take about a second for complex parts, and each function waits for the current read
  or operation. Call them [from another thread](read.md#threads-and-processes) to keep a window
  responsive.