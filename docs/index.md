# ComposeUI CAD: open, show, measure, and change CAD models in Python

> **Status:** pre-alpha. It works on Linux and Windows. The API can change in any release: see
> [the changelog](../CHANGELOG.md), and [the roadmap](../ROADMAP.md) for what comes next.

![A pulley on a shaft, with two bearings on a base, in the colors of its file](images/shaft-support.png)

Give it a STEP file, the format that CAD programs use to exchange models. You get its parts, their
measures, and a 3D view:

```python
import composeui_cad as cad

model = cad.read_step("examples/shaft_support.step")
for part in model.parts:
    print(part.name, round(cad.measure_volume(part)), "mm³")
```

```text
base plate 146704 mm³
housing 48012 mm³
bushing 4976 mm³
...
```

**[Get started](getting-started.md)**: install the package, and read a first model.

The same [example app](examples-guide.md) runs in two places:

| A desktop window (Qt) | A browser |
| --- | --- |
| ![The example app in a Qt window: the list of files, the model in 3D, and the tree of its parts](images/composeui-app.png) | ![The same app in a browser](images/composeui-app-web.png) |
| For an app on your own computer | For your team: the server needs no display |

## Where do you want to use it?

- **In a script or on a server,** without a display: [read a file](user-guide/read.md),
  [measure](user-guide/measures.md), [change parts](user-guide/operations.md), then [write the
  result](user-guide/write.md).
- **In a Qt app:** [show the model](user-guide/qt-widget.md), [react to
  clicks](user-guide/clicks-and-colors.md), and [write names and distances on
  it](user-guide/labels.md).
- **In a [ComposeUI](https://github.com/ehmoussi/composeui) app:** [add the 3D
  view](user-guide/composeui-view.md) to a page, in a window or in a browser. You don't need
  ComposeUI for the rest.

## See what it does

| | |
| --- | --- |
| [![Holes in orange](images/holes.png)](user-guide/faces-and-edges.md) | [![A distance of 82 mm between two parts](images/distance.png)](user-guide/measures.md) |
| [Find the holes of a part](user-guide/faces-and-edges.md) | [Measure a distance](user-guide/measures.md) |
| [![Four parts become one](images/fuse.png)](user-guide/operations.md#fuse-parts) | [![Two cubes that overlap, then three parts](images/split.png)](user-guide/operations.md#split-parts) |
| [Fuse the parts that touch](user-guide/operations.md#fuse-parts) | [Split parts where they meet](user-guide/operations.md#split-parts) |
| [![A bearing above its place, then turned around the shaft](images/move.png)](user-guide/operations.md#move-and-turn-parts) | [![A plate under a pulley, then with a groove](images/cut.png)](user-guide/operations.md#cut-parts-with-other-parts) |
| [Move and turn parts](user-guide/operations.md#move-and-turn-parts) | [Cut a part with another one](user-guide/operations.md#cut-parts-with-other-parts) |
| [![The names of the parts, and a distance, on the model](images/labels.png)](user-guide/labels.md) | [![An edge in red, with its length](images/clicked-edge.png)](user-guide/clicks-and-colors.md) |
| [Write names and distances on the model](user-guide/labels.md) | [Know what the user clicks](user-guide/clicks-and-colors.md) |
| [![A piece of a face in orange, then the same piece after a half turn](images/found-item.png)](user-guide/keys.md) | [![A saved face, then its five pieces after a split](images/keys.png)](user-guide/keys.md#after-an-operation-with-a-key) |
| [Follow a face through the changes](user-guide/keys.md) | [Find a saved face after a split](user-guide/keys.md#after-an-operation-with-a-key) |

The [examples](examples-guide.md) are two small apps to try and to copy. The [API
reference](api/index.md) describes each class and function. The [technical
guide](technical-guide.md) is for those who work on ComposeUI CAD.

```{toctree}
:hidden:

getting-started
user-guide
examples-guide
api/index
technical-guide
```
