"""Compose the services for one storage folder."""

from __future__ import annotations

from collections.abc import Callable

from dns_inspector.core.dns_resolver import NslookupResolver
from dns_inspector.services.analysis_service import AnalysisService
from dns_inspector.services.export_service import ExportService
from dns_inspector.services.history_service import HistoryService
from dns_inspector.services.logo_service import LogoService
from dns_inspector.services.profile_service import ProfileService
from dns_inspector.services.resolver_service import ResolverService
from dns_inspector.services.storage_service import StorageService
from dns_inspector.storage.repositories import (
    AnalysisRepository,
    PresetRepository,
    ProfileRepository,
    SessionRepository,
)
from dns_inspector.workers.task import finish_background_work
from dns_inspector.workers.worker_manager import InspectionController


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
        analyses = AnalysisRepository(storage.db)
        self.profiles = ProfileService(ProfileRepository(storage.db), sessions, analyses)
        self.history = HistoryService(sessions)
        self.analyses = AnalysisService(analyses, sessions)
        self.resolvers = ResolverService(PresetRepository(storage.db), storage.settings)
        self.exports = ExportService()
        self.logos = LogoService(lambda: storage.layout.logos)  # the folder can change
        self.inspections = InspectionController(sessions, resolver_factory)
        self.recovered = self.history.recover_interrupted()

    def close(self) -> None:
        self.inspections.shutdown()
        finish_background_work()  # a report or an analysis that is being written
        self.settings.save()
        self.storage.close()
