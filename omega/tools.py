from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class ToolContract:
    name: str
    version: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    side_effect: str
    permissions: list[str]
    idempotent: bool = False
    reversible: bool = True
    rollback_tool: str | None = None
    reads: list[str] = field(default_factory=list)
    writes: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
