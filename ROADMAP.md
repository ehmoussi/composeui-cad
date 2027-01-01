# Roadmap

What comes next, in no fixed order. Open an
[issue](https://github.com/ehmoussi/composeui-cad/issues) if you need one of these, or something
else.

## Before the first release on PyPI

- **ComposeUI 0.8.** `GeometryView` uses a part of ComposeUI that no release has yet. Until 0.8, the
  project uses the `main` branch of ComposeUI (`[tool.uv.sources]` in `pyproject.toml`). When 0.8 is
  out, remove this source and set `composeui>=0.8,<0.9` in the extras and in the `dev` group.

## Planned

- **The web:** `GeometryView` in a ComposeUI app that runs in a browser.
- **Interaction:** access to the mouse events and to temporary drawings, so that an app can build
  its own tools.
- **Labels in the 3D view:** a text with a line to a part, a face, or a point, and the line of a
  measured distance, as in the images of the documentation. Today, only the script that makes these
  images draws them.
- **Transformations:** more operations on existing parts, such as move and cut.

## Not planned for now

This can change if apps need them:

- the design of new geometry, such as sketches, extrusions, and fillets;
- meshes for simulation;
- direct access to the classes of Open CASCADE Technology;
- macOS.
