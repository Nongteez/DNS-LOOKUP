"""Create, change and list profiles."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace

from dns_inspector.core.errors import StorageError
from dns_inspector.core.validators import (
    MAX_PROFILE_NAME,
    analyze_domains,
    validate_name,
)
from dns_inspector.models.inspection import SessionStatus, Summary
from dns_inspector.models.profile import Profile
from dns_inspector.storage.repositories import (
    AnalysisRepository,
    ProfileRepository,
    SessionRepository,
)


@dataclass(frozen=True, slots=True)
class ProfileOverview:
    profile: Profile
    last_run: str = ""
    last_status: SessionStatus | None = None
    last_summary: Summary | None = None


SORTS = {
    "Last inspection": (lambda o: o.last_run or "", True),
    "Name": (lambda o: o.profile.name.casefold(), False),
    "Recently edited": (lambda o: o.profile.updated_at, True),
    "Domain count": (lambda o: o.profile.domain_count, True),
}


class ProfileService:
    def __init__(
        self,
        profiles: ProfileRepository,
        sessions: SessionRepository,
        analyses: AnalysisRepository,
    ) -> None:
        self._analyses = analyses
        self._profiles = profiles
        self._sessions = sessions

    def overview(self, search: str = "", sort: str = "Last inspection") -> list[ProfileOverview]:
        latest = self._sessions.latest_summaries()
        needle = search.strip().casefold()
        rows = [
            ProfileOverview(p, *latest.get(p.id, ("", None, None)))
            for p in self._profiles.list()
            if needle in p.name.casefold()
        ]
        key, descending = SORTS[sort]
        rows.sort(key=lambda o: o.profile.name.casefold())
        rows.sort(key=key, reverse=descending)
        return rows

    def get(self, profile_id: str) -> Profile:
        profile = self._profiles.get(profile_id)
        if profile is None:
            raise StorageError("This profile no longer exists.")
        return profile

    def create(self, name: str) -> Profile:
        profile = Profile(id=uuid.uuid4().hex, name=validate_name(name))
        self._profiles.save(profile)
        return profile

    def rename(self, profile_id: str, name: str) -> Profile:
        profile = self.get(profile_id)
        profile.name = validate_name(name)
        self._profiles.save(profile)
        return profile

    def duplicate(self, profile_id: str) -> Profile:
        source = self.get(profile_id)
        taken = {p.name.casefold() for p in self._profiles.list()}
        number = 1
        while True:
            suffix = " copy" if number == 1 else f" copy {number}"
            name = source.name[: MAX_PROFILE_NAME - len(suffix)].rstrip() + suffix
            if name.casefold() not in taken:
                break
            number += 1
        copy = replace(source, id=uuid.uuid4().hex, name=name, created_at="")
        self._profiles.save(copy)
        for config in self._analyses.owned_by(source.id):
            self._analyses.save_configuration(
                replace(config, id=uuid.uuid4().hex, profile_id=copy.id, created_at="")
            )
        return copy

    def delete(self, profile_id: str) -> None:
        self._profiles.delete(profile_id)

    def save(self, profile: Profile) -> None:
        """Save the configuration; text is kept exactly as entered."""
        entries = analyze_domains(
            profile.domain_text, normalize_urls=profile.settings.normalize_urls
        )
        profile.domain_count = sum(e.is_usable for e in entries)
        self._profiles.save(profile)
