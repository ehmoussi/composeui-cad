# Display

The [user guide](../user-guide.md#show-a-model) shows how to use these names.

```{eval-rst}
.. currentmodule:: composeui_cad

.. autosummary::
   :nosignatures:

   GeometryView
   GeometryPick
   QtCadWidget
   FaceGroup
   Label
   DistanceLabel
   Pick
   Camera
   Viewer
   ViewerInvalidError
   ContextRestoreError
```

## In a ComposeUI app

```{eval-rst}
.. autoclass:: composeui_cad.GeometryView
   :no-inherited-members:
.. autoclass:: composeui_cad.GeometryPick
```

## In a Qt window

```{eval-rst}
.. autoclass:: composeui_cad.QtCadWidget
   :no-inherited-members:
.. autoclass:: composeui_cad.FaceGroup
.. autoclass:: composeui_cad.Label
.. autoclass:: composeui_cad.DistanceLabel
.. autoclass:: composeui_cad.Pick
.. autoclass:: composeui_cad.Camera
.. autodata:: composeui_cad.Vector
```

## The native viewer

An app rarely needs these: see [the native viewer](../technical-guide/viewer.md).

```{eval-rst}
.. autoclass:: composeui_cad.Viewer
.. autoexception:: composeui_cad.ViewerInvalidError
.. autoexception:: composeui_cad.ContextRestoreError
```
