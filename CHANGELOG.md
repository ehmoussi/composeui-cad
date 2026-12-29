# Changelog

The changes of each version of ComposeUI CAD that its users see. The API can change in any release
until version 1.0.

## [Unreleased]

### Added

- **Read STEP files** with `read_step`: the parts, their names, assemblies, and colors, and what is
  missing from a damaged file. It works without OpenGL.
- **The geometry works on Windows** too: read, measure, fuse, split, check, and write. The 3D view
  works on Linux only.
- **Fuse, split, and check parts** with `fuse_parts`, `split_parts`, and `find_invalid_parts`.
- **Measure** with `measure_area`, `measure_volume`, and `measure_distance`.
- **Write** a model in a STEP or BREP file, with `write_step` and `write_brep`.
- **Show a model in a Qt window** with `QtCadWidget`, on Linux: rotate, pan, zoom, click a face, and
  show groups of faces in colors.
- **Show a model in a ComposeUI app** with `GeometryView`, on Qt.
- **A documentation site**, with a guide, examples, and the API reference, at
  <https://ehmoussi.github.io/composeui-cad/>.
