# Threads and servers

A large file can take several seconds. To keep a window or a server responsive, call `read_step`,
the operations, the measures, and the writes from another thread: they release Python's global lock
(the GIL).

```python
from concurrent.futures import ThreadPoolExecutor

import composeui_cad as cad

with ThreadPoolExecutor() as executor:
    reading = executor.submit(cad.read_step, "examples/shaft_support.step")
    # The program can do something else here.
    model = reading.result()
print(len(model.parts), "parts")
```

```text
11 parts
```

These functions run one after the other, also when several threads call them: each one waits for the
current one. OCCT uses several processors for some of them.

Give the model to a 3D view only on the thread of the window. [Keep the window
responsive](qt-widget.md#keep-the-window-responsive) shows how with Qt. In a ComposeUI app, use [a
task](composeui-view.md#read-a-large-file).

## Several processes

With `multiprocessing`, use the `spawn` method. Do not fork the process during a read, an operation,
a measure, or a write: the next one in the child process would wait forever.

A crash of OCCT ends its process. For files that you do not trust, use another process, so that [a
damaged file](damaged-files.md#files-that-crash-occt) does not stop your server.

## Memory

In a program that runs for a long time, such as a server, repeated operations do not keep memory. A
model stays in memory while your program keeps one of its items, such as a part or a face.
