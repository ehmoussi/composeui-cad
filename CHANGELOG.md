# Changelog

The changes of each version of ComposeUI CAD that its users see. The API can change in any release
until version 1.0.

## [Unreleased]

### Added

- **Read STEP files** with `read_step`: the parts, their names, assemblies, and colors, and what is
  missing from a damaged file. It works without OpenGL.
- **Windows** works too, with the geometry and the 3D view. The view needs the graphics driver.
- **`Part` and `Face` objects**, which know their model. A face gives its color and its parts.
- **`Assembly` objects**, which give the tree of the assemblies and their parts.
- **Keys to save**: `key` identifies a part, a face, or an assembly in its file. `find_parts`,
  `find_faces`, and `find_assemblies` find it again, also after an operation.
- **Find an item in another model** with the item itself: `find_parts`, `find_faces`, `find_edges`,
  `find_vertices`, and `find_assemblies` also take an object. They give what this exact item became
  after operations, or what it was before them.
- **`Edge`, `Vertex`, and `Loop` objects**: go from a face to its outlines, holes, edges, and
  vertices, and back. Edges and vertices have a key too.
- **Surfaces and curves**: `Face.get_surface` and `Edge.get_curve` give the plane, the radius of a
  cylinder, the center of a circle, and others.
- **Fuse, split, and check parts** with `fuse_parts`, `split_parts`, and `find_invalid_parts`.
  They use several processors.
- **Move and turn parts** with `move_parts` and `rotate_parts`.
- **Cut parts** with other parts, with `cut_parts`.
- **Remove parts** with `remove_parts`.
- **Measure** with `measure_area`, `measure_length`, `measure_volume`, and `measure_distance`, which
  takes parts, faces, edges, and vertices.
- **Write** a model in a STEP or BREP file, with `write_step` and `write_brep`.
- **Show a model in a Qt window** with `QtCadWidget`: rotate, pan, zoom, click a face, an
  edge, or a vertex, and show groups of them in colors. The model stays upright when it turns,
  around its center until the user zooms in.
- **Labels in the 3D view**: `Label` names a part, a face, an edge, a vertex, or a point, and
  `DistanceLabel` draws a measured distance beside the model.
- **Show a model in a ComposeUI app** with `GeometryView`, on Qt and in a browser. The
  browser receives the exact model in a form that compresses well.
- **A documentation site**, with a guide, examples, and the API reference, at
  <https://ehmoussi.github.io/composeui-cad/>.
