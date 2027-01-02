# User guide

Each page starts with code that you can copy. It runs in the root of the repository, which has the
example file.

## Work with a model

These pages need no display.

| You want to | Page |
| --- | --- |
| List the parts of a file, with their names, colors, and assemblies | [Read a file](user-guide/read.md) |
| Find the holes of a part, or the radius of a cylinder | [Find faces, holes, and edges](user-guide/faces-and-edges.md) |
| Get a volume, an area, a length, or a distance | [Measure](user-guide/measures.md) |
| Fuse, split, move, turn, cut, or remove parts | [Change parts](user-guide/operations.md) |
| Save the result for another CAD program | [Write a file](user-guide/write.md) |
| Find what a face became after a change, or save it for later | [Find an item again](user-guide/keys.md) |

## Show a model

| You want to | Page |
| --- | --- |
| Add a 3D view to a Qt app | [Show a model in a Qt window](user-guide/qt-widget.md) |
| Know what the user clicks, and color it | [React to a click, and color faces](user-guide/clicks-and-colors.md) |
| Write names and distances on the model | [Write names and distances on the model](user-guide/labels.md) |
| Add a 3D view to a ComposeUI app, in a window or in a browser | [Show a model in a ComposeUI app](user-guide/composeui-view.md) |

## When something is special

| You have | Page |
| --- | --- |
| A file that loses shapes | [Damaged files](user-guide/damaged-files.md) |
| A large file, or a server | [Threads and servers](user-guide/threads.md) |
| An empty 3D view | [When the 3D view stays empty](user-guide/opengl.md) |

```{toctree}
:hidden:
:caption: Work with a model

user-guide/read
user-guide/faces-and-edges
user-guide/measures
user-guide/operations
user-guide/write
user-guide/keys
```

```{toctree}
:hidden:
:caption: Show a model

user-guide/qt-widget
user-guide/clicks-and-colors
user-guide/labels
user-guide/composeui-view
```

```{toctree}
:hidden:
:caption: When something is special

user-guide/damaged-files
user-guide/threads
user-guide/opengl
```
