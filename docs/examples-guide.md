# Examples

The examples are in the [`examples`](../examples) folder of the repository.
[Set up the repository](technical-guide/development.md#set-up-the-repository) first.

`shaft_support.step` is a small assembly that this project made for its examples: a pulley on a
shaft, two bearings, and a base. You can use it under the license of the project.

## A ComposeUI app

![The example app: an assembly is chosen in the tree, and its area and volume are under the model](images/composeui-app-measure.png)

`composeui_app.py` shows a list of files, the model, and the tree of its parts. It measures the part
that you choose. It can fuse the parts of the same color, split the parts where they meet, and save
the result as a STEP file. [Change parts](user-guide/operations.md) describes these operations and
the others, such as a move or a cut:

```bash
uv run python -m examples.composeui_app
```

The same app runs in a browser:

```bash
uv run python -m examples.composeui_app --backend web
```

Then open <http://127.0.0.1:8000>.

| A desktop window (Qt) | A browser |
| --- | --- |
| ![The example app in a Qt window: the list of files, the model in 3D, and the tree of its parts](images/composeui-app.png) | ![The same app in a browser](images/composeui-app-web.png) |

## A Qt window

`qt_window.py` uses `QtCadWidget` without ComposeUI, and reads the files on a thread. Press Space
for the next model and F to fit it, and click a face to see its number:

```bash
uv run python -m examples.qt_window
```

## More models

To add more models to the list of the ComposeUI app, download ten [sample files from the STEP Tools
site](https://www.steptools.com/docs/stpfiles/), some of them assemblies, and eleven [files with
colors from
NIST](https://www.nist.gov/ctl/smart-connected-systems-division/smart-connected-manufacturing-systems-group/mbe-pmi-0).
The download is about 24 MB. If the app is already open, restart it to see them:

```bash
make download-step-examples
```

The command checks the SHA-256 of each file and writes the missing files to `vendors/step-examples`,
which Git ignores. If it reports a wrong SHA-256 for a file in this directory, delete the file and
run the command again.

The files are not part of this project. NIST allows the use of its files without restrictions. Their
use here does not imply that NIST endorses this project. Some files of the STEP Tools site come from
other organizations. The
[terms of the STEP Tools site](https://www.steptools.com/copyright.html) allow informational,
non-commercial use only, and each copy must include their copyright notice. These terms do not
mention the sample files specifically.
