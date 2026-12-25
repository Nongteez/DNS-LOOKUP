"""Application preferences in settings.json."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

log = logging.getLogger(__name__)

THEMES = ("system", "light", "dark")


@dataclass(slots=True)
class AppSettings:
    theme: str = "system"
    hidden_columns: list[str] = field(default_factory=list)
    window_geometry: str = ""
    # The reference that was chosen last, by "module/profile". Empty: manual rules.
    references: dict[str, str] = field(default_factory=dict)
    # The providers that are selected for a Cloud WAF analysis, by profile.
    cloud_providers: dict[str, list[str]] = field(default_factory=dict)
    # Images of custom DNS servers: the ID of the logo by the key of the resolver.
    resolver_logos: dict[str, str] = field(default_factory=dict)


class SettingsService:
    def __init__(self, path: Path) -> None:
        self._path = path
        self.values = self._load()

    def _load(self) -> AppSettings:
        """Fall back to defaults for a missing, damaged or partly invalid file."""
        defaults = AppSettings()
        try:
            data = json.loads(self._path.read_text("utf-8"))
        except FileNotFoundError:
            return defaults
        except (OSError, ValueError):
            log.warning("settings.json could not be read; using defaults")
            return defaults
        if not isinstance(data, dict):
            return defaults
        for item in fields(AppSettings):
            value = data.get(item.name)
            if isinstance(value, type(getattr(defaults, item.name))):
                setattr(defaults, item.name, value)
        if defaults.theme not in THEMES:
            defaults.theme = "system"
        defaults.hidden_columns = [c for c in defaults.hidden_columns if isinstance(c, str)]
        for name in ("references", "resolver_logos"):
            texts = {k: v for k, v in getattr(defaults, name).items() if isinstance(v, str)}
            setattr(defaults, name, texts)
        defaults.cloud_providers = {
            profile: [i for i in ids if isinstance(i, str)]
            for profile, ids in defaults.cloud_providers.items()
            if isinstance(ids, list)
        }
        return defaults

    def save(self) -> None:
        temporary = self._path.with_suffix(".tmp")
        try:
            temporary.write_text(json.dumps(asdict(self.values), indent=2), "utf-8")
            temporary.replace(self._path)
        except OSError:
            log.warning("settings.json could not be written")

    def relocate(self, path: Path) -> None:
        self._path = path
        self.save()
