# When the 3D view stays empty

With Qt, the 3D view needs OpenGL. [In a browser](#in-a-browser), it needs WebGL 2.

If the view cannot start with Qt, `QtCadWidget` emits `initialization_failed`, and
`GeometryView` emits `failed`. On X11 and on Windows, the message says what to check. If Qt
gives no context that the view can use, a retry cannot fix it: correct the cause, then restart the
app.

To see which OpenGL Qt starts, run the app with this environment variable:

```bash
QT_LOGGING_RULES=qt.qpa.gl=true python your_app.py
```

In PowerShell, run `$env:QT_LOGGING_RULES = "qt.qpa.gl=true"` first, then the app.

## On Windows

The view needs the OpenGL of the graphics driver. It cannot use the software OpenGL of Qt, which Qt
chooses on a computer without a driver, or when the environment variable `QT_OPENGL` is `software`.

## On Linux

The view needs an EGL context from Qt. On Wayland, there is nothing to do. On X11, Qt uses GLX by
default, and the package selects EGL for you. This must happen before the app creates its first
OpenGL, Qt Quick, or video widget.

If your app shows such a widget before it uses `cad.QtCadWidget`, write this at the top of a module
that it imports first:

```python
from composeui_cad import QtCadWidget
```

A `GeometryView` in a ComposeUI app does not need it: ComposeUI imports its renderer before it
creates its first widget.

On X11, this import sets the environment variable `QT_XCB_GL_INTEGRATION` to `xcb_egl`, unless it
already has a value. The choice also applies to the other OpenGL widgets of the app, and to the
programs that it starts. With `import composeui_cad as cad`, it happens at the first use of
`cad.QtCadWidget`.

## In a browser

The browser draws the model, so the server needs no OpenGL. If the browser has no WebGL 2, or cannot
load the model, the page shows a message, and `GeometryView` emits `failed`. Use a browser that has
WebGL 2, or turn on its graphics acceleration.

## After an error

`QtCadWidget` keeps the model, the camera, the colors, the groups, and the labels when the viewer
fails.

| Attribute | What happened | What to call |
| --- | --- | --- |
| `initialization_error` | The viewer did not start | `retry_initialization()`, if the cause can change |
| `rendering_error` | A paint, an input, or a change of the colors, the groups, or the camera failed | `retry_rendering()` |
| `viewer_error` | The viewer became invalid | Either one: it creates the viewer again |

`rendering_failed` emits the message of a `rendering_error` or a `viewer_error`.

The retry happens at the next paint. It does not undo the operation that failed. If `clear_model()`
fails, the viewer becomes invalid, and a retry creates it again without a model.

A `GeometryView` tries again when `cad_model` changes.

[The native viewer](../technical-guide/viewer.md) explains what the widget does with a viewer that
fails.
