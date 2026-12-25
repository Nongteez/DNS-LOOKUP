import threading

import pytest

from waf_dns_inspector.core.errors import ValidationError
from waf_dns_inspector.models.inspection import SessionStatus
from waf_dns_inspector.models.lookup_result import WafStatus
from waf_dns_inspector.models.profile import ExecutionSettings
from waf_dns_inspector.services.history_service import Change, HistoryService
from waf_dns_inspector.services.profile_service import ProfileService
from waf_dns_inspector.workers.worker_manager import InspectionController, RunState


@pytest.fixture
def service(profiles, sessions):
    return ProfileService(profiles, sessions)


@pytest.fixture
def controller(qapp, sessions, resolver):
    c = InspectionController(sessions, lambda: resolver)
    yield c
    c.shutdown()


@pytest.fixture
def profile(service):
    p = service.create("Example")
    p.domain_text = "\n".join(f"h{i}.example.com" for i in range(6))
    p.subnet_text = "10.0.14.0/24\n10.0.18.0/24"
    p.settings = ExecutionSettings(query_delay_ms=0, retry_delay_ms=0, retries=0)
    service.save(p)
    return p


def run(qtbot, controller, action):
    with qtbot.waitSignal(controller.finished, timeout=10_000) as blocker:
        action()
    return blocker.args[0]


@pytest.mark.parametrize("workers", [1, 4])
def test_full_run_is_saved(qtbot, controller, sessions, runner, profile, workers):
    profile.settings = ExecutionSettings(0, 5, workers, 0, 0)
    runner.answers |= {
        "h1.example.com": ["10.0.15.21"],
        "h2.example.com": ["10.0.14.43", "10.0.15.21"],
        "h3.example.com": "Non-existent domain",
        "h4.example.com": "Server failed",
    }
    session = run(qtbot, controller, lambda: controller.start(profile))
    stored = sessions.get(session.id)
    assert stored == session
    assert stored.status is SessionStatus.COMPLETED
    assert [r.waf_status for r in sessions.results(session.id)] == [
        WafStatus.MATCHED, WafStatus.NOT_MATCHED, WafStatus.MIXED,
        WafStatus.UNRESOLVED, WafStatus.ERROR, WafStatus.MATCHED,
    ]  # fmt: skip
    assert stored.summary.completed == 6
    assert sorted(runner.domains) == sorted(set(runner.domains))
    assert controller.state is RunState.IDLE


def test_signals_arrive_on_the_ui_thread(qtbot, controller, profile):
    seen = []
    controller.result_changed.connect(
        lambda _sid, r: seen.append((threading.current_thread(), r.waf_status)),
    )
    run(qtbot, controller, lambda: controller.start(profile))
    qtbot.waitUntil(lambda: len(seen) == 12)
    assert {t for t, _ in seen} == {threading.main_thread()}


def test_pause_lets_active_query_finish_and_blocks_new_ones(qtbot, controller, runner, profile):
    runner.gate = threading.Event()
    controller.start(profile)
    qtbot.waitUntil(lambda: len(runner.calls) == 1)
    controller.pause()
    runner.gate.set()
    qtbot.waitUntil(lambda: controller.results[0].waf_status is WafStatus.MATCHED)
    qtbot.wait(150)
    assert len(runner.calls) == 1
    session = run(qtbot, controller, controller.resume)
    assert session.summary.matched == 6


@pytest.mark.parametrize("paused", [False, True])
def test_cancel_keeps_completed_results(qtbot, controller, sessions, runner, profile, paused):
    controller.start(profile)
    runner.delay = 0.05
    qtbot.waitUntil(lambda: controller.results[1].waf_status.is_final)
    runner.gate = threading.Event()
    if paused:
        controller.pause()
    session = run(qtbot, controller, controller.cancel)
    assert session.status is SessionStatus.CANCELLED
    assert session.summary.matched >= 2 and session.summary.cancelled >= 1
    assert all(r.waf_status.is_final for r in sessions.results(session.id))


def test_retry_creates_a_new_session(qtbot, controller, sessions, runner, profile):
    runner.answers["h4.example.com"] = "Server failed"
    first = run(qtbot, controller, lambda: controller.start(profile))
    before = sessions.results(first.id)
    runner.answers.clear()
    runner.calls.clear()
    second = run(qtbot, controller, lambda: controller.retry(first, before, [4]))
    assert runner.domains == ["h4.example.com"]
    assert (second.parent_id, second.summary.matched) == (first.id, 6)
    assert sessions.results(first.id) == before
    assert sessions.results(second.id)[0] == before[0]


def test_snapshot_does_not_follow_the_profile(qtbot, controller, sessions, service, profile):
    session = run(qtbot, controller, lambda: controller.start(profile))
    profile.subnet_text, profile.domain_text = "192.0.2.0/24", "other.example.com"
    service.save(profile)
    service.rename(profile.id, "Renamed")
    assert sessions.get(session.id) == session


def test_invalid_input_never_starts(controller, runner, profile):
    for field, value in [
        ("domain_text", "bad"),
        ("subnet_text", "main site"),
        ("subnet_text", "10.0.0.1/8"),
    ]:
        old = getattr(profile, field)
        setattr(profile, field, value)
        with pytest.raises(ValidationError):
            controller.start(profile)
        setattr(profile, field, old)
    assert runner.calls == []


def test_only_one_run_at_a_time(qtbot, controller, runner, profile):
    runner.gate = threading.Event()
    controller.start(profile)
    with pytest.raises(ValidationError, match="still running"):
        controller.start(profile)
    run(qtbot, controller, controller.cancel)


def test_storage_failure_ends_the_run(qtbot, controller, sessions, profile, monkeypatch):
    from waf_dns_inspector.core.errors import StorageError

    def fail(*_):
        raise StorageError("disk full")

    monkeypatch.setattr(sessions, "save_results", fail)
    messages = []
    controller.failed.connect(messages.append)
    run(qtbot, controller, lambda: controller.start(profile))
    assert "disk full" in messages and not controller.is_running


def test_compare(qtbot, controller, sessions, service, runner, profile):
    runner.answers |= {"h1.example.com": ["10.0.15.1"], "h2.example.com": "Server failed"}
    first = run(qtbot, controller, lambda: controller.start(profile))
    profile.domain_text = "\n".join(
        [*(f"h{i}.example.com" for i in range(1, 6)), "new.example.com"]
    )
    runner.answers = {
        "h1.example.com": ["10.0.14.1"],
        "h3.example.com": ["10.0.18.9"],
        "h4.example.com": ["10.0.14.10", "10.0.99.1"],
    }
    second = run(qtbot, controller, lambda: controller.start(profile))
    result = HistoryService(sessions).compare(second.id, first.id)
    assert result.older.id == first.id
    rows = {r.domain: r.changes for r in result.rows}
    assert rows == {
        "h0.example.com": (Change.REMOVED,),
        "new.example.com": (Change.NEW,),
        "h1.example.com": (Change.STATUS, Change.IPS, Change.SUBNETS),
        "h2.example.com": (Change.STATUS,),  # an error says nothing about addresses
        "h3.example.com": (Change.IPS, Change.SUBNETS),
        "h4.example.com": (Change.STATUS, Change.IPS),
    }
    assert result.unchanged == 1
    with pytest.raises(ValidationError):
        HistoryService(sessions).compare(first.id, first.id)


def test_cancel_at_the_moment_of_finishing(qtbot, controller, profile):
    """Cancel may arrive after the last worker ended but before the UI heard of it."""
    controller.start(profile)
    controller._pool.waitForDone(5000)
    with qtbot.waitSignal(controller.finished):
        controller.cancel()
    assert controller.state is RunState.IDLE and not controller.is_running
    assert run(qtbot, controller, lambda: controller.start(profile)).summary.matched == 6


def test_shutdown_leaves_a_closed_session(controller, sessions, runner, profile):
    runner.gate = threading.Event()
    session = controller.start(profile)
    controller.shutdown()
    assert not controller.is_running
    assert sessions.get(session.id).status is SessionStatus.CANCELLED


def test_history_list_skips_the_domain_snapshot(qtbot, controller, sessions, profile):
    session = run(qtbot, controller, lambda: controller.start(profile))
    assert sessions.list(profile.id)[0].domains == []
    assert len(sessions.get(session.id).domains) == 6
    assert sessions.list("other") == [] and len(sessions.list()) == 1
