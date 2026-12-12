import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path


def setting(name: str, default: str) -> str:
    return os.environ.get(f"MEDIA_{name}") or os.environ.get(f"YTB_{name}") or default


@dataclass(frozen=True)
class Profile:
    name: str
    root_variable: str
    default_root: Path
    vertical_aspect: float
    vertical_up_to: float
    thumbnail_size: tuple[int, int]
    meta: Callable[..., dict]
    bottom_limit: Callable[[int, int, float], float | None]
    burn_captions: bool = False
    meta_file: str = "meta.json"

    def root(self) -> Path:
        return Path(os.environ.get(self.root_variable) or self.default_root)
