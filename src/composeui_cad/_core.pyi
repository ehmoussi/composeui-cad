from typing import Literal

class CadModel:
    @property
    def missing_shapes(
        self,
    ) -> dict[Literal["boundary", "edge", "face", "solid", "surface"], int]: ...
    @property
    def undefined_references(self) -> int: ...

def read_step(path: str) -> CadModel: ...
