# Fuse, split, and check parts

`cad.fuse_parts` makes one part of the parts of a group that touch each other. A group is a name and
its parts. For example, this fuses the parts that have the same color. `cad_model` comes from
[`read_step`](read.md):

```python
from collections import defaultdict

groups = defaultdict(list)
for part in cad_model.parts:
    groups[part.color or "no color"].append(part)
fused = cad.fuse_parts(cad_model, groups)
for part in fused.parts:
    print(part.name, "comes from the parts", part.sources)
```

`cad.split_parts(cad_model)` cuts the parts where they meet. Two parts that touch then share the
same face, and the volume where parts overlap becomes a part. `sources` gives all the parts that a
new part comes from.

- Both return a new model and do not change the first one. The new model has its own parts and
  faces: compute your groups again.
- `fuse_parts` and `write_step` raise `ValueError` for a part of another model, or for a part in two
  groups. A widget ignores the faces of another model.
- `sources` gives numbers: `cad_model.parts[number]` is a part of the first model.
- A fused part has the name of its group and is in no assembly: its `path` is empty. If a group has
  several sets of parts that touch, each set gives a part with this name.
- Parts touch if they share a surface or overlap. A common edge or point is not enough, nor is a gap
  larger than the tolerance of the shapes.
- A part that is not one solid, such as a surface, does not change. What belongs to no part, such as
  a wire, is not in the new model. The new model keeps `missing_shapes` and `undefined_references`.
- OCCT can fail on shapes that are not precise. The functions then raise `RuntimeError`.
- OCCT can also give a wrong shape without an error. `cad.find_invalid_parts(model)` gives the parts
  whose shape breaks its rules, or whose tolerance is above 1 % of their size. The tolerance is the
  largest gap that OCCT accepts between the edges and the surfaces. Call it on the result of each
  operation.
- `cad.fuse_parts` raises `RuntimeError` if OCCT gives a fused part such a tolerance, and the parts
  of its group do not explain it.
- A large assembly can take several seconds. OCCT uses several processors, and the functions release
  the GIL: see [Threads and processes](read.md#threads-and-processes).
