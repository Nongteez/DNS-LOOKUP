"""The resolvers a user can choose, including saved custom ones."""

from __future__ import annotations

import uuid

from dns_inspector.core.dns_resolver import NslookupResolver
from dns_inspector.core.errors import ValidationError
from dns_inspector.core.validators import validate_dns_server, validate_name
from dns_inspector.models.resolver import (
    CUSTOM_PREFIX,
    PUBLIC_RESOLVERS,
    SYSTEM,
    DnsTarget,
    Resolver,
)
from dns_inspector.services.settings_service import SettingsService
from dns_inspector.storage.repositories import PresetRepository


class ResolverService:
    def __init__(self, presets: PresetRepository, settings: SettingsService) -> None:
        self._presets, self._settings = presets, settings
        # Only builds text. Reading the macOS split-DNS table would block the UI thread.
        self._commands = NslookupResolver(scoped_reader=list)

    def custom(self) -> list[Resolver]:
        return self._presets.list()

    def available(self) -> list[Resolver]:
        return [SYSTEM, *PUBLIC_RESOLVERS, *self.custom()]

    def logo(self, key: str) -> str:
        """The ID of the user's image for a custom resolver, or nothing."""
        return self._settings.values.resolver_logos.get(key, "")

    def set_logo(self, key: str, logo_id: str) -> None:
        if logo_id == self.logo(key):
            return
        logos = self._settings.values.resolver_logos
        logos.pop(key, None)
        if logo_id:
            logos[key] = logo_id
        self._settings.save()

    @property
    def is_windows(self) -> bool:
        return self._commands.is_windows

    def preview(
        self, domain: str, targets: list[DnsTarget], timeout_s: int
    ) -> list[tuple[DnsTarget, list[str]]]:
        """The nslookup commands of one lookup for each server. Nothing is started."""
        return [(t, self._commands.preview(domain, t.server or None, timeout_s)) for t in targets]

    def save(self, name: str, primary: str, secondary: str = "", key: str = "") -> Resolver:
        """Create a custom resolver, or replace the one with `key`."""
        name = validate_name(name, "a name")
        if name.casefold() in {r.name.casefold() for r in (SYSTEM, *PUBLIC_RESOLVERS)}:
            raise ValidationError(f"“{name}” is the name of a built-in resolver")
        first = _address("Primary server", primary)
        second = _address("Secondary server", secondary) if secondary.strip() else ""
        if first == second:
            raise ValidationError("The secondary server is the same as the primary server")
        resolver = Resolver(key or f"{CUSTOM_PREFIX}:{uuid.uuid4().hex}", name, first, second)
        self._presets.save(resolver)
        return resolver

    def delete(self, key: str) -> None:
        self._presets.delete(key)
        self.set_logo(key, "")


def _address(field: str, text: str) -> str:
    try:
        return validate_dns_server(text)
    except ValidationError as exc:
        raise ValidationError(f"{field}: {str(exc)[0].lower()}{str(exc)[1:]}") from exc
