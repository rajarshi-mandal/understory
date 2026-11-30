from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time


@dataclass(frozen=True)
class Sessions:
    names: tuple[str, ...]
    ends: tuple[time, ...]

    @classmethod
    def parse(cls, spec: str) -> Sessions:
        names: list[str] = []
        ends: list[time] = []
        items = [item.strip() for item in spec.split(",") if item.strip()]
        if not items:
            raise ValueError("no sessions configured")
        for i, item in enumerate(items):
            name, _, end = item.partition("<")
            name = name.strip().lower()
            if not name.replace("_", "").isalnum():
                raise ValueError(f"session name {name!r} must be a word")
            names.append(name)
            if i < len(items) - 1:
                if not end:
                    raise ValueError(f"session {name!r} needs an end time (name<HH:MM)")
                ends.append(time.fromisoformat(end.strip()))
            elif end:
                raise ValueError(f"the last session ({name!r}) is open-ended; drop '<{end}'")
        if list(ends) != sorted(ends) or len(set(names)) != len(names):
            raise ValueError("sessions must be distinct and in time order")
        return cls(tuple(names), tuple(ends))

    def of(self, local: datetime) -> str:
        clock = local.time().replace(tzinfo=None)
        for name, end in zip(self.names, self.ends, strict=False):
            if clock < end:
                return name
        return self.names[-1]

    def describe(self) -> list[dict[str, str | None]]:
        starts: list[str | None] = [None, *(e.strftime("%H:%M") for e in self.ends)]
        ends: list[str | None] = [*(e.strftime("%H:%M") for e in self.ends), None]
        return [{"name": n, "start": s, "end": e} for n, s, e in zip(self.names, starts, ends, strict=True)]
