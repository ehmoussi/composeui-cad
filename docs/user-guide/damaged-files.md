# Damaged files

Open CASCADE Technology (OCCT), the CAD library behind the package, can convert some shapes of a
damaged file and fail on others. `read_step` then gives an incomplete model. Here, the top face of
the base is missing:

![The model without the top face of its base: the inside of the base is visible](../images/missing-face.png)

**The 3D view shows such a model without a warning.** Check it in your program:

```python
import composeui_cad as cad

model = cad.read_step("examples/shaft_support.step")
print(model.missing_shapes)
print(model.undefined_references)
```

This file is complete:

```text
{}
0
```

## What can be missing

`missing_shapes` counts the missing shapes by type, for example `{"face": 2, "solid": 1}`:

| Type | What the model has |
| --- | --- |
| `"solid"` | The whole solid is missing |
| `"surface"` | A whole group of faces, which belongs to no solid, is missing |
| `"face"` | The face is missing, which leaves a hole |
| `"edge"` | The edge is missing. The faces that use it stay, but their shape can be wrong |
| `"boundary"` | The face stays, but its outline, or the one of a hole in it, is missing or incomplete in the file. Its shape can be wrong, for example much too large |

- A type without a missing shape has no key: use `missing_shapes.get("face", 0)`.
- A missing `"edge"` can make a face wrong even without a `"boundary"` entry.
- `undefined_references` counts the references to something that the file does not define. If it is
  not 0, the file is damaged, for example by a manual change. The model can still be
  complete, because the reference can belong to data that `read_step` does not use.
- An empty `missing_shapes` does not prove that the model is correct. `read_step` does not check the
  coordinates, the geometry given as triangles, or an outline that the file defines but OCCT cannot
  convert.
- If a damaged file loses its names or its colors, the shapes stay. If it loses its parts, one part
  without a name has all the faces.

## Files that crash OCCT

OCCT crashes on some damaged files. On Linux, `read_step` lets OCCT turn an invalid memory access
during the conversion into missing shapes. If nothing is left to display, it raises `ValueError`.
This protection has limits:

- A crash while OCCT reads the names or the colors loses only these.
- The memory that OCCT used for the lost shapes is not released.
- It does not cover a crash while OCCT parses the file, fuses, splits, checks, or writes parts, a
  crash in the viewer, or another type of crash. These still end the process.
- OCCT can also crash while it creates the triangles of a face. `read_step` then keeps the face, but
  the viewer can display it incompletely, and `missing_shapes` does not count it.
- It is not checked on macOS. Windows has no protection.

To keep a server alive, read the files that you do not trust [in another
process](threads.md#several-processes).
