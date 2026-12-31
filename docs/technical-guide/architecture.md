# Architecture

ComposeUI CAD has three layers. Each one works without those below it in this table:

| Layer | Code | Needs |
| --- | --- | --- |
| Geometry | `_core`, in `cpp/core/`, and `composeui_cad` | OCCT |
| Viewer | `_viewer`, in `cpp/viewer/`, and `QtCadWidget` | OCCT, EGL on Linux or WGL on Windows, Qt for the widget |
| App | `composeui_cad.app`, with `GeometryView` | ComposeUI, and Qt to show the view |

`_core` and `_viewer` are C++ extensions made with
[nanobind](https://nanobind.readthedocs.io/). Both use Open CASCADE Technology (OCCT), the CAD
library. Both also contain the code of `cpp/model/`: the model that `_core` creates and `_viewer`
displays.

## The rules between the layers

- **The geometry does not load a display library.** A script on a server can read a file.
- **The native code knows neither Qt nor ComposeUI.** The viewer draws in the current OpenGL
  context. Only `gl_context.h` and `gl_context.cpp`, in `cpp/viewer/`, know EGL and WGL.
- **`import composeui_cad` stays light.** A name that needs Qt, ComposeUI, or OpenGL loads it on its
  first use.
- **An operation gives a new model.** It works on a copy of the shapes, because another thread can
  display the first ones.

## Threads

`read_step`, the operations, and the measures release the GIL, so that a window stays responsive
when a thread calls them. They run one at a time, because some data of OCCT belongs to the whole
process. OCCT itself uses several processors inside one operation. It does not in a process created
with `fork`, nor when the system refuses new threads: it would wait for them forever.

## The files

[`AGENTS.md`](../../AGENTS.md) lists the source files and the detailed rules for a change.
