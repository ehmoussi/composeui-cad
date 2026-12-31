---
name: cpp-style
description: "Use before writing, changing, or reviewing C++ code of composeui-cad, in cpp/ or tests/, also for a small change. Apply the C++ Core Guidelines that a linter cannot judge: functions that do one thing, real types, standard algorithms, ownership, data shared between threads, and what belongs in a .h or a .cpp file. Also holds the rules of this package for the lock, the threads, and the crashes of OCCT, for reading a file, and for the edges and vertices of a model."
---

# C++ Style

clang-format and clang-tidy check the layout, many patterns, and the size of a function. This skill
covers what they cannot judge. The numbers in parentheses are rules of the [C++ Core
Guidelines](https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines).

Existing code is not an excuse. Do not copy a pattern that breaks a rule because the file already
has it. Correct it if your change touches it, or report it.

## A function does one thing

- **Name what it does in a few words, without "and" (F.1, F.2).** If you cannot, split it.
- **Move a step out when a comment must announce it,** when a loop contains another task, or when a
  condition selects between two tasks (F.3). `split_solids` cut the parts and also colored each
  piece: `make_piece` now does the second task.
- **Do not split only to satisfy the limit.** If the new function has no clear name, or needs most
  of the variables of the old one, the cut is at the wrong place.
- **Return the result (F.20),** and several results in a `struct` with names (F.21). Do not fill a
  parameter, except a collection that several calls complete.

## Types say what the values mean

- **Use `bool`, an `enum class`, or a small `struct`, not a number or a text with a hidden meaning
  (I.4, Enum.3).** Write a `struct`, not a `std::pair` or a `std::tuple`: clang-tidy refuses
  these types outside `core.cpp` and `viewer.cpp`, which give tuples to Python.
- **Use `std::optional` for a missing value,** not -1 or an empty text.
- **Give a number of an item its type,** such as `FaceNumber` (I.4). For a list by number, use
  `number.index()`, and for the shapes of a model, `ItemShapes`. clang-tidy refuses an `int` named
  `face` or `edge`.
- **Convert at the boundary** a form that OCCT or Python imposes: in the function that calls OCCT,
  or in the binding. The rest of the code uses the real type.
- **Go over the items, not their places (ES.71).** Many conversions of an index show such a loop.

For example, this code stores its results by place:

```cpp
std::vector<char> is_valid(static_cast<std::size_t>(shapes.Extent()));
// In each thread
is_valid.at(static_cast<std::size_t>(index)) = is_valid_shape(shape) ? 1 : 0;
```

`find_invalid_shapes` keeps the shapes that are not valid instead, without a cast:

```cpp
if (!BRepCheck_Analyzer(shape).IsValid() || is_imprecise(shape))
{
  const std::scoped_lock lock(mutex);
  invalid.Add(shape);
}
```

## Say what, not how

- **Use a standard algorithm or container when one has the name of the task (P.3, ES.1):**
  `std::any_of`, `std::find_if`, `std::minmax`, `std::set`. A range `for` is better than an
  algorithm whose lambda does all the work.
- **Search for an existing function before you write one (ES.3).** Two functions that differ by a
  type are one template. Two that differ by a step are one function that calls another.

## Classes and ownership

- **Use a `class` when a rule links its fields, and a `struct` when they are independent (C.2).**
- **A function is a member only if it needs the private fields (C.4).** Make the others free
  functions, also a private `static` one.
- **Do not write a destructor, a copy, or a move if the members do the work (C.20).** `Viewer` needs
  them: it must release its resources in one context.
- **Each resource has an owner that releases it (R.1).** Create an OCCT object with `make_handle`.
- **Take `const T &` to read an object, and `T &` to change it, not its smart pointer (F.7, F.16,
  F.17).** Pass the `Handle` or the `std::shared_ptr` only to keep it, or when OCCT requires it.

## Threads

- **List what the threads share, also inside OCCT (CP.2).** An OCCT object can change when a `const`
  method reads it: the adaptor of a curve has a cache without a lock. Read the source of OCCT before
  you turn on a parallel option. The same results in a test do not prove that it is safe.
- **Share as little as possible (CP.3).** Give each thread whole items. Protect the common result
  with a `std::scoped_lock` (CP.20).

Load the `state-machines` skill for the order of events and the locks of OCCT.

## Rules of the native code

- **`read_step`, operations, and measurements run without the GIL, one at a time.** Their C++ code
  must not use a Python object. They take their common lock after they release the GIL, through
  `run_operation` for an operation: the other order can block every thread.
- **OCCT uses its own threads only through `can_use_threads`.** OCCT waits forever for a thread that
  does not exist, in a process created with `fork` or when the system limits them. Give its result
  to each parallel setting of OCCT.
- **`SegfaultGuard` protects code that holds no OCCT lock.** A crash jumps over C++ destructors, so
  a lock would stay closed. `STEPControl_Reader::ReadFile` holds one and stays outside the guard.
- **`PartReader` never converts a shape again, and never reads another file.** The conversion of the
  shapes stays the one of `STEPControl_Reader`, so the numbers of the faces do not change. Names and
  colors come after it, each protected on its own: a damaged color must not lose the shapes.
- **A model finds its edges and vertices on their first use,** through `CadModel::boundaries()`. Do
  not use it while you read a file. The key of an edge or a vertex is the one of a face and its rank
  there in the file, or only a rank for one that is in no face. An operation follows them with the
  history of OCCT, and never counts the ranks again. One that it creates has no key.

## Headers and sources

- **A `.h` declares, and a `.cpp` contains the code.** This rule of the project is stricter than
  SF.2. Templates, `constexpr` values and functions, and functions of three statements at most,
  without an `if`, a `switch`, a loop, or a `try`, can stay in the header. The check
  `custom-code-in-a-header` of clang-tidy refuses the others. Name each new `.cpp` in
  `CMakeLists.txt`.
- **Compile a template in the `.cpp` of `model` when `model` and an extension both use it and its
  work grows with the model.** Declare each type with `extern template` in the `.h`, as `ItemShapes`
  does. CMake compiles `model` for speed, and nanobind compiles `_core` and `_viewer` for size: the
  linker keeps only one copy, maybe the slow one. Other templates can stay in the header.
- **A `.cpp` includes its own `.h` (SF.5),** first: the compiler then checks that the header works
  alone (SF.11).
- **Hide a function that only one `.cpp` uses in an unnamed namespace (SF.22),** never in a header
  (SF.21).

## Exceptions

OCCT and nanobind impose some patterns: `Handle`, indexes from 1, output parameters, and the macros
of the bindings. Keep them at the call, and do not spread them. `NOLINT` needs the user's agreement.
`make check-cpp` refuses one without the names of the checks or a reason.

## Review

Read each changed function in full, not only its changed lines. For each finding, give:

1. the rule, with its number if it has one;
2. the file and the line;
3. the code that you propose.

Put first what can give a wrong result, then a weak type, then repeated or long code. Report only a
defect that a rule names, never a preference. Say when the current code is the better choice, and
why. Finish with the functions that you read.
