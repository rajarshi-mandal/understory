from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from ..settings import Settings


class VisionUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class Prediction:
    probs: list[float] | None
    action: str | None
    error: str | None
    embedding: str | None = None


class Vision(Protocol):
    def describe(self) -> dict[str, Any]: ...

    def classify(self, paths: list[Path]) -> list[Prediction]: ...

    def idle(self) -> None: ...

    def close(self) -> None: ...


class NoVision:
    def __init__(self, reason: str):
        self.reason = reason

    def describe(self) -> dict[str, Any]:
        return {"state": "off", "model": None, "message": self.reason}

    def classify(self, paths: list[Path]) -> list[Prediction]:
        raise VisionUnavailable(self.reason)

    def idle(self) -> None:
        pass

    def close(self) -> None:
        pass


def make_vision(settings: Settings) -> Vision:
    return NoVision("AI suggestions are switched off")
