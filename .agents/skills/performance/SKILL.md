---
name: performance
description: "Use before writing, changing, or reviewing composeui-cad code whose cost grows with the CAD model or runs at each event: STEP loading, triangulation, display, selection, work per face, edge, or vertex, per frame, mouse move, or wheel step, copies between C++ and Python, the GIL, memory of a model or a viewer, and imports at startup. Also before proposing, reviewing, or testing a speed-up or a memory saving."
---

# Performance

The STEP fixtures in `tests/data/step/` are below 2 MB. Real assemblies can be much larger, and no
current test shows the cost on them. A speed-up also costs code and cases to keep correct. Find
where the time goes first, and keep a change only when a measurement shows a clear gain.

## Ask where the cost comes from

For each piece of code, ask how many times it runs and on how much data.

### Work that grows with the model

- **Know the complexity.** Avoid a search inside a loop over the faces, edges, or vertices. Build
  an index once. OCCT's `TopExp_Explorer` visits a shared subshape again for each parent: use an
  indexed map when each subshape must count once.
- **Keep loops over geometry in C++.** Do not call a binding for each vertex or triangle. Return
  one array or buffer instead of a list of Python objects.
- **Do not copy without a need.** Copying a `TopoDS_Shape` handle is cheap, because it shares its
  geometry. Copying the geometry or its triangulation is not.
- **Triangulation depends on the deflection.** A smaller deflection can create many more triangles.
  State the values that you use when you give a measurement.

### Work at each frame or event

- **Do at each event only what the event changes.** Rotation, panning, and zooming change the
  camera. They must not load, triangulate, or display the shape again.
- **Request a paint with `update()`.** Qt can merge several requests into one paint. Do not redraw
  directly in a mouse callback.
- **Count context changes.** Each viewer operation can make a context current and restore the
  previous one. Group operations that belong to one event.
- **Allocate once.** Avoid an allocation at each frame for a value that changes only on a resize.
- **Give each cache one place that empties it,** and test that a change shows. For a GL resource,
  context destruction also empties the cache: load the `state-machines` skill.

### The GIL and threads

- **Keep the Qt thread free.** Loading a large STEP file on it blocks the window.
- **A Python thread helps only if the native code releases the GIL.** The functions of `_core`
  release it. The viewer operations hold it. Before you release it elsewhere, check that the code
  touches no Python object and that OCCT supports the concurrent use.
- **`_core` creates the triangles,** in `read_step` and at the end of `PartOperation`, on several
  threads of OCCT. The viewer never does: it turns off OCCT's automatic triangulation. Change the
  deflection in `create_triangles`.
- **OpenGL work stays on the thread of its context.** Load the `state-machines` skill before you
  add a thread.

### Memory and startup

- **Count per model and per viewer.** Each viewer has its own OCCT driver and display objects. Check
  that both the model and the viewer are released when their last owner ends.
- **Do no heavy work at import.** `import composeui_cad` loads the `_core` extension and its OCCT
  libraries. It must not import Qt, `_viewer`, or OpenGL.

## Changes that do not pay

- A gain on one step of a longer operation that the user does not notice.
- A special fast path for an input that no caller gives.
- A faster result that differs: check the geometry, the bounds, and the selection.
- A cheap native operation removed on principle. Time it first.

## Compare with main

Run `make measure` after each change that this skill covers. It compares the instructions of the
main operations with those of the commit where the branch starts. Their number varies by about 1%,
much less than a time. Correct each change of more than 3%, or explain it in the pull request. Less
work can also be work that the change forgets.

- Add an operation to `scripts/measured_geometry.py` or `scripts/measured_widget.py` when the change
  adds one that users wait for. `scripts/measured_widget.py` needs a display, so the CI does not run
  it.
- Instructions do not show lost parallelism, waits, or the work of a graphics card. The report does
  not count the release of the models that an operation receives either. For these, use the times
  below.

## Measure

1. Build in Release mode. Do not compare a Debug build with a Release build.
2. Profile before you guess: `python -X importtime` for startup, `cProfile` for Python code, and a
   native profiler such as `perf` for C++ when it is available.
3. Time the whole operation that the user waits for, before and after, with the same output. Use
   the shortest of several runs, and keep the script in a scratch directory.
4. Use a model of a realistic size, and one about four times larger, to see how the cost grows.
   State the number of faces and triangles. Do not commit a large model.
5. `make test` uses software OpenGL. Its frame times say nothing about a graphics card. State the
   renderer (`GL_RENDERER`) with each rendering time.
6. Do not measure while tests or other builds run on the machine.
7. Report the numbers, the size, the OCCT build, and the machine.

## Test

- Do not compare a time with a fixed limit: it fails on a slow machine.
- Test a count that the cost follows, such as the number of triangulations, viewers, or context
  changes.
- When the growth itself is the bug, compare the time at two sizes and leave a wide margin.
- Test that a cache follows its input.
- Put a small gain in the commit's report, not in a test.

## Review

Read each changed function in full, with its callers: they give how many times it runs, and on how
much data. Look for two things:

1. **What became slower or uses more memory.** Give the reason, also when the difference is small.
2. **What can be faster or use less memory,** in the changed code and in what it calls. Look for
   repeated work, copies, data kept too long, and work that OCCT can do on several threads. Before
   you propose threads, check in the source of OCCT what they share.

For each finding, give:

- the file and the line;
- how many times the code runs, and on how much data;
- the change, and the gain that you expect;
- the risk for the result;
- how to measure the gain.

Put the largest gain for a user with a large model first. Say what you measured and what you guess.
Leave out the gains of "Changes that do not pay". A gain outside the approved plan is a proposal:
the user decides, with its measurement.
