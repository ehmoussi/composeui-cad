<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/ehmoussi/composeui-cad/main/docs/_static/composeui-cad-logo-dark.svg">
    <img alt="ComposeUI CAD" src="https://raw.githubusercontent.com/ehmoussi/composeui-cad/main/docs/_static/composeui-cad-logo-light.svg" width="452" height="64">
  </picture>
</h1>

**Open a CAD model in Python. Show it, measure it, and change its parts.**

You have a STEP file, and you want its volumes, its colors, or a 3D view in your own app. ComposeUI
CAD does this in a few lines. You don't need a CAD program, and you don't need to learn the CAD
library behind it.

> **Status:** pre-alpha. It works on Linux and Windows. The API can change in any release. The next
> steps are on [the roadmap][roadmap].

The same app runs in two places:

| A desktop window (Qt) | A browser |
| --- | --- |
| ![The example app in a Qt window: the list of files, the model in 3D, and the tree of its parts](https://raw.githubusercontent.com/ehmoussi/composeui-cad/main/docs/images/composeui-app.png) | ![The same app in a browser](https://raw.githubusercontent.com/ehmoussi/composeui-cad/main/docs/images/composeui-app-web.png) |
| For an app on your own computer | For your team: the server needs no display |

*The [example app][examples]. It shows the model, measures the part that you choose, and fuses
parts.*

## What you can do

```python
import composeui_cad as cad

model = cad.read_step("examples/shaft_support.step")

for part in model.parts:
    print(part.name, part.color, cad.measure_volume(part), "mm³")

gap = cad.measure_distance(model.parts[1], model.parts[5])
print("Between the two housings:", gap.value, "mm")

fused = cad.fuse_parts(model, {"left bearing": model.parts[1:5]})
cad.write_step(fused, "fused.step")
```

- **Read** the parts of a STEP file, with their names, assemblies, and colors. If the file is
  damaged, you know which shapes are missing. ([Read a STEP file][read])
- **Look inside a part**: its faces, holes, edges, and vertices, and the radius of each cylinder.
  ([Faces, edges, and vertices][faces])
- **Measure** areas, lengths, volumes, and distances, on the exact surfaces. ([Measure][measure])
- **Fuse** parts that touch, or **split** them where they meet, then **write** a new STEP file.
  ([Change parts][operations])
- **Move**, **turn**, or **remove** parts, or **cut** a part with another one. ([Move and
  turn][movements], [cut][cuts], [remove][removals])
- **Show** the model in a Qt window: turn it, zoom, click a face, an edge, or a vertex, and color
  groups of them. ([Show a model][widget], [react to a click][clicks])
- **Write names and distances** on the model. ([Labels][labels])
- **Build an app** with [ComposeUI](https://github.com/ehmoussi/composeui), a Python framework for
  apps. The 3D view is one line in your page, in a window or in a browser. ([In a ComposeUI
  app][app])

| Find the holes | Measure a distance | Fuse the parts that touch |
| --- | --- | --- |
| ![A plate with its four holes in orange](https://raw.githubusercontent.com/ehmoussi/composeui-cad/main/docs/images/holes.png) | ![A distance of 82 mm between two parts](https://raw.githubusercontent.com/ehmoussi/composeui-cad/main/docs/images/distance.png) | ![Four parts, then a single one](https://raw.githubusercontent.com/ehmoussi/composeui-cad/main/docs/images/fuse.png) |

| Move or turn parts | Cut a part with another one | Split parts where they meet |
| --- | --- | --- |
| ![A bearing above its place, then turned around the shaft](https://raw.githubusercontent.com/ehmoussi/composeui-cad/main/docs/images/move.png) | ![A plate under a pulley, then with a groove](https://raw.githubusercontent.com/ehmoussi/composeui-cad/main/docs/images/cut.png) | ![Two cubes that overlap, then three parts](https://raw.githubusercontent.com/ehmoussi/composeui-cad/main/docs/images/split.png) |

The geometry needs no display: the same code runs in a script on a server.

## Installation

ComposeUI CAD is not on PyPI yet. For now, build it from source on Linux, with Python 3.9 or newer
and [uv](https://docs.astral.sh/uv/). On Ubuntu:

```bash
sudo apt update
sudo apt install git build-essential cmake curl tcl-dev tk-dev libfreetype6-dev \
  libx11-dev libxext-dev libxmu-dev libxi-dev libgl1-mesa-dev libegl-dev libxcb-cursor0
git clone https://github.com/ehmoussi/composeui-cad
cd composeui-cad
make install-occt    # build the CAD library, Open CASCADE Technology: once, and it is long
uv sync --group dev
uv run python -m examples.composeui_app
```

The last command opens the app of the pictures: choose `shaft_support` in its list. To see it in a
browser, start it with the web backend, then open <http://127.0.0.1:8000>:

```bash
uv run python -m examples.composeui_app --backend web
```

[Getting started][start] goes on from there.

## Documentation

The documentation site is at <https://ehmoussi.github.io/composeui-cad/>:

- [Getting started][start]: install, and read a first model.
- [The user guide][guide]: files, measures, operations, and the 3D view.
- [The examples][examples]: a ComposeUI app and a Qt window.
- [The API reference][api]: each public class and function.
- [The technical guide][technical]: the architecture, the build, and the tests.

## License

ComposeUI CAD is under the [MIT license][license], as ComposeUI is. It uses
[Open CASCADE Technology](https://github.com/Open-Cascade-SAS/OCCT), which is under the
[LGPL 2.1 with an exception][licenses].

<!-- whole addresses: PyPI shows this page too, where a path of the repository leads nowhere -->

[start]: https://ehmoussi.github.io/composeui-cad/getting-started.html
[guide]: https://ehmoussi.github.io/composeui-cad/user-guide.html
[read]: https://ehmoussi.github.io/composeui-cad/user-guide/read.html
[faces]: https://ehmoussi.github.io/composeui-cad/user-guide/faces-and-edges.html
[measure]: https://ehmoussi.github.io/composeui-cad/user-guide/measures.html
[operations]: https://ehmoussi.github.io/composeui-cad/user-guide/operations.html
[movements]: https://ehmoussi.github.io/composeui-cad/user-guide/operations.html#move-and-turn-parts
[cuts]: https://ehmoussi.github.io/composeui-cad/user-guide/operations.html#cut-parts-with-other-parts
[removals]: https://ehmoussi.github.io/composeui-cad/user-guide/operations.html#remove-parts
[widget]: https://ehmoussi.github.io/composeui-cad/user-guide/qt-widget.html
[clicks]: https://ehmoussi.github.io/composeui-cad/user-guide/clicks-and-colors.html
[labels]: https://ehmoussi.github.io/composeui-cad/user-guide/labels.html
[app]: https://ehmoussi.github.io/composeui-cad/user-guide/composeui-view.html
[examples]: https://ehmoussi.github.io/composeui-cad/examples-guide.html
[api]: https://ehmoussi.github.io/composeui-cad/api/index.html
[technical]: https://ehmoussi.github.io/composeui-cad/technical-guide.html
[roadmap]: https://github.com/ehmoussi/composeui-cad/blob/main/ROADMAP.md
[license]: https://github.com/ehmoussi/composeui-cad/blob/main/LICENSE
[licenses]: https://github.com/ehmoussi/composeui-cad/tree/main/licenses
