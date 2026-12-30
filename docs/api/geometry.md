# Geometry

These names need no display.

## Read and write

```{eval-rst}
.. autofunction:: composeui_cad.read_step
.. autofunction:: composeui_cad.write_step
.. autofunction:: composeui_cad.write_brep
```

## Models and their items

```{eval-rst}
.. autoclass:: composeui_cad.CadModel
.. autoclass:: composeui_cad.Assembly
.. autoclass:: composeui_cad.Part
.. autoclass:: composeui_cad.Face
.. autoclass:: composeui_cad.Loop
.. autoclass:: composeui_cad.Edge
.. autoclass:: composeui_cad.Vertex
```

## Surfaces and curves

`cad.Surface` is the type of any surface, and `cad.Curve` the type of any curve.

```{eval-rst}
.. autoclass:: composeui_cad.Plane
.. autoclass:: composeui_cad.Cylinder
.. autoclass:: composeui_cad.Cone
.. autoclass:: composeui_cad.Sphere
.. autoclass:: composeui_cad.Torus
.. autoclass:: composeui_cad.OtherSurface
.. autoclass:: composeui_cad.Line
.. autoclass:: composeui_cad.Circle
.. autoclass:: composeui_cad.Ellipse
.. autoclass:: composeui_cad.OtherCurve
```

## Measure

```{eval-rst}
.. autofunction:: composeui_cad.measure_area
.. autofunction:: composeui_cad.measure_length
.. autofunction:: composeui_cad.measure_volume
.. autofunction:: composeui_cad.measure_distance
.. autoclass:: composeui_cad.Distance
```

## Change

```{eval-rst}
.. autofunction:: composeui_cad.fuse_parts
.. autofunction:: composeui_cad.split_parts
.. autofunction:: composeui_cad.find_invalid_parts
```
