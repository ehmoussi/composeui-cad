# Geometry

These names need no display. The [user guide](../user-guide.md) shows how to use them together.

```{eval-rst}
.. currentmodule:: composeui_cad

.. autosummary::
   :nosignatures:

   read_step
   write_step
   write_brep
   CadModel
   Assembly
   Part
   Face
   Loop
   Edge
   Vertex
   Plane
   Cylinder
   Cone
   Sphere
   Torus
   OtherSurface
   Line
   Circle
   Ellipse
   OtherCurve
   measure_area
   measure_length
   measure_volume
   measure_distance
   Distance
   fuse_parts
   split_parts
   move_parts
   rotate_parts
   cut_parts
   remove_parts
   find_invalid_parts
```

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

![Each face of a model in the color of its surface: plane, cylinder, cone, or torus](../images/surfaces.png)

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

## Measures

```{eval-rst}
.. autofunction:: composeui_cad.measure_area
.. autofunction:: composeui_cad.measure_length
.. autofunction:: composeui_cad.measure_volume
.. autofunction:: composeui_cad.measure_distance
.. autoclass:: composeui_cad.Distance
```

## Operations

```{eval-rst}
.. autofunction:: composeui_cad.fuse_parts
.. autofunction:: composeui_cad.split_parts
.. autofunction:: composeui_cad.move_parts
.. autofunction:: composeui_cad.rotate_parts
.. autofunction:: composeui_cad.cut_parts
.. autofunction:: composeui_cad.remove_parts
.. autofunction:: composeui_cad.find_invalid_parts
```
