"""Test the functions of the example application that need no window."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import composeui_cad as cad
from examples import composeui_app

if TYPE_CHECKING:
    import composeui as cui

STEP_FILES = Path(__file__).parent / "data" / "step"


def _make_nodes(model: cad.CadModel) -> list[cui.TreeNode]:
    alone = [part for part in model.parts if part.assembly is None]
    return composeui_app.make_nodes(model.assemblies, alone)


def _list_labels(nodes: list[cui.TreeNode], depth: int = 0) -> list[tuple[int, str]]:
    labels: list[tuple[int, str]] = []
    for node in nodes:
        labels += [(depth, node.label), *_list_labels(list(node.children), depth + 1)]
    return labels


def test_tree_shows_the_assemblies_of_the_file() -> None:
    model = cad.read_step(STEP_FILES / "assembly.step")
    nodes = _make_nodes(model)
    assert _list_labels(nodes) == [
        (0, "machine"),
        (1, "bolts"),
        (2, "1: bolt"),
        (2, "2: bolt"),
        (1, "0: frame"),
        (1, "3: pièce"),
    ]
    machine, bolts = composeui_app.list_assembly_paths(nodes)
    assert bolts[:-1] == machine
    assert list(composeui_app.find_parts(model, machine)) == list(model.parts)
    assert list(composeui_app.find_parts(model, bolts)) == list(model.parts[1:3])


def test_node_of_a_part_gives_this_part_after_a_split() -> None:
    # Two pieces of a part have the same key: the tree must still tell them apart.
    model = cad.split_parts(cad.read_step(STEP_FILES / "blocks.step"))
    (machine,) = composeui_app.list_assembly_paths(_make_nodes(model))
    for part in model.parts:
        node = composeui_app.find_node(part)
        assert node[:-1] == machine
        assert list(composeui_app.find_parts(model, node)) == [part]


def test_tree_leaves_out_the_assemblies_that_a_fusion_empties() -> None:
    model = cad.read_step(STEP_FILES / "assembly.step")
    fused = cad.fuse_parts(model, {"all": model.parts})
    assert _list_labels(_make_nodes(fused)) == [(0, "machine"), (1, "1: pièce"), (0, "0: all")]
