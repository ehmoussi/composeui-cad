# Read a STEP file

`read_step` returns the shapes of a STEP file as one `CadModel`. It raises `ValueError` if the file
cannot be read or if it gives nothing to display.

Open CASCADE Technology (OCCT) is the CAD library behind the package. It can convert some shapes and
fail on others, for example in a damaged file. `read_step` then returns the model without an error,
and `missing_shapes` counts the missing shapes by type:

```python
import composeui_cad as cad

cad_model = cad.read_step("assembly.step")
if cad_model.missing_shapes:
    print("Incomplete model:", cad_model.missing_shapes)  # for example {"face": 2, "solid": 1}
```

- `"solid"`: the model omits the whole solid.
- `"surface"`: the model omits a whole surface, which is a group of faces that belongs to no solid.
- `"face"`: the model omits the face, which leaves a hole.
- `"edge"`: the model omits the edge. It keeps the faces that use it, but their shape can be wrong,
  even without a `"boundary"` entry.
- `"boundary"`: the outline of a face, or of a hole in it, is missing or incomplete in the file. The
  model keeps the face, but its shape can be wrong. For example, the face can be much too large.

A type without a missing shape has no key, so use for example `missing_shapes.get("face", 0)`. The
dictionary is empty when `read_step` finds no loss. This does not prove that the model is correct:
other losses can go unreported. For example, `read_step` does not check coordinates, tessellated
geometry, or an outline that the file defines but OCCT cannot convert.
`QtCadWidget` displays an incomplete model without a warning: check `missing_shapes` in the
application.

`undefined_references` counts the references in the file to an entity that the file does not define.
If it is not 0, the file is damaged, for example by a manual change. The model can still be
complete, because the reference can belong to data that `read_step` does not use.

## Parts, names, and colors

`parts` gives the parts of the model, in the order of the file:

```python
for number, part in enumerate(cad_model.parts):
    print(number, part.path, part.name, part.color, part.faces)
# for example 3 ('as1-ug', 'LB_ASSEM', 'NBA3') nut None (29, 30, 31, 32, 33, 34, 35)
```

- `name` is the name in the file. Names are not unique: a file can give the same one to all its
  parts. Use the number of the part to identify it. A part without a name takes the one of the
  assembly above it, which is then not in `path`. `name` is `None` if none of them has a name.
- `path` gives the names of the assemblies that contain the part, from the whole model. It omits an
  assembly without a name.
- `faces` gives the numbers of its faces. `cad_model.part_of_face(face)` gives the number of the
  part that has a face. Parts can share a face, for example after `cad.split_parts`: this is then
  the number of the first one. The view also uses the first one, for the color and the name.
- `color` is the color that the file gives to most of its faces, as `#rrggbb`, or `None`: many files
  have no color. `face_colors` gives the color of each face that differs, or `None` for a face
  without a color in a part that has one.

A part with several solids gives one for each of them, and one for its faces outside the solids. A
part without a face, such as a wire, is not in `parts`. If a damaged file loses its names or its
colors, the shapes stay. `read_step` does not read the other files that an assembly can name.

## Threads and processes

A large file can take several seconds. `read_step` releases Python's global lock (the GIL), so
another thread can call it. Operations on parts, measurements, and writes do the same. They run one
after the other. Do not fork the process during one of them: the next one in the child process would
wait forever. With `multiprocessing`, use the `spawn` method.

In a program that runs for a long time, such as a server, repeated operations do not keep memory.
There is one exception: OCCT keeps about 100 bytes for each file that has a syntax error.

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
