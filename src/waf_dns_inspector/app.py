"""Compose the services for one storage folder."""

from __future__ import annotations

from collections.abc import Callable

from waf_dns_inspector.core.dns_resolver import NslookupResolver
from waf_dns_inspector.services.export_service import ExportService
from waf_dns_inspector.services.history_service import HistoryService
from waf_dns_inspector.services.profile_service import ProfileService
from waf_dns_inspector.services.resolver_service import ResolverService
from waf_dns_inspector.services.storage_service import StorageService
from waf_dns_inspector.storage.repositories import (
    PresetRepository,
    ProfileRepository,
    SessionRepository,
)
from waf_dns_inspector.workers.worker_manager import InspectionController


class AppContext:
    """Everything the UI may use. Pages receive this instead of creating services."""

    def __init__(
        self,
        storage: StorageService,
        resolver_factory: Callable[[], NslookupResolver] = NslookupResolver,
    ) -> None:
        self.storage = storage
        self.settings = storage.settings
        sessions = SessionRepository(storage.db)
        self.profiles = ProfileService(ProfileRepository(storage.db), sessions)
        self.history = HistoryService(sessions)
        self.resolvers = ResolverService(PresetRepository(storage.db))
        self.exports = ExportService()
        self.inspections = InspectionController(sessions, resolver_factory)
        self.recovered = self.history.recover_interrupted()

    def close(self) -> None:
        self.inspections.shutdown()
        self.settings.save()
        self.storage.close()
