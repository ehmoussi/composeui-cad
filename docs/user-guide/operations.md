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
    names = [cad_model.find_parts(key)[0].name for key in part.sources]
    print(part.name, "comes from the parts", names)
```

`cad.split_parts(cad_model)` cuts the parts where they meet. Two parts that touch then share the
same face, and the volume where parts overlap becomes a part. `sources` gives the keys of all the
parts that a new part comes from.

- Both return a new model and do not change the first one. The new model has its own parts, faces,
  edges, and vertices: compute your groups again.
- `fuse_parts` and `write_step` raise `ValueError` for a part of another model, or for a part in two
  groups. A widget ignores the faces, edges, and vertices of another model.
- `sources` gives the [keys](read.md#keys-that-you-can-save) of the parts of the file, also after
  several operations. `cad_model.find_parts(key)` gives the part of the first model.
- A saved key finds what its part or face became: `fused.find_parts(key)` gives the part that
  contains it, and `split.find_faces(key)` gives all the pieces of the face. A face that two parts
  share has one `key`, but the keys of both first faces find it. The result is empty if the
  operation removed the face, for example between two fused parts.
- The edges and vertices keep their keys in the same way. One that the operation creates has none:
  see [Find an edge again](faces-and-edges.md#find-an-edge-again).
- A fused part has the name of its group and is in no assembly: its `assembly` is `None` and its
  `path` is empty. If a group has several sets of parts that touch, each set gives a part with this
  name. A split part stays in its assembly, and an overlap is in the one of its first part. The new
  model keeps all the assemblies: `list_all_parts()` is empty for one whose parts are all fused.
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
