# Find an item again

An app often saves what the user chose, such as a face with a load. The number of a face is not
enough, as an operation changes it. Save its `key`, which is a text:

```python
import composeui_cad as cad

model = cad.read_step("examples/shaft_support.step")
saved = model.parts[0].faces[7].key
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

The result is a tuple, which is empty if the model does not have the item:

| To find | Use |
| --- | --- |
| Parts | `model.find_parts(key)` |
| Faces | `model.find_faces(key)` |
| Edges | `model.find_edges(key)` |
| Vertices | `model.find_vertices(key)` |
| Assemblies | `model.find_assemblies(key)` |

A `Loop` has no key: save the one of its face.

## In the models of one program

Use a key to save a choice, and to find it after you read the file again. While the program runs,
search with the object itself. The same methods take it:

```python
split = cad.split_parts(model)
pieces = split.find_faces(model.parts[0].faces[7])

moved = cad.move_parts(split, split.parts, offset=(0, 0, 20))
print(len(moved.find_faces(pieces[0])), "face after the move")
print(len(moved.find_faces(pieces[0].key)), "faces with its key")
```

```text
1 face after the move
5 faces with its key
```

The object finds only what this exact piece became. The key finds all that comes from the face of
the file, so it cannot tell the pieces from each other.

The search also goes back, for example to find the face that the user chose before the cut:

```python
(whole,) = model.find_faces(pieces[0])
print(whole == model.parts[0].faces[7])
```

```text
True
```

- A face that two parts share finds the faces of both in a model before the split.
- It also works for an edge or a vertex that an operation created, which has no key. The result is
  empty in the models before this operation.
- One of the two models must come from the other, by one or several operations. Otherwise, the
  search raises a `ValueError`. This is the case for two results of the same model, and after you
  read the file again: then use the key.
- You do not need to keep the models between the two. An object keeps its own model in memory; a key
  does not.

## After an operation, with a key

An operation keeps the keys. If it cuts a part, a face, or an edge, the key finds all its pieces:

```python
split = cad.split_parts(model)
print(len(split.find_faces(saved)), "pieces")
```

```text
5 pieces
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
