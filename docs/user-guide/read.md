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
for part in cad_model.parts:
    print(part.index, part.path, part.name, part.color, len(part.faces))
# for example 3 ('as1-ug', 'LB_ASSEM', 'NBA3') nut None 7
```

- `name` is the name in the file. Names are not unique: a file can give the same one to all its
  parts. A part without a name takes the one of the assembly above it, which is then not in `path`.
  `name` is `None` if none of them has a name.
- `path` gives the names of the assemblies that contain the part, from the whole model. It omits an
  assembly without a name.
- `faces` gives its faces, which are `Face` objects. `cad_model.faces` gives all those of the model.
- `color` is the color that the file gives to most of its faces, as `#rrggbb`, or `None`: many files
  have no color. `Face.color` gives the color of one face.
- `assembly` is the assembly that contains the part, or `None`: see [Assemblies](#assemblies).
- `index` is the place of the part in `cad_model.parts`, from 0. A face has its own `index`, in
  `cad_model.faces`. An operation changes these numbers: save a [key](#keys-that-you-can-save)
  instead.

`face.list_parts()` gives the parts that have a face. Parts can share a face, for example after
`cad.split_parts`. The view then uses the first one, for the color and the name.

Two objects are equal if they are the same item of the same model, such as a part or a face, so a
`set` or a `dict` can hold them. Compare them with `==`, not with `is`: each access can give a new
object. Reading the same file again gives another model, whose items are all different.

`parts`, `faces`, and `assemblies` are sequences, not tuples: they create an object only when you
read it. Each item of a model, and each of these sequences, keeps the model in memory. To release a
model, forget them too.

[Faces, edges, and vertices](faces-and-edges.md) explains what a face gives.

## Assemblies

`cad_model.assemblies` gives the assemblies that no other one contains. This prints them with their
parts:

```python
def print_tree(assembly, indent=""):
    print(indent, assembly.name)
    for part in assembly.parts:
        print(indent, " ", part.name)
    for inner in assembly.assemblies:
        print_tree(inner, indent + "  ")


for assembly in cad_model.assemblies:
    print_tree(assembly)
```

- `parts` and `assemblies` give what is directly in the assembly. `list_all_parts()` gives all the
  parts, also those of the inner assemblies.
- `parent` is the assembly that contains it, or `None`.
- A file can have no assembly, often when it has a single part. Then `cad_model.assemblies` is empty
  and `part.assembly` is `None`.
- A part that is in no assembly is not in this tree.
- Two assemblies can have the same name. They stay two objects, even if the `path` of their parts is
  the same. `cad.write_step` makes one assembly of those with the same path.

## Keys that you can save

A part, a face, and an assembly each have a `key`: a text to save, for example in a project file.
Edges and vertices have one too: see [Find an edge again](faces-and-edges.md#find-an-edge-again). It
finds the object again when you read the same file later:

```python
saved = cad_model.parts[3].faces[0].key  # for example "#5/#1110/#773"
faces = cad.read_step("assembly.step").find_faces(saved)
```

`find_parts`, `find_faces`, and `find_assemblies` return a tuple. It is empty if the model does not
have the object. `find_parts` can give several parts after `cad.split_parts`. `find_faces` can give
several faces after `cad.split_parts` or `cad.fuse_parts`, which both cut faces.

A key comes from the numbers of the entities in the STEP file. Where they are not enough, it adds a
place in the file. It never uses `index`. If a file uses a part several times, each use has its own
key. The text is not a format to read: only compare it and search for it.

A key is valid only for the file that gave it. A CAD program can change all the numbers when it
exports the file again, and so does `cad.write_step`. An old key can then find nothing, or another
object. Save something that identifies the file with the keys, such as its checksum.

## Parts without a solid, or with several

A part with several solids gives one for each of them, and one for its faces outside the solids. A
part without a face, such as a wire, is not in `parts`. If a damaged file loses its names or its
colors, the shapes stay. `read_step` does not read the other files that an assembly can name.

## Threads and processes

A large file can take several seconds. `read_step` releases Python's global lock (the GIL), so
another thread can call it. Operations on parts, measurements, and writes do the same. They run one
after the other. Do not fork the process during one of them: the next one in the child process would
wait forever. With `multiprocessing`, use the `spawn` method.

In a program that runs for a long time, such as a server, repeated operations do not keep memory.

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
