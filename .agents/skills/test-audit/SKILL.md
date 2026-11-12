---
name: test-audit
description: "Use when writing, changing, reviewing, or auditing composeui-cad tests, including Python-to-C++ bindings, packaging, native lifetimes, concurrency, and property-based tests. Focus on independent behavioral evidence and avoid redundant implementation-coupled tests."
---

# Test Audit

The repository currently has no committed test suite. `pyproject.toml` includes pytest,
pytest-cov, and a 100% coverage threshold, but the inherited `make test` target also needs
pytest-xdist and a `tests/` directory. Do not claim that target or a CI workflow works until
verified. See `AGENTS.md` for the current command limitations.

## Authoring gate

Before adding a test, identify:

1. The observable behavior or independent contract it protects.
2. A plausible regression that would make it fail.
3. Why existing tests do not already cover that risk.
4. The right boundary and a way to test it without adding production code only for tests.

Prefer a small parametrized test to near-duplicates. Avoid assertions that repeat the
implementation, expected results produced by the function under test, assertion-free
coverage probes, and mocks that implement the behavior being checked. A refactor that
preserves behavior should not normally break the test.

## Python and native boundaries

- Test user-visible behavior through the installed Python package, not only a private C++
  helper. When a native export is public in its own right, test that contract too.
- Check return values, types, errors, and edge cases using independent expected results.
  Check ownership and lifetime behavior when objects or callbacks cross the binding boundary.
- Keep `src/composeui_cad/_core.pyi` consistent with exports in `src/main.cpp`. Static
  checks complement runtime tests; neither proves the other.
- For build or distribution changes, test an actual build or installation when feasible,
  including import of the installed extension. A source-tree-only test may miss packaging
  or missing native library dependencies.
- For native crashes or deadlocks, run the scenario in a subprocess with a timeout so a
  failure does not bring down or hang the whole suite. When relevant, use available native
  diagnostics or sanitizers and report the platform and configuration.

## Concurrency and properties

Wait for work using joins, events, barriers, or bounded condition waits, not fixed sleeps.
Use the `state-machines` skill to enumerate lifecycle and ordering cases.

Use property-based tests when a pure rule, round trip, or independent implementation gives
a useful oracle. Hypothesis is not currently a project dependency: add it only when needed
and authorized by the task. Choose inputs that reach edge cases, retain known regression
inputs, and do not discard unexpected exceptions. Avoid expensive native setup per input
unless the test needs isolation.

## Auditing existing tests

Read the full test, its production owner, callers, and neighboring tests before proposing
removal. Record the behavior protected, plausible failures, overlapping coverage, and risks.
Keep tests for independent contracts and credible regressions even if they look similar.
Do not delete production code or test support just to reduce line count; verify non-test
callers and preserve unrelated work. For a broad audit, report evidence and get the user's
approval before a large deletion or restructuring.

## Validation

Run focused tests using the established runner when tests exist, for example
`uv run pytest tests/test_example.py -k <case>` after confirming the file exists. For a bug
regression, demonstrate failure before the fix for the intended reason when practical,
without discarding other work. Run relevant broader tests, `uv run ruff check`, and
`git diff --check`; report any missing dependencies or unavailable checks. Coverage is a
signal, not proof of a useful assertion. Do not claim CI, browser, or 100% branch coverage
unless it is configured and actually checked.
