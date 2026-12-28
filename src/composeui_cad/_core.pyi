from typing import Literal

class Model:
    @property
    def missing_shapes(
        self,
    ) -> dict[Literal["boundary", "edge", "face", "solid", "surface"], int]: ...
    @property
    def undefined_references(self) -> int: ...

def read_step(path: str) -> Model: ...
