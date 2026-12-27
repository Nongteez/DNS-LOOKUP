from __future__ import annotations

import threading
import time

import pytest

from dns_inspector import app
from dns_inspector.core.dns_resolver import NslookupResolver
from dns_inspector.platform import curl, desktop_path, hosts_file, hosts_writer, system_resolver
from dns_inspector.platform.command_runner import CommandOutput
from dns_inspector.services.profile_service import ProfileService
from dns_inspector.storage.database import Database
from dns_inspector.storage.repositories import (
    AnalysisRepository,
    ProfileRepository,
    SessionRepository,
)
from tests.fixtures import WIN_HEADER, WIN_NOTE, win_error, win_ok


def _asked(text, server):
    """nslookup reports the server it was told to use."""
    return text.replace("10.9.9.9", server) if server else text


class FakeRunner:
    """Stands in for nslookup. No test in this suite sends a DNS query."""

    def __init__(self, answers: dict | None = None, delay: float = 0.0) -> None:
        self.answers = answers or {}
        self.delay = delay
        self.calls: list[list[str]] = []
        self.starts: list[float] = []
        self.gate: threading.Event | None = None
        self._lock = threading.Lock()

    def run(self, argv, timeout_s, cancel):
        with self._lock:
            self.calls.append(list(argv))
            self.starts.append(time.monotonic())
        domain = next(a for a in argv[1:] if a.endswith("."))[:-1]
        server = "" if argv[-1].endswith(".") else argv[-1]
        if self.gate:
            while not self.gate.wait(0.01):
                if cancel.is_set():
                    return CommandOutput(cancelled=True)
        if cancel.wait(self.delay):
            return CommandOutput(cancelled=True)
        # An answer can be set per server as (domain, server), or per domain.
        answer = self.answers.get((domain, server), self.answers.get(domain, ["10.0.14.10"]))
        if isinstance(answer, list) and answer and isinstance(answer[0], CommandOutput):
            answer = answer.pop(0) if len(answer) > 1 else answer[0]
        if isinstance(answer, CommandOutput):
            return answer
        if isinstance(answer, str):
            return CommandOutput(_asked(WIN_HEADER, server), win_error(domain, answer), 0)
        return CommandOutput(_asked(win_ok(domain, *answer), server), WIN_NOTE, 0)

    @property
    def domains(self) -> list[str]:
        return [next(a for a in c[1:] if a.endswith("."))[:-1] for c in self.calls]


@pytest.fixture(autouse=True)
def pointer_file(tmp_path, monkeypatch):
    """The real file remembers where the user's own data is; tests must not touch it."""
    monkeypatch.setattr(desktop_path, "_config_dir", lambda: tmp_path / "config")
    monkeypatch.setattr(desktop_path, "_desktop", lambda: tmp_path / "Desktop")
    return tmp_path / "config" / "DNS Inspector" / "location.json"


@pytest.fixture(autouse=True)
def hosts_path(tmp_path, monkeypatch):
    """The real Hosts file can hold internal names; tests must not read, show or edit it."""
    path = tmp_path / "etc" / "hosts"
    path.parent.mkdir()
    path.write_text("127.0.0.1 localhost\n", "utf-8")

    def refuse(*_args, **_kwargs):
        raise AssertionError("A test reached the operating system")

    location = hosts_file.HostsLocation("Test system", path)
    monkeypatch.setattr(hosts_file, "locate", lambda: location)
    monkeypatch.setattr(hosts_file, "_start", refuse)
    monkeypatch.setattr(hosts_file, "_shell_execute", refuse)
    monkeypatch.setattr(hosts_writer, "_run_authorised", refuse)
    monkeypatch.setattr(system_resolver, "resolve", refuse)
    return path


@pytest.fixture(autouse=True)
def no_requests(monkeypatch):
    """A test that wants curl passes a runner of its own."""

    def refuse(*_args, **_kwargs):
        raise AssertionError("A test started curl")

    monkeypatch.setattr(curl.CurlRunner, "run", refuse)
    monkeypatch.setattr(app, "configured_proxy", lambda: "")


@pytest.fixture
def runner():
    return FakeRunner()


@pytest.fixture
def resolver(runner):
    return NslookupResolver(runner, system="win32", executable="nslookup")


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "data" / "inspector.db", tmp_path / "backups")
    yield database
    database.close()


@pytest.fixture
def profiles(db):
    return ProfileRepository(db)


@pytest.fixture
def sessions(db):
    return SessionRepository(db)


@pytest.fixture
def analyses(db):
    return AnalysisRepository(db)


@pytest.fixture
def service(profiles, sessions, analyses):
    return ProfileService(profiles, sessions, analyses)
