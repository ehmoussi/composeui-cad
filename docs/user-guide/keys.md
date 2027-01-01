# Find an item again

An [operation](operations.md) gives a new model, with new parts, faces, and edges. Your app still
has the face that the user chose in the previous model. Give this face to `find_faces` of the new
model, and get what it became:

```python
import math

import composeui_cad as cad

model = cad.read_step("examples/shaft_support.step")
top = model.parts[0].faces[7]  # the top of the base plate

split = cad.split_parts(model)
pieces = split.find_faces(top)
print(len(pieces), "pieces")
```

```text
5 pieces
```

`split_parts` cuts the parts where they meet, so the top of the plate is now in five pieces.

The user then chooses one of these pieces, and the app turns the parts. The piece finds only itself,
not the four others:

```python
chosen = pieces[0]
turned = cad.rotate_parts(
    split, split.parts, origin=(0, 0, 0), axis=(0, 0, 1), angle=math.radians(180)
)
found = turned.find_faces(chosen)
print(len(found), "face")
```

```text
1 face
```

![A piece of the top of the plate in orange, then the same piece after a half turn](../images/found-item.png)

The search also goes back, to find the face that was there before the split:

```python
(whole,) = model.find_faces(chosen)
print(whole == top)
```

```text
True
```

The result is a tuple, which is empty if the model does not have the item. Each type of item has its
method. It also takes a key, a text that you can save: see [Save an item, and find it
later](#save-an-item-and-find-it-later).

| To find | With the item | With its key |
| --- | --- | --- |
| Parts | `model.find_parts(part)` | `model.find_parts(key)` |
| Faces | `model.find_faces(face)` | `model.find_faces(key)` |
| Edges | `model.find_edges(edge)` | `model.find_edges(key)` |
| Vertices | `model.find_vertices(vertex)` | `model.find_vertices(key)` |
| Assemblies | `model.find_assemblies(assembly)` | `model.find_assemblies(key)` |

When you search with the item:

- A face that two parts share finds the faces of both in a model before the split.
- The search also works for an edge or a vertex that an operation created, which has no key. The
  result is empty in the models before this operation.
- One of the two models must come from the other, by one or several operations. Otherwise, the
  search raises a `ValueError`. This is the case for two results of the same model, and after you
  read the file again: then use the key.
- You do not need to keep the models between the two. An object keeps its own model in memory; a key
  does not.

## Save an item, and find it later

An object is lost when the program stops. To save what the user chose, such as a face with a load,
save its `key`, which is a text. Do not save its `index`, as an operation changes it:

```python
saved = top.key
print(saved)
```

```text
#5/#1492/#782
```

Later, read the same file, and search for the key:

```python
again = cad.read_step("examples/shaft_support.step")
faces = again.find_faces(saved)
print(len(faces), "face of the", faces[0].list_parts()[0].name)
```

```text
1 face of the base plate
```

A `Loop` has no key: save the one of its face.

## After an operation, with a key

An operation keeps the keys. If it cuts a part, a face, or an edge, the key finds all its pieces.
It cannot tell them from each other:

```python
print(len(split.find_faces(saved)), "pieces")
print(len(turned.find_faces(chosen.key)), "pieces after the half turn")
```

```text
5 pieces
5 pieces after the half turn
```

![The saved face, then its five pieces after a split, each one in a color](../images/keys.png)

- After `move_parts` or `rotate_parts`, a key finds the item at its new place.
- After `fuse_parts`, the key of a part finds the part that contains it.
- The result is empty if the operation removed the item, for example a face between two fused
  parts, or a part that `remove_parts` took out.
- A face that two parts share has one `key`, but the keys of both first faces find it.
- After `cut_parts`, the key of a face, an edge, or a vertex of a tool also finds what it made in the
  cut parts.
- An operation creates an edge where two faces cross. This edge is not in the file, so its `key` is
  `None`. The same is true for a new vertex.

## When a key is valid

**A key is valid only for the file that gave it.** A CAD program can change all the numbers when it
exports the file again, and so does `cad.write_step`. An old key can then find nothing, or another
item. Save something that identifies the file with the keys, such as its checksum.

- A key comes from the numbers of the entities in the STEP file. Where they are not enough, it adds
  a place in the file. If a file uses a part several times, each use has its own key.
- Only compare a key and search for it. Do not read its text.
- The key of an edge or a vertex has the key of a face and a rank in it. For a wire that is in no
  face, it is only a rank among such edges. Another version of `composeui-cad` could use another
  version of OCCT, which could give another rank. This is not checked. For a face, the key uses only
  numbers of the file in most cases.
