# Read a file and list its parts

`read_step` gives the model of a STEP file. `parts` has its parts, in the order of the file:

```python
import composeui_cad as cad

model = cad.read_step("examples/shaft_support.step")
for part in model.parts[:5]:
    print(part.index, part.name, part.color, len(part.faces), "faces")
```

```text
0 base plate #5b6470 22 faces
1 housing #2f6fb5 18 faces
2 bushing #d9a441 4 faces
3 bolt #9aa5b1 10 faces
4 bolt #9aa5b1 10 faces
```

![A bearing in colors, on a transparent model, with the number and the name of each part](../images/parts.png)

Several parts can have the same name. A name or a color can also be `None`: many files have no
color.

## Go through the assemblies

A STEP file can put its parts in assemblies, and these in other ones:

```python
def print_tree(assembly, indent=""):
    print(indent + assembly.name)
    for part in assembly.parts:
        print(indent + "  -", part.name)
    for inner in assembly.assemblies:
        print_tree(inner, indent + "  ")


for assembly in model.assemblies:
    print_tree(assembly)
```

```text
shaft support
  - base plate
  left bearing
    - housing
    - bushing
    - bolt
    - bolt
  right bearing
...
  rotor
    - shaft
    - pulley
```

![The assemblies of the model, each one in its color: left bearing, right bearing, and rotor](../images/assemblies.png)

`assembly.list_all_parts()` also gives the parts of the inner assemblies. From a part,
`part.assembly` gives its assembly, and `part.path` the names of all those above it:

```python
print(model.parts[1].path)
```

```text
('shaft support', 'left bearing')
```

## Check that the file is complete

A damaged file can lose some shapes. `read_step` then gives the others without an error, so look at
`missing_shapes`:

```python
if model.missing_shapes:
    print("Incomplete model:", model.missing_shapes)  # for example {"face": 1}
```

[Damaged files](damaged-files.md) explains what can be missing. `read_step` raises `ValueError` if
it cannot read the file, or if the file gives nothing to display.

## Good to know

- All lengths are in millimeters: `read_step` converts those of the file.
- `index` is the place of a part in `model.parts`. An operation changes it: to find a part again,
  see [Find an item again](keys.md).
- Compare two parts or two faces with `==`, not with `is`. They are equal if they are the same item
  of the same model. They also work in a `set` or a `dict`. The same file read twice gives two
  models, whose items are all different.
- A part, a face, or `model.parts` itself keeps the whole model in memory. To release a model,
  forget them too.
- A part without a name takes the one of the assembly above it. This assembly is then not in `path`,
  which also omits an assembly without a name.
- `color` is the color of most of the faces of the part. `face.color` gives the one of a face.
- A file can have no assembly, often when it has a single part. `model.assemblies` is then empty,
  and `part.assembly` is `None`. A part outside the assemblies is not in the tree.
- Two assemblies can have the same name and the same path. They stay two objects.
- A part with several solids gives one for each of them, and one for its faces outside the solids. A
  wire has no face, so it is not in `parts`.
- `read_step` does not read the other files that an assembly can name.
