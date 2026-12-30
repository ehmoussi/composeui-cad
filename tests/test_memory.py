"""Check that repeated work does not keep memory, as in a server that runs for a long time."""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

STEP_FILES = Path(__file__).parent / "data" / "step"
CALLS = 20
# The smallest block of malloc has 32 bytes.
ALLOWED_PER_CALL = 16


@pytest.mark.skipif(
    sys.platform != "linux" or not hasattr(ctypes.CDLL(None), "mallinfo2"),
    reason="Requires the memory count of glibc 2.33",
)
def test_repeated_operations_keep_no_memory(tmp_path: Path) -> None:
    script = """
import contextlib
import ctypes
import gc
import json
import sys
from pathlib import Path

import composeui_cad as cad

class MallocInfo(ctypes.Structure):
    _fields_ = [
        (name, ctypes.c_size_t)
        for name in (
            "arena", "ordblks", "smblks", "hblks", "hblkhd",
            "usmblks", "fsmblks", "uordblks", "fordblks", "keepcost",
        )
    ]

mallinfo = ctypes.CDLL(None).mallinfo2
mallinfo.restype = MallocInfo

def count_used_bytes():
    gc.collect()
    info = mallinfo()
    return info.uordblks + info.hblkhd

def fail(operation, *arguments):
    with contextlib.suppress(ValueError, IndexError):
        operation(*arguments)
        raise AssertionError(f"{operation} did not fail")

step_file, damaged_file, directory, calls = sys.argv[1:]
model, other = cad.read_step(step_file), cad.read_step(step_file)
split = cad.split_parts(model)
operations = {
    "read": lambda: cad.read_step(step_file),
    "read a damaged file": lambda: fail(cad.read_step, damaged_file),
    "fuse": lambda: cad.fuse_parts(model, {"all": model.parts[:3]}),
    "fuse a part of another model": lambda: fail(cad.fuse_parts, model, {"all": other.parts}),
    "split": lambda: cad.split_parts(model),
    "check": lambda: cad.find_invalid_parts(model),
    "area": lambda: cad.measure_area(model.faces[:2]),
    "volume": lambda: cad.measure_volume(model.parts[0]),
    "distance": lambda: cad.measure_distance(*model.parts[:2]),
    "list": lambda: [(face, face.color, face.list_parts()) for face in model.faces],
    "edges and vertices": lambda: [
        (edge.key, edge.get_curve(), edge.list_faces(), edge.list_vertices(), edge.list_parts())
        for edge in cad.read_step(step_file).list_edges()
    ],
    "surfaces and outlines": lambda: [
        (face.get_surface(), [loop.list_edges() for loop in face.list_loops()])
        for face in model.faces
    ],
    "find edges and vertices by key": lambda: [
        (split.find_edges(edge.key), split.find_vertices(edge.list_vertices()[0].key))
        for edge in model.list_edges()
    ],
    "keep an edge of a model": lambda: {cad.read_step(step_file).list_edges()[0]: None},
    "length": lambda: cad.measure_length(model.list_edges()),
    "distance of an edge": lambda: cad.measure_distance(model.parts[3], model.list_edges()[0]),
    "find": lambda: (model.faces[3] in model.parts[0].faces, None in model.faces),
    "find by key": lambda: [
        (split.find_faces(face.key), split.find_parts(face.list_parts()[0].key))
        for face in model.faces
    ],
    "assemblies": lambda: [
        (part.sources, part.assembly.parent, split.find_assemblies(part.assembly.key),
         part.assembly.list_all_parts(), list(part.assembly.assemblies))
        for part in split.parts
    ],
    "keep an assembly of a model": lambda: {cad.read_step(step_file).parts[1].assembly: None},
    "keep a face of a model": lambda: {cad.read_step(step_file).parts[1].faces[0]: None},
    "write STEP": lambda: cad.write_step(model, directory + "/model.step"),
    "write BREP": lambda: cad.write_brep(model, directory + "/model.brep"),
}
kept = {}
for name, operation in operations.items():
    for _ in range(5):  # The first calls fill caches that stay.
        operation()
    rounds = []
    for _ in range(3):
        before = count_used_bytes()
        for _ in range(int(calls)):
            operation()
        rounds.append((count_used_bytes() - before) / int(calls))
    # A leak is in each round. The threads of OCCT can fill a cache in one.
    kept[name] = min(rounds)
# OCCT also prints, so the result has its own file.
Path(directory, "kept.json").write_text(json.dumps(kept))
"""
    damaged_file = tmp_path / "damaged.step"
    damaged_file.write_text("ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION((", encoding="utf-8")
    # malloc counts the freed blocks in its own caches as used.
    environment = {
        **os.environ,
        "GLIBC_TUNABLES": "glibc.malloc.tcache_count=0:glibc.malloc.mxfast=0",
    }
    result = subprocess.run(  # noqa: S603  # Fixed script and interpreter; paths are arguments.
        [
            sys.executable,
            "-c",
            script,
            str(STEP_FILES / "assembly.step"),
            str(damaged_file),
            str(tmp_path),
            str(CALLS),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        env=environment,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    kept = json.loads((tmp_path / "kept.json").read_text(encoding="utf-8"))
    assert {name: size for name, size in kept.items() if size > ALLOWED_PER_CALL} == {}
