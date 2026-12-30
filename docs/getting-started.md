# Getting started

## Install

ComposeUI CAD is not on PyPI yet: build it from source, on Linux. It needs Python 3.9 or newer and
[uv](https://docs.astral.sh/uv/). The package also works on Windows, but this page does not
describe its build there. On Ubuntu:

```bash
sudo apt update
sudo apt install git build-essential cmake curl tcl-dev tk-dev libfreetype6-dev \
  libx11-dev libxext-dev libxmu-dev libxi-dev libgl1-mesa-dev libegl-dev libxcb-cursor0
git clone https://github.com/ehmoussi/composeui-cad
cd composeui-cad
make install-occt    # build the CAD library, Open CASCADE Technology: once, and it is long
uv sync --group dev
```

[Development](technical-guide/development.md) explains this build and its options.

## Import the package

`import composeui_cad as cad` gives all the public names, such as `cad.read_step`,
`cad.QtCadWidget`, and `cad.GeometryView`. The names that need Qt, OpenGL, or ComposeUI load them on
their first use, and the import does not. If a name needs an extra that is not installed, its first
use raises an `ImportError` that names the extra:

| Extra | Installs | For |
| --- | --- | --- |
| none | nothing more | Read, measure, change, and write models |
| `qt` | QtPy, PySide6 | `QtCadWidget`, in a Qt app |
| `ui` | ComposeUI | Define a `GeometryView`, without Qt |
| `pyside6` | ComposeUI, with PySide6 | Show a `GeometryView` in a ComposeUI app |

The 3D view needs OpenGL. On Windows, the driver of the graphics card must provide it: see
[OpenGL on each system](user-guide/qt-widget.md#opengl-on-each-system).

## Read a first model

The repository has a small assembly, a pulley on a shaft. Save this script as `first_model.py` in
the root of the repository, and run it with `uv run python first_model.py`:

```python
import composeui_cad as cad

model = cad.read_step("examples/shaft_support.step")
for part in model.parts:
    print(part.index, part.name, part.color, len(part.faces), "faces")
```

It prints a line for each of the 11 parts:

```text
0 base plate #5b6470 22 faces
1 housing #2f6fb5 18 faces
2 bushing #d9a441 4 faces
...
```

`index` is the place of the part in `model.parts`. Several parts can have the same name.

## Measure and change it

Add these lines. The lengths are in millimeters:

```python
print("Volume of the base:", round(cad.measure_volume(model.parts[0])), "mm³")
gap = cad.measure_distance(model.parts[1], model.parts[5])
print("Between the two housings:", round(gap.value, 1), "mm")

fused = cad.fuse_parts(model, {"left bearing": model.parts[1:5]})
print(len(model.parts), "parts became", len(fused.parts))
cad.write_step(fused, "fused.step")
```

They print:

```text
Volume of the base: 146704 mm³
Between the two housings: 82.0 mm
11 parts became 8
```

`fused.step` is a STEP file that other CAD programs can open.

## Show it

Run the example app, and choose `shaft_support` in its list. It shows the model in 3D, with the tree
of its parts:

```bash
uv run python -m examples.composeui_app
```

![The example app: the list of files, the model, and the tree of its parts](images/composeui-app.png)

## Go on

- [Show a model in a Qt window](user-guide/qt-widget.md) or [in a ComposeUI
  app](user-guide/composeui-view.md).
- [Read a STEP file](user-guide/read.md) says what to do with a damaged file.
- [Fuse, split, and check parts](user-guide/operations.md) says how to check a result.
