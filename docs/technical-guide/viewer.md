# The native viewer

`QtCadWidget` uses `composeui_cad.Viewer`, a native viewer that draws in the current OpenGL context.
An app rarely needs it directly. This page explains what it does when an operation fails.

## A failed operation

When replacing a model, the native viewer prepares the new shape before removing the current
shape. If preparation fails and candidate cleanup succeeds, the current shape remains in the
viewer. Cleanup, removal, fitting, and other native operation failures invalidate the viewer and
raise `composeui_cad.viewer.ViewerInvalidError`, a `RuntimeError`. Context restoration failures also
invalidate the viewer, but retain their `ContextRestoreError` type.

The native viewer and its errors are also in the module `composeui_cad.viewer`. Importing it, or
using `cad.Viewer` or one of these errors, loads OpenGL, and EGL on Linux.

`Viewer.is_valid` reports whether operations are allowed. An invalid or closed viewer rejects
display, removal of the model, drawing, picking, and view controls. `Viewer.invalidate()` blocks use
without releasing resources. `Viewer.close()` releases resources and is safe to repeat. It requires
the viewer's owning native context to be current.

## The numbers of the faces, edges, and vertices

In Python, a face is a `Face` object, which knows its model. The native viewer knows only numbers.
`QtCadWidget` gives it the numbers of the faces that belong to the model on the screen. The same
number is another face in another model, so `Viewer.display` takes the groups together with a new
model. Edges and vertices follow the same rule.

A number starts from 0 and has the type of its item, such as `FaceNumber`, in C++ and for the type
checkers of Python. The compiler and the checkers then refuse the number of an edge where the viewer
needs the one of a face.

## Picking

OCCT finds the face under a pixel. The viewer finds the edges and the vertices itself: it projects
their points on the screen, keeps those near the pixel, and takes the nearest one that no face
hides. It looks for a triangle between the eye and the point, among those that it draws. OCCT is
less exact. It compares the depths of edges to within a few pixels, so it can give an edge behind a
thin wall. It also replaces a full cylinder by the exact one, which hides its own drawn edges.

Between two searches, the viewer keeps the list of the edges and vertices, which it shares with the
model, and a box around each face. The first search creates both.

## The previous context

Viewer operations restore the previous native context and surfaces, including an initially
unbound context. If restoration fails, the operation raises
`composeui_cad.viewer.ContextRestoreError`, a `RuntimeError`. If the operation also failed,
the message reports both failures. The operation might already have changed the viewer; the
exception does not guarantee rollback.

## The window on Windows

On Windows, OCCT finds its drawing surface from a window. The viewer gives it the window of the
current context: Qt has a hidden one for each `QOpenGLWidget`. The viewer still draws in the
framebuffer of the widget, as on Linux. OCCT and Qt must use the same `opengl32.dll`.

## The end of a widget

Deleting the widget, directly or through its parent, also attempts to release its viewer
before the native context is destroyed. This cleanup does not require a live Python widget wrapper.
If the widget cannot acquire its context during cleanup, it retains the invalid native viewer.
Retry or close attempts cleanup again before releasing it. Context destruction makes one final
attempt; a recreated Qt context never reuses the old viewer. If the owning context is permanently
unavailable, native resources are deliberately retained until process exit, rather than invoking
OCCT destructors through a dead or unrelated context. This fallback can retain CPU memory and
driver resources; it is not successful cleanup.
