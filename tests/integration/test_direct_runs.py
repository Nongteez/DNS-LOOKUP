"""Direct Access from a profile to stored evidence, with answers from fakes."""

import ipaddress
import threading

import pytest

from dns_inspector.analysis.providers import PRESETS
from dns_inspector.app import AppContext
from dns_inspector.core.clock import utc_now
from dns_inspector.core.errors import ConfirmationRequired, ValidationError
from dns_inspector.models.analysis_result import Reference
from dns_inspector.models.direct_access import (
    Application,
    Assessment,
    Combined,
    InspectionKind,
    Remediation,
    RouteStatus,
    Stage,
    Target,
    TechnicalResult,
)
from dns_inspector.models.inspection import SessionStatus
from dns_inspector.models.resolver import PUBLIC_RESOLVERS, DnsConfig, ResolverChoice
from dns_inspector.services import direct_inspector
from dns_inspector.services.direct_route import RouteJudge, edge_finder
from dns_inspector.services.storage_service import StorageService
from tests.direct_sample import sample_context, sample_inspection, sample_profile
from tests.fake_curl import REFUSED, TIMEOUT, FakeCurl, Reply, fake_probe
from tests.fixtures import win_ok

A = Assessment


@pytest.fixture
def curl():
    return FakeCurl(
        {
            "192.0.2.10": Reply(title="Portal"),
            "192.0.2.11": TIMEOUT,
            "portal.example.com": Reply(title="Portal"),
            "198.51.100.1": REFUSED,
            "shop.example.com": Reply(403, "Forbidden", "Blocked"),
        }
    )


@pytest.fixture
def make_context(qapp, tmp_path, resolver, curl, monkeypatch):
    monkeypatch.setattr(direct_inspector, "_RETRY_WAIT_S", 0.01)
    made = []

    def make():
        storage = StorageService(tmp_path / "store", remember_location=False)
        made.append(AppContext(storage, lambda: resolver, probe_factory=lambda: fake_probe(curl)))
        return made[-1]

    yield make
    for context in made:
        context.close()


@pytest.fixture
def context(make_context):
    return make_context()


@pytest.fixture
def sample_store(qapp, tmp_path):
    context = sample_context(tmp_path)
    yield context, *sample_inspection(context, sample_profile(context))
    context.close()


@pytest.fixture
def profile(context):
    p = context.direct.create("Rollout")
    p.settings.interval_ms = 100
    p.settings.retries = 0
    p.applications = [
        Application("Portal", "portal.example.com", "192.0.2.10, 192.0.2.11"),
        Application("Shop", "shop.example.com", "198.51.100.1"),
        Application("Blog", "blog.example.com"),
        Application("Broken", "not a domain", "192.0.2.99"),
    ]
    context.direct.save(p)
    return p


def run(qtbot, context, plan):
    with qtbot.waitSignal(context.direct_runs.finished, timeout=15_000) as ended:
        context.direct_runs.start(plan, authorized=True)
    return context.direct.load(ended.args[0].id)


@pytest.fixture
def loaded(qtbot, context, profile, runner):
    runner.answers["portal.example.com"] = (["203.0.113.10"], ["edge.radwarecloud.net"])
    return run(qtbot, context, context.direct_planner.plan(profile))


@pytest.fixture(autouse=True)
def answers(runner, monkeypatch):
    """A tuple in the answers is addresses and a CNAME chain."""
    plain = runner.run

    def answer(argv, timeout_s, cancel):
        domain = next(a for a in argv[1:] if a.endswith("."))[:-1]
        value = runner.answers.get(domain)
        if isinstance(value, tuple):
            from dns_inspector.platform.command_runner import CommandOutput

            addresses, names = value
            text = win_ok(names[-1], *addresses)
            return CommandOutput(f"{text}Aliases:  {domain}\n\n", "", 0)
        return plain(argv, timeout_s, cancel)

    monkeypatch.setattr(runner, "run", answer)


def test_the_plan_says_what_will_happen(context, profile, curl):
    plan = context.direct_planner.plan(profile)
    assert [t.name for t in plan.targets] == ["Portal", "Shop", "Blog"]
    assert [row for row, _ in plan.invalid] == [3]
    assert [t.name for t in plan.without_origin] == ["Blog"]
    assert (plan.origin_count, plan.http_requests, plan.steps) == (3, 6, 9)
    assert plan.environment.engine.version.startswith("curl 8.9.1")
    assert plan.blockers == [] and curl.calls == []


def test_only_configured_endpoints_are_asked(loaded, curl):
    asked = {c[c.index("--resolve") + 1] for c in curl.calls if "--resolve" in c}
    assert asked == {
        "portal.example.com:443:192.0.2.10",
        "portal.example.com:443:192.0.2.11",
        "shop.example.com:443:198.51.100.1",
    }
    assert len(curl.calls) == 6
    assert loaded.inspection.status is SessionStatus.COMPLETED
    assert loaded.inspection.done == loaded.inspection.planned == 9
    assert "Row 4, Broken" in loaded.inspection.excluded[0]


def test_facts_and_conclusions(loaded):
    portal, shop, blog = loaded.rows
    assert portal.route is RouteStatus.ROUTED
    assert portal.evidence.dns.provider == "Radware"
    assert [o.exchange.result for o in portal.origins] == [
        TechnicalResult.HTTP_RESPONSE,
        TechnicalResult.TIMEOUT,
    ]
    assert portal.final is A.CONFIRMED and portal.direct_summary == "1 of 2 origins answered"
    assert shop.route is RouteStatus.UNVERIFIED
    assert shop.evidence.normal.status == 403 and shop.final is A.UNREACHABLE
    assert blog.origins[0].exchange.result is TechnicalResult.MISSING_ORIGIN
    assert loaded.totals.origins == 3 and loaded.totals.applications == 3


def test_logs_hold_the_real_commands(context, loaded):
    logs = context.direct.logs(loaded.inspection.id)
    assert [(e.app, e.stage, e.origin) for e in logs][:4] == [
        (0, Stage.DNS, -1),
        (0, Stage.NORMAL, -1),
        (0, Stage.DIRECT, 0),
        (0, Stage.DIRECT, 1),
    ]
    assert "nslookup" in logs[0].text
    assert "--resolve portal.example.com:443:192.0.2.10" in logs[2].text
    assert "timed out" in logs[3].text


def test_a_hosts_entry_is_reported_and_never_changed(qtbot, context, profile, hosts_path):
    hosts_path.write_text("203.0.113.10 portal.example.com\n", "utf-8")
    before = hosts_path.read_bytes()
    plan = context.direct_planner.plan(profile, [0])
    assert [t.name for t in plan.overridden] == ["Portal"]
    row = run(qtbot, context, plan).rows[0]
    assert row.evidence.normal.result is TechnicalResult.UNEXPECTED_ENDPOINT
    assert row.evidence.normal.status == 200
    assert "Hosts file" in " ".join(row.evidence.normal.notes)
    assert row.final is A.REVIEW
    assert hosts_path.read_bytes() == before


def test_normal_access_elsewhere_is_noted(qtbot, context, profile, curl):
    curl.public = "192.0.2.10"  # the origin itself, not what DNS says
    row = run(qtbot, context, context.direct_planner.plan(profile, [0])).rows[0]
    notes = " ".join(row.evidence.normal.notes)
    assert "leads directly to a configured origin" in notes
    assert "DNS verification did not return" in notes
    assert "not verified" in notes


def test_starting_needs_authorization_and_consent(context, profile):
    plan = context.direct_planner.plan(profile)
    with pytest.raises(ValidationError, match="authorized"):
        context.direct_runs.start(plan, authorized=False)
    profile.settings.dns = DnsConfig(choices=(ResolverChoice(PUBLIC_RESOLVERS[0]),))
    with pytest.raises(ConfirmationRequired):
        context.direct_runs.start(context.direct_planner.plan(profile), authorized=True)
    profile.settings.workers = 50
    with pytest.raises(ValidationError, match="between 1 and 4"):
        context.direct_runs.start(context.direct_planner.plan(profile), authorized=True)
    assert context.direct.inspections() == []


def test_retries_are_limited(qtbot, context, profile, curl):
    profile.settings.retries = 2
    curl.replies["192.0.2.11"] = [TIMEOUT, Reply(503, "Busy")]
    loaded = run(qtbot, context, context.direct_planner.plan(profile, [0, 1]))
    assert loaded.rows[0].origins[1].exchange.attempts == 2
    assert loaded.rows[0].origins[1].exchange.status == 503
    assert loaded.rows[1].origins[0].exchange.attempts == 1  # a refusal is an answer
    text = context.direct.logs(loaded.inspection.id)[3].text
    assert "=== Attempt 1 ===" in text and "=== Attempt 2 ===" in text


def test_cancelling_keeps_what_was_found(qtbot, context, profile, curl):
    curl.gate = threading.Event()
    profile.settings.workers = 2
    profile.settings.interval_ms = 100
    runs = context.direct_runs
    with qtbot.waitSignal(runs.finished, timeout=15_000) as ended:
        runs.start(context.direct_planner.plan(profile), authorized=True)
        qtbot.waitUntil(lambda: curl.running == 2, timeout=5_000)
        with pytest.raises(ValidationError, match="still running"):
            runs.start(context.direct_planner.plan(profile), authorized=True)
        runs.cancel()
        assert runs.is_cancelling
    loaded = context.direct.load(ended.args[0].id)
    assert loaded.inspection.status is SessionStatus.CANCELLED
    assert loaded.rows[0].evidence.dns is not None
    assert loaded.rows[0].evidence.normal.result is TechnicalResult.CANCELLED
    assert loaded.rows[0].final is A.NOT_TESTED
    assert loaded.rows[2].evidence.dns is None
    assert curl.most <= 2
    assert not runs.is_running


def test_an_interrupted_inspection_is_closed_at_the_next_start(make_context, qtbot, curl):
    context = make_context()
    p = context.direct.create("X")
    p.applications = [Application("Portal", "portal.example.com", "192.0.2.10")]
    context.direct.save(p)
    loaded = run(qtbot, context, context.direct_planner.plan(p))
    context.storage.db.connection.execute("UPDATE direct_inspections SET status = 'running'")
    context.close()
    context = make_context()
    assert context.direct_recovered == 1
    again = context.direct.load(loaded.inspection.id)
    assert again.inspection.status is SessionStatus.INTERRUPTED
    assert again.rows == loaded.rows


# -- profiles, assessments and retests ----------------------------------------------------------


def test_profiles_are_stored_completely(context, profile):
    profile.report.customer = "Example Customer"
    profile.report.language = "th"
    context.direct.save(profile)
    assert context.direct.get(profile.id) == profile
    twin = context.direct.duplicate(profile.id)
    assert twin.name == "Rollout copy" and twin.applications == profile.applications
    with pytest.raises(ValidationError, match="already exists"):
        context.direct.rename(twin.id, "ROLLOUT")
    context.direct.delete(twin.id)
    assert [o.profile.name for o in context.direct.overview("customer")] == ["Rollout"]
    assert context.direct.overview()[0].applications == 4


def assess(context, loaded, places, assessment, **values):
    context.direct.assess(
        loaded.inspection.id, places, assessment, remarks="Checked", reviewer="Reviewer", **values
    )
    return context.direct.load(loaded.inspection.id)


def test_assessments_are_added_and_evidence_stays(context, loaded):
    evidence = [r.evidence for r in loaded.rows]
    after = assess(context, loaded, [(0, 0)], A.REVIEW)
    after = assess(context, after, [(0, 0)], None, remediation=Remediation.OPEN)
    assert [r.evidence for r in after.rows] == evidence
    assert [r.assessment for r in after.records] == [A.REVIEW, None]
    assert after.rows[0].final is A.CONFIRMED  # back to the automatic one
    assert after.rows[0].remediation is Remediation.OPEN
    assert after.records[0].created_at <= utc_now()


def test_assessments_are_checked(context, loaded):
    with pytest.raises(ValidationError, match="cannot hide"):
        assess(context, loaded, [(0, -1)], A.UNREACHABLE)
    with pytest.raises(ValidationError, match="reviewer"):
        context.direct.assess(loaded.inspection.id, [(1, 0)], A.REVIEW, remarks="x")
    with pytest.raises(ValidationError, match="remarks"):
        context.direct.assess(loaded.inspection.id, [(1, 0)], A.REVIEW, reviewer="R")
    with pytest.raises(ValidationError, match="not part"):
        assess(context, loaded, [(9, 0)], A.REVIEW)
    assert context.direct.load(loaded.inspection.id).records == []


def test_a_retest_is_separate_and_uses_the_original_inventory(
    qtbot, context, profile, loaded, curl
):
    profile.applications[0].origins = "203.0.113.200"  # edited after the inspection
    context.direct.save(profile)
    curl.replies["192.0.2.10"] = TIMEOUT
    plan = context.direct_planner.plan_retest(profile, loaded.inspection, {0})
    retest = run(qtbot, context, plan)
    assert retest.inspection.kind is InspectionKind.RETEST
    assert [o.origin.address for o in retest.rows[0].origins] == ["192.0.2.10", "192.0.2.11"]
    original = context.direct.load(loaded.inspection.id)
    assert original.rows == loaded.rows and original.totals == loaded.totals
    assert context.direct.latest(profile.id).id == loaded.inspection.id
    pairs = context.direct.retest_rows(original)
    assert pairs[0].changed and pairs[0].latest.final is A.UNREACHABLE
    assert pairs[1].latest is None
    with pytest.raises(ValidationError, match="Review a retest"):
        context.direct.with_reviewed_retests(original)
    assess(context, retest, [(0, -1)], None)
    merged = context.direct.with_reviewed_retests(original)
    assert merged.rows[0].final is A.UNREACHABLE and merged.rows[1] == original.rows[1]
    assert merged.included[0].id == retest.inspection.id
    assert context.direct.load(loaded.inspection.id).totals == loaded.totals


def test_comparing_and_deleting(qtbot, context, profile, loaded, curl):
    curl.replies["198.51.100.1"] = Reply(200)
    profile.applications.pop(2)
    second = run(qtbot, context, context.direct_planner.plan(profile))
    older, _, rows = context.direct.compare(second.inspection.id, loaded.inspection.id)
    assert older.inspection.id == loaded.inspection.id
    changes = {r.name: r.changes for r in rows}
    assert changes["Portal"] == ()
    assert changes["Shop"] == ("Direct response", "Final assessment")
    assert changes["Blog"] == ("Not in the newer inspection",)
    context.direct.delete_inspection(loaded.inspection.id)
    assert len(context.direct.inspections()) == 1
    context.direct.delete(profile.id)
    assert context.direct.inspections() == []


def test_a_retest_is_compared_only_for_its_own_applications(sample_store):
    context, full, retest = sample_store
    older, newer, rows = context.direct.compare(retest.id, full.id)
    assert (older.inspection.id, newer.inspection.id) == (full.id, retest.id)
    assert {r.name for r in rows} == {"Customer Portal", "Online Shop"}
    assert [r.name for r in rows if r.changes] == ["Online Shop"]


def test_the_summary_for_the_log_has_facts_and_limits(sample_store):
    context, full, _ = sample_store
    text = context.direct_exports.summary(full.id, full.report)
    assert "Example Corporation" in text and "not-for-reports" not in text


def test_providers(context):
    judge = RouteJudge(context.analyses.provider_references()[0])
    names = {t: judge.expected(t) for t in ("Radware", "Amazon CloudFront", "Own", "")}
    assert names["Radware"].provider_id == "radware"
    assert names["Amazon CloudFront"].provider_id == "aws"
    assert names["Own"].provider_id == "" and not names["Own"].references


def test_a_cloud_waf_edge_is_never_confirmed_as_an_origin(qtbot, context, profile, curl, runner):
    """The edge returns the same page as the public address, because it is the public address."""
    profile.applications = [Application("Portal", "portal.example.com", "203.0.113.10")]
    curl.replies["203.0.113.10"] = Reply(title="Portal")
    runner.answers["portal.example.com"] = (["203.0.113.10"], ["a.radwarecloud.net"])
    row = run(qtbot, context, context.direct_planner.plan(profile)).rows[0]
    assert row.route is RouteStatus.ROUTED
    assert row.final is A.REVIEW and "probably the Cloud WAF" in row.origins[0].reason


def test_another_edge_address_is_not_confirmed_either(qtbot, context, profile, curl, runner):
    """A documented address of a Cloud WAF that is not the public address at this moment."""
    preset = next(p for p in PRESETS if p.addresses)
    edge = str(ipaddress.ip_network(preset.addresses[0]).network_address + 1)
    profile.applications = [
        Application("Portal", "portal.example.com", f"{edge}, 192.0.2.10"),
    ]
    page = Reply(title="Portal")
    curl.replies |= {"portal.example.com": page, edge: page, "192.0.2.10": page}
    runner.answers["portal.example.com"] = (["203.0.113.10"], ["a.radwarecloud.net"])
    row = run(qtbot, context, context.direct_planner.plan(profile)).rows[0]
    assert row.origins[0].combined is Combined.REVIEW
    assert preset.name in row.origins[0].reason
    assert row.origins[1].combined is Combined.EXPOSED  # a real one is still found
    assert row.combined is Combined.EXPOSED


def test_only_rules_of_the_expected_provider_name_an_edge():
    def rule(name, provider, address):
        return Reference(name, name, {"provider": provider, "addresses": address})

    find = edge_finder([
        rule("Example WAF", "", "198.51.100.0/24"),
        rule("Example Hosting", "", "192.0.2.0/24"),
    ])  # fmt: skip
    target = Target(0, "P", "p.example.com", provider="Example WAF")
    assert find(target, "198.51.100.7") == "Example WAF"
    assert find(target, "192.0.2.10") == ""  # never hides an origin behind an unrelated rule
    assert find(target, "") == ""


def test_the_plan_names_origins_in_documented_waf_ranges(context, profile):
    preset = next(p for p in PRESETS if p.addresses)
    edge = str(ipaddress.ip_network(preset.addresses[0]).network_address + 1)
    profile.applications = [Application("Portal", "portal.example.com", f"{edge}, 192.0.2.10")]
    plan = context.direct_planner.plan(profile)
    assert [(o.address, name) for _, o, name in plan.edges] == [(edge, preset.name)]
