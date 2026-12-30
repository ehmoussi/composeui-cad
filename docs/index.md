# ComposeUI CAD: open, show, measure, and change CAD models in Python

ComposeUI CAD reads a STEP file, the format that CAD programs use to exchange models. It gives you
the parts of the model, measures them, fuses or splits them, and shows them in 3D.

![A pulley on a shaft, with two bearings on a base, in the colors of its file](images/shaft-support.png)

It is made for [ComposeUI](https://github.com/ehmoussi/composeui) apps, but **you don't need
ComposeUI to use it.** The geometry works in any Python script, also on a computer without a
display. The 3D view is a Qt widget, for any Qt app.

> **Status:** pre-alpha. It works on Linux and Windows. The API can change in any release: see
> [the changelog](../CHANGELOG.md).

## What you can do today

- [Read a STEP file](user-guide/read.md): its parts, with their names, assemblies, and colors.
- [Go through its faces, edges, and vertices](user-guide/faces-and-edges.md): find the holes, the
  planes, or the radius of a cylinder.
- [Measure](user-guide/measures.md) areas, lengths, volumes, and distances.
- [Fuse, split, and check parts](user-guide/operations.md).
- [Write a file](user-guide/write.md), in STEP or BREP.
- [Show a model in a Qt window](user-guide/qt-widget.md), and know which face, edge,
  or vertex the user clicks.
- [Show a model in a ComposeUI app](user-guide/composeui-view.md).

## Find your way

- [Getting started](getting-started.md) installs the package and reads a first model.
- The [user guide](user-guide.md) explains each feature.
- The [examples](examples-guide.md) are two small apps to try and to copy.
- The [API reference](api/index.md) describes the public classes and functions.
- The [technical guide](technical-guide.md) is for those who work on ComposeUI CAD.
- The [roadmap](../ROADMAP.md) says what comes next.

```{toctree}
:hidden:

getting-started
user-guide
examples-guide
api/index
technical-guide
```
