---
name: state-machines
description: "Use before adding, changing, reviewing, or debugging code in composeui-cad that holds state over time: native or Python object lifetimes, ownership, callbacks, threads, locks, files, cancellation, setup and teardown, or other order-dependent operations."
---

# State Machines

Use this workflow when a result can depend on the order or timing of events. A state machine
can be implicit in a flag, a resource handle, or a callback; it does not need an enum.
Ordinary independent computations do not need a transition table.

## Find and model the states

Inspect the relevant Python and C++ code, callers, and library contracts. Look for:

- Resource acquisition and release; construction, partial initialization, and destruction.
- Python references to native objects, native handles and ownership transfers across nanobind.
- Work that outlives its caller: threads, callbacks, timers, asynchronous work, or cancellation.
- Locks, shared mutable data, retries, replacing files, and cleanup after failure.

Write a small table in your notes or review. Name each meaningful state and each event,
including failures, duplicate calls, late callbacks, and teardown. For each reachable pair,
specify the effect: act, ignore, or reject. Mark an event impossible only when code or a
library contract guarantees it. Merge equivalent states, and list invariants separately.

Example for a future native resource (not an existing API):

| State | Use | Close | Initialization fails |
| --- | --- | --- | --- |
| Initializing | Reject | Define cleanup or synchronization | Release acquired resources |
| Open | Perform operation | Release once | Not applicable |
| Closed | Reject | Ignore or reject consistently | Not applicable |

Adapt the table to the actual API; do not assume this policy is implemented.

## Check ownership and concurrency

- Identify who owns each native and Python object at every point, including exceptions.
  Check nanobind return-value and lifetime policies before exposing references or pointers.
- Do not access a freed resource or let callbacks retain invalid owners. Check teardown and
  interpreter-shutdown behavior when relevant.
- Cancellation or dropping a result does not necessarily stop a worker. Guard access until
  the worker has actually finished; establish who joins it and who performs cleanup.
- Do not hold a lock while waiting for code that needs the same lock. Check GIL requirements
  for Python callbacks, native threads, and any code that releases the GIL.
- Define failure behavior for partial writes or replacements. Use a temporary file and an
  appropriate atomic replacement where the platform and filesystem permit it.

## Prove and report

Use the `test-audit` skill for tests. Exercise meaningful transitions through the public
boundary, including refusal and cleanup paths. For races, coordinate threads with events or
barriers and use bounded waits; do not rely on fixed sleeps. Use a subprocess with a timeout
for a possible deadlock or native crash. Test repeated close and failure paths if supported.

Report the states, ordering assumptions, invariants, and checks actually run. Make states
explicit in code when doing so reduces ambiguity; do not invent a larger framework for a
simple lifecycle.
