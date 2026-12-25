"""A saved set of reference rules for one analysis module."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class AnalysisConfiguration:
    id: str
    module_id: str
    name: str
    profile_id: str | None  # None: available in every profile
    values: dict[str, str] = field(default_factory=dict)  # text as typed, by field key
    created_at: str = ""
    updated_at: str = ""

    @property
    def is_shared(self) -> bool:
        return self.profile_id is None
