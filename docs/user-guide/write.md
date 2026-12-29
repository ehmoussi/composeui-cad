# Write a file

Here, `cad_model` comes from [`read_step`](read.md), and `fused` and `groups` from [Fuse, split, and
check parts](operations.md):

```python
cad.write_step(fused, "fused.step")
cad.write_step(cad_model, "grouped.step", groups)
cad.write_brep(cad.split_parts(cad_model), "split.brep")
```

`write_step` writes the parts with their names, their colors, and the assemblies of `path`. The
order of the parts can change, and two assemblies with the same path become one. With groups, the
parts of each group are in one assembly with its name, instead of their own assemblies. The lengths
are in millimeters. The file does not have what belongs to no part, such as a wire, nor what
`read_step` does not read, such as dimensions and tolerances. An incomplete model gives no warning:
check `missing_shapes`.

STEP cannot share a face between two parts: each one has its own copy. `write_brep` writes the
format of OCCT, which keeps the shared faces and the wires, but no name and no color.

Both write a temporary file beside the target. An existing file is replaced only when the new one is
complete.
