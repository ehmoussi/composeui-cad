# First STEP viewer library

Goal: make `composeui-cad` a library that provides Qt and web CAD widgets for
[ComposeUI](https://github.com/ehmoussi/composeui/) to use in a `CADView`. The first version
displays one STEP file, supports view manipulation, and selects the whole object on both
backends.

`composeui-cad` owns STEP loading, the backend widgets, and their CAD behavior. ComposeUI
defines `CADView` and connects its state and events to those widgets through its renderers.
The integration must not make ComposeUI's core depend on a particular backend. These steps
describe the target; some groundwork already exists, but the complete integration does not.

1. **Define the library and integration contract**
   - Inspect ComposeUI's Qt and web renderer and widget extension patterns. Define how each
     renderer creates, updates, and disposes of its `composeui-cad` widget.
   - Define a backend-independent contract for loading a model, fitting the view, reading
     selection, and reporting selection changes and errors. Agree on ownership, lifecycle,
     and stable object identity between the library and `CADView`.
   - Keep Qt and web dependencies optional and isolated so that using one backend does not
     require installing or importing the other.

2. **Prepare OCCT and load a STEP file**
   - Install OCCT locally with `make install-occt`; check its system prerequisites if the build
     fails. Verify that the package builds, links, and imports with its OCCT dependencies.
   - Expose a native operation that reads a STEP file into an OCCT shape and reports missing,
     invalid, or unreadable files as useful Python errors.
   - Keep the Python API and type stub consistent, and test loading with STEP fixtures and
     representative failure cases.

3. **Provide the Qt widget**
   - Build on the existing Qt widget and native OCCT viewer. Display the loaded shape as one
     object and handle resizing, redraws, and cleanup.
   - Support mouse rotation, panning, zooming, and fit-all. Verify that fit-all frames the model
     after loading and resizing.
   - Verify the widget on its supported platform and document the Qt and display requirements.

4. **Provide the web widget**
   - Investigate how ComposeUI's web renderer hosts interactive widgets and choose a rendering
     and communication approach. Define where STEP loading, rendering, and picking run, and
     how model data and events move between Python and the browser.
   - Implement a web widget that displays the same loaded model and supports rotation, panning,
     zooming, fit-all, resizing, and cleanup.
   - Define session isolation, resource ownership, error handling, and browser requirements.
     Verify the widget in a browser; do not assume that the Qt native window can be reused.

5. **Support whole-object selection on both backends**
   - Enable picking and visually indicate the selected object. Expose the current selection
     and notify Python when it changes through the shared contract.
   - Keep the object's identity stable while it is displayed and invalidate it when removed or
     the widget closes. Define and test the corresponding selection-change behavior.
   - Verify selection, deselection, and repeated selection on Qt and web. Leave face and edge
     selection for later.

6. **Integrate with ComposeUI**
   - Define `CADView` in ComposeUI and connect its Qt and web renderers to the corresponding
     library widgets, including state updates, actions, selection events, and teardown.
   - Define the behavior when the CAD library or a requested backend is unavailable. Keep
     ComposeUI integration work distinct from the backend widgets owned by `composeui-cad`.
   - Add a minimal ComposeUI example that opens a STEP file and works with both backends.

7. **Make the first version usable**
   - Add focused library tests for loading, object identity, selection, lifecycle, and backend
     behavior, plus ComposeUI integration tests where practical. Include manual interaction
     checks for both backends.
   - Document installation, optional dependencies, platform and browser requirements, how to
     open a STEP file, and how to use `CADView`.
   - Build and test the intended distributions, including native OCCT dependencies and any web
     assets, and verify installation and operation outside the source tree.

Later work can add subshape selection, multiple objects, and geometry-library interoperability.
