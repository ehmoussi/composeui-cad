# Find faces, holes, and edges

A part is made of faces. A face is limited by edges, and an edge ends at vertices:

![A plate: its top face in blue, the edges around it in orange, and its vertices in red](../images/face-items.png)

```python
import composeui_cad as cad

model = cad.read_step("examples/shaft_support.step")
base = model.parts[0]
print(len(base.faces), "faces")
print(len(base.list_edges()), "edges")
print(len(base.list_vertices()), "vertices")
```

```text
22 faces
52 edges
32 vertices
```

## Find the holes of a part

A round hole is a face on a cylinder. So is a rounded corner, but in this file only the
holes go all around: they end at a whole circle, which is an edge with a single vertex.

```python
def goes_all_around(face):
    return any(len(edge.list_vertices()) == 1 for edge in face.list_edges())


for face in base.faces:
    surface = face.get_surface()
    if isinstance(surface, cad.Cylinder) and goes_all_around(face):
        print("Diameter:", 2 * surface.radius, "mm")
```

```text
Diameter: 9.0 mm
Diameter: 9.0 mm
Diameter: 9.0 mm
Diameter: 9.0 mm
```

![The same plate, with its four round holes in orange](../images/holes.png)

A shaft is also a cylinder that goes all around. This code does not tell it from a hole. It
also misses a hole that the file gives as two half cylinders.

## Know the surface of a face

`face.get_surface()` gives the surface that the face is on:

![The model with each face in the color of its surface: plane, cylinder, cone, or torus](../images/surfaces.png)

| Surface | Some of its values |
| --- | --- |
| `Plane` | `origin`, `normal` |
| `Cylinder` | `origin`, `axis`, `radius` |
| `Cone`, `Sphere`, `Torus` | See [the reference](../api/geometry.md#surfaces-and-curves) |
| `OtherSurface` | `kind`, such as `"bspline"` for a free-form shape |

`edge.get_curve()` does the same for an edge, with a `Line`, `Circle`, `Ellipse`, or `OtherCurve`:

```python
edge = base.faces[0].list_edges()[0]
print(edge.get_curve())
print([vertex.get_point() for vertex in edge.list_vertices()])
```

```text
Line(origin=(-90.0, -25.0, 0.0), direction=(0.0, 0.0, 1.0))
[(-90.0, -25.0, 0.0), (-90.0, -25.0, 10.0)]
```

- Some programs write a plane or a cylinder as a free-form shape. It is then an `OtherSurface`.
- The points and directions are the ones in the whole model, after the moves of the assemblies.
  Lengths are in millimeters, and angles in radians.
- A surface and a curve have no limits. The `origin` of a plane can be outside its face, and a
  `Circle` can be the one of a short arc.
- The `normal` of a `Plane` points out of the solid. For a face that several parts share, it points
  out of the first one.
- These values do not change and do not keep the model in memory. You can store them, compare them,
  or put them in a `set`.

## Follow the outlines of a face

`face.list_loops()` gives the outlines of a face. The first one is the outer one, and each other one
goes around a hole:

![The outer loop of the top face in blue, and the loops of its four holes in orange](../images/loops.png)

```python
top = base.faces[7]  # the top of the base, in this file
outer, *holes = top.list_loops()
print("Outline:", round(cad.measure_length(outer.list_edges()), 1), "mm")
for loop in holes:
    print("Hole:", round(cad.measure_length(loop.list_edges()), 1), "mm around")
```

```text
Outline: 470.3 mm
Hole: 28.3 mm around
Hole: 28.3 mm around
Hole: 28.3 mm around
Hole: 28.3 mm around
```

`loop.list_edges()` gives the edges in order, and `loop.is_outer` tells the loops apart. A face that
goes all around, such as the side of a tube, can have one outline at each end: one of them is then
the outer one.

## Go from one item to its neighbors

| From | To |
| --- | --- |
| `CadModel`, `Part` | `faces`, `list_edges()`, `list_vertices()` |
| `Face` | `list_parts()`, `list_loops()`, `list_edges()`, `list_vertices()` |
| `Loop` | `face`, `list_edges()` |
| `Edge` | `list_parts()`, `list_faces()`, `list_vertices()` |
| `Vertex` | `list_parts()`, `list_edges()` |

For example, this gives the faces that touch the top of the base:

```python
neighbors = {face for edge in top.list_edges() for face in edge.list_faces()} - {top}
print(len(neighbors), "faces touch the top")
```

```text
12 faces touch the top
```

## Good to know

- Two faces that touch share one `Edge`, which each list has once.
- An edge is not always between two faces: the side of a full cylinder has a line where it closes,
  with this side on both sides.
- Parts can share a face, for example after [`cad.split_parts`](operations.md#split-parts). The 3D
  view then uses the first one, for the color and the name.
- At the pole of a sphere or at the point of a cone, OCCT adds an edge without a length. The lists
  omit it.
- A wire that is in no part has edges and vertices in `model.list_edges()` and
  `model.list_vertices()`. Their `list_parts()` is empty.
- The model finds its edges and vertices on the first use, and keeps them. A program that never uses
  them does not pay for it, except in the [operations that change parts](operations.md). A widget
  also uses them when the user can click edges or vertices, or when a group has some.
