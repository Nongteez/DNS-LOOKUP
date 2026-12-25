"""A saved set of reference rules for one analysis module."""

from __future__ import annotations

from dataclasses import dataclass, field

MANUAL = "manual"  # key in `values` that marks rules without a reference profile
MANUAL_NAME = "Manual rules"
EDITED = "edited"  # key in the rules of an analysis: the name of the profile, before its edits
PRESET_PREFIX = "preset:"  # these references are part of the application, not of the database


@dataclass(slots=True)
class AnalysisConfiguration:
    id: str
    module_id: str
    name: str
    profile_id: str | None  # None: available in every profile
    # Text as typed, by field key; also "provider" and "logo" for a provider and its image.
    values: dict[str, str] = field(default_factory=dict)
    created_at: str = ""
    updated_at: str = ""

    @property
    def is_shared(self) -> bool:
        return self.profile_id is None

    @property
    def is_manual(self) -> bool:
        """Rules that the user entered without choosing a reference; they name no provider."""
        return bool(self.values.get(MANUAL))

    @property
    def is_preset(self) -> bool:
        return self.id.startswith(PRESET_PREFIX)
