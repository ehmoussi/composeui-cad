# Write a file

`write_step` writes a STEP file that other CAD programs can open, with the names and colors of the
parts and their assemblies:

```python
import composeui_cad as cad

model = cad.read_step("examples/shaft_support.step")
fused = cad.fuse_parts(model, {"left bearing": model.parts[1:5]})
cad.write_step(fused, "fused.step")
print([part.name for part in cad.read_step("fused.step").parts])
```

```text
['base plate', 'housing', 'bushing', 'bolt', 'bolt', 'shaft', 'pulley', 'left bearing']
```

## Put the parts in groups

With groups, the parts of each group are in one assembly with its name, instead of their own
assemblies:

```python
bolts = [part for part in model.parts if part.name == "bolt"]
cad.write_step(model, "grouped.step", {"all the bolts": bolts})
```

## Keep the shared faces

STEP cannot share a face between two parts: each one has its own copy. `write_brep` writes the
format of OCCT, which keeps the shared faces and the wires, but no name and no color:

```python
cad.write_brep(cad.split_parts(model), "split.brep")
```

## Good to know

- The lengths are in millimeters.
- The order of the parts can change, and two assemblies with the same path become one.
- A STEP file does not have what belongs to no part, such as a wire, nor what `read_step` does not
  read, such as dimensions and tolerances.
- An incomplete model gives no warning: check [`missing_shapes`](damaged-files.md).
- An existing file is replaced only when the new one is complete.
- The new file has its own [keys](keys.md#when-a-key-is-valid).
