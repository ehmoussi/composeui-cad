# Faces, edges, and vertices

A face is limited by edges, and an edge ends at vertices. Here, `cad_model` comes from
[`read_step`](read.md):

```python
part = cad_model.parts[0]
face = part.faces[0]
for edge in face.list_edges():
    points = [vertex.get_point() for vertex in edge.list_vertices()]
    print(edge.get_curve(), "between", points)
```

You can go from each object to its neighbors:

| From | To |
| --- | --- |
| `CadModel`, `Part` | `list_edges()`, `list_vertices()` |
| `Face` | `list_parts()`, `list_loops()`, `list_edges()`, `list_vertices()` |
| `Loop` | `face`, `list_edges()` |
| `Edge` | `list_parts()`, `list_faces()`, `list_vertices()` |
| `Vertex` | `list_parts()`, `list_edges()` |

- An edge that two faces share is one `Edge`, which each list has once.
- A closed edge, such as a circle, has one vertex.
- An edge is not always between two faces: the side of a full cylinder has a line where it closes,
  with this side on both sides.
- OCCT adds an edge without a length at the pole of a sphere or at the point of a cone. These lists
  omit it.
- A wire that is in no part has edges and vertices in `cad_model.list_edges()` and
  `cad_model.list_vertices()`. Their `list_parts()` is empty.

`cad_model` finds its edges and vertices on the first use, and keeps them. A program that never uses
them does not pay for it, except in `cad.fuse_parts` and `cad.split_parts`. A widget also uses them
when the user can click edges or vertices, or when a group has some.

## Outlines and holes

`face.list_loops()` gives the outlines of a face, as `Loop` objects. The first one is the outer one,
and each other one goes around a hole. `loop.list_edges()` gives its edges in order:

```python
for loop in face.list_loops()[1:]:
    print("A hole with a perimeter of", cad.measure_length(loop.list_edges()), "mm")
```

`is_outer` tells them apart. For a face that goes all around, such as the side of a tube, a file can
give one outline at each end. One of them is then the outer one. A `Loop` has no key: save the one
of its face.

## Surfaces and curves

`face.get_surface()` gives the surface that the face is on, and `edge.get_curve()` the curve that
the edge is on. This finds the faces on a cylinder with a radius of 4 mm, such as round holes,
shafts, and fillets along a straight edge:

```python
import math

round_faces = []
for face in cad_model.faces:
    surface = face.get_surface()
    if isinstance(surface, cad.Cylinder) and math.isclose(surface.radius, 4, abs_tol=1e-6):
        round_faces.append(face)
```

- A surface is a `Plane`, `Cylinder`, `Cone`, `Sphere`, `Torus`, or `OtherSurface`.
- A curve is a `Line`, `Circle`, `Ellipse`, or `OtherCurve`.
- `OtherSurface` and `OtherCurve` only have a `kind`, such as `"bspline"` for a free-form shape.
  Some programs write a plane or a cylinder in this way: it is then not recognized.
- The points and directions are the ones in the model, after the moves of the assemblies. Lengths
  are in millimeters, and angles in radians.
- The surface and the curve have no limits: the `origin` of a plane can be outside its face, and a
  `Circle` can be the one of a short arc.
- The `normal` of a `Plane` points out of the solid. For a face that several parts share, it points
  out of the first one.

These values are dataclasses that do not change. They do not keep the model in memory, so you can
store them, compare them, or put them in a `set`.

## Find an edge again

`edge.key` and `vertex.key` are texts to save, as the
[keys of the parts and faces](read.md#keys-that-you-can-save). `find_edges` and `find_vertices` find
the object in a model of the same file, also after `cad.fuse_parts` or `cad.split_parts`:

```python
saved = cad_model.parts[0].list_edges()[0].key
split = cad.split_parts(cad_model)
pieces = split.find_edges(saved)  # several if the operation cut the edge
```

- An operation creates an edge where two faces cross. This edge is not in the file, so its `key` is
  `None`. The same is true for a new vertex.
- The key contains the one of a face, and the rank of the edge in it. For a wire that is in no face,
  it is only a rank among such edges. Another version of `composeui-cad` could use another version
  of OCCT, which could give another rank. This is not checked. For a face, the key uses only numbers
  of the file in most cases.
