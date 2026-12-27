"""A synthetic rollout with every kind of result, for tests, screenshots and sample reports."""

from __future__ import annotations

import time

from PySide6.QtCore import QBuffer, QEventLoop, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter

from dns_inspector.analysis.cloud_waf import CloudWafAnalyzer
from dns_inspector.app import AppContext
from dns_inspector.core.dns_resolver import NslookupResolver
from dns_inspector.models.direct_access import (
    APP_LEVEL,
    Application,
    Assessment,
    DirectInspection,
    Remediation,
)
from dns_inspector.platform.command_runner import CommandOutput
from dns_inspector.platform.hosts_file import HostsLocation
from dns_inspector.services.storage_service import StorageService
from tests.conftest import FakeRunner
from tests.fake_curl import BAD_CERTIFICATE, REFUSED, RESET, TIMEOUT, FakeCurl, Reply, fake_probe
from tests.fixtures import WIN_HEADER

CWAF = "edge.radwarecloud.net"
SECRETS = ("not-for-reports", "abc123")  # in the fake answers, never in stored text
CUSTOM = "Example Edge CDN"  # a provider that the user added in Cloud WAF Analysis
# Final name, address, and names between it and the domain. Others lead to the expected CNAME.
_CHAINS = {
    "careers.example.com": ("d111111abcdef8.cloudfront.net", "203.0.113.40", ()),
    "sso.example.com": ("lb-1.eu-west-1.elb.amazonaws.com", "203.0.113.50", (CWAF,)),
    "docs.example.com": ("docs.example.com", "192.0.2.60", ()),
    "billing.example.com": (
        "billing.edge.example.net", "2001:db8:1::70\n          203.0.113.70", (),
    ),
    "media.example.com": ("media.example.com.cdn.cloudflare.net", "203.0.113.110", ()),
}  # fmt: skip
_REDIRECT = {"Location": "https://login.example.com/start?token=abc123", "Server": "nginx"}
_PAGE = {"Server": "nginx", "Set-Cookie": "session=not-for-reports; HttpOnly"}


def applications(more: int = 0) -> list[Application]:
    rows = [
        ("Customer Portal", "portal.example.com", "192.0.2.10, 192.0.2.11, 198.51.100.10", "Web"),
        ("Online Shop", "shop.example.com", "192.0.2.20", "Sales"),
        ("Partner API", "api.example.com", "192.0.2.30:8443; 192.0.2.31:8443", "Integration"),
        ("Careers", "careers.example.com", "192.0.2.40", "HR"),
        ("Single Sign-On", "sso.example.com", "192.0.2.50, 192.0.2.51", "Identity"),
        ("Document Service", "docs.example.com", "192.0.2.60", "Web"),
        ("Billing", "billing.example.com", "198.51.100.70, 2001:db8::70", "Finance"),
        ("Reports", "reports.example.com", "", "Finance"),
        ("Legacy Intranet", "legacy.example.com", "http://192.0.2.90", "IT"),
        ("Status Page", "status.example.com", "192.0.2.95", "IT"),
        ("ระบบจองคิวออนไลน์", "booking.example.com", "192.0.2.100", "Web"),
        ("Media Library", "media.example.com", "192.0.2.110", "Marketing"),
    ]
    rows += [
        (f"Service {n:03d}", f"service{n:03d}.example.com", f"203.0.113.{n % 250 + 1}", "IT")
        for n in range(1, more + 1)
    ]
    return [
        Application(name, domain, origins, environment="Production", owner=owner,
                    provider=CUSTOM if domain == "billing.example.com" else "",
                    cname="" if domain == "billing.example.com" else CWAF)
        for name, domain, origins, owner in rows
    ]  # fmt: skip


def fake_curl() -> FakeCurl:
    portal = Reply(title="Customer Portal", headers=_PAGE)
    return FakeCurl(
        {
            "portal.example.com": portal,
            ("portal.example.com", "192.0.2.10"): Reply(
                title="Customer Portal", headers=_PAGE, ms=35
            ),
            "192.0.2.11": TIMEOUT,
            "198.51.100.10": REFUSED,
            "shop.example.com": Reply(title="Shop", headers=_PAGE),
            "192.0.2.20": Reply(403, "Forbidden", "403 Forbidden", ms=28),
            "api.example.com": Reply(401, "Unauthorized", "API"),
            "192.0.2.30": BAD_CERTIFICATE,
            "192.0.2.31": TIMEOUT,
            "careers.example.com": Reply(302, "Found", "", headers=_REDIRECT, ip="203.0.113.40"),
            "192.0.2.40": TIMEOUT,
            "sso.example.com": Reply(title="Sign in", ip="203.0.113.50"),
            ("sso.example.com", "192.0.2.50"): Reply(302, "Found", "", headers=_REDIRECT),
            "192.0.2.51": REFUSED,
            "docs.example.com": Reply(title="Documents", ip="192.0.2.60"),
            "billing.example.com": Reply(title="Billing", ip="203.0.113.70"),
            "media.example.com": Reply(404, "Not Found", "Not found", ip="203.0.113.110"),
            "192.0.2.60": RESET,
            "198.51.100.70": TIMEOUT,
            "2001:db8::70": TIMEOUT,
            "legacy.example.com": Reply(503, "Service Unavailable", "Maintenance"),
            "192.0.2.90": Reply(200, "OK", "Welcome to nginx!"),
            "192.0.2.95": TIMEOUT,
            "192.0.2.100": REFUSED,
            "192.0.2.110": TIMEOUT,
        }
    )


class SampleRunner(FakeRunner):
    """nslookup answers with the CNAME of the Cloud WAF for most applications."""

    def __init__(self) -> None:
        super().__init__({"status.example.com": "Non-existent domain"})

    def run(self, argv, timeout_s, cancel):
        plain = super().run(argv, timeout_s, cancel)
        domain = self.domains[-1] if not cancel.is_set() else ""
        if domain in ("status.example.com", "legacy.example.com") or plain.cancelled:
            return plain
        last, addresses, between = _CHAINS.get(domain, (CWAF, "203.0.113.10", ()))
        word = "Addresses" if "\n" in addresses else "Address"
        text = f"{WIN_HEADER}\nName:    {last}\n{word}:  {addresses}\n"
        if last != domain:
            text += f"Aliases:  {'\n          '.join((domain, *between))}\n"
        return CommandOutput(text, "", 0)


def logo(text: str, color: str, width: int = 480) -> bytes:
    image = QImage(width, 140, QImage.Format.Format_ARGB32)
    image.fill(QColor(color))
    painter = QPainter(image)
    painter.setPen(QColor("white"))
    font = QFont("Arial")
    font.setPixelSize(54)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(image.rect(), Qt.AlignmentFlag.AlignCenter, text)
    painter.end()
    buffer = QBuffer()
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


def sample_context(folder, curl: FakeCurl | None = None) -> AppContext:
    hosts = folder / "hosts"
    hosts.write_text("127.0.0.1 localhost\n", "utf-8")
    curl, runner = curl or fake_curl(), SampleRunner()
    return AppContext(
        StorageService(folder / "store", remember_location=False),
        lambda: NslookupResolver(runner, system="win32", executable="nslookup"),
        HostsLocation("Windows 11", hosts),
        probe_factory=lambda: fake_probe(curl),
    )


def sample_profile(context: AppContext, more: int = 0, language: str = "en"):
    profile = context.direct.create("Example Rollout 2026")
    profile.description = "Synthetic data"
    profile.environment = "Production"
    profile.applications = applications(more)
    profile.settings.interval_ms = 100
    profile.settings.retries = 0
    profile.settings.workers = 4
    profile.settings.network = "Office network, outside the data centre"
    report = profile.report
    report.customer, report.provider = "Example Corporation", "Sample Security Services"
    report.customer_logo = context.logos.save(logo("EXAMPLE", "#334155"))
    report.provider_logo = context.logos.save(logo("SAMPLE", "#1D4E89"))
    report.prepared_by, report.language = "Alex Sample", language
    report.period, report.utc_offset = "December 2026", 420
    if language == "th":
        report.title = "รายงานผลการตรวจสอบการเข้าถึง Origin โดยตรง"
    context.direct.save(profile)
    if not any(o.profile.name == CUSTOM for o in context.profiles.overview()):
        customer = context.profiles.create(CUSTOM)
        values = {
            "provider": "", "logo": context.logos.save(logo("E", "#7C3AED", 140)),
            "cnames": "*.edge.example.net  Example CDN",
        }  # fmt: skip
        context.analyses.create_configuration(CloudWafAnalyzer.id, customer.id, CUSTOM, values)
    return profile


def run_plan(context: AppContext, plan) -> DirectInspection:
    """Run an inspection to its end."""
    ended: list[DirectInspection] = []
    loop = QEventLoop()
    runs = context.direct_runs

    def keep(inspection: DirectInspection) -> None:
        ended.append(inspection)
        loop.quit()

    runs.finished.connect(keep)
    try:
        started = time.monotonic()
        runs.start(plan, authorized=True)
        while not ended and time.monotonic() - started < 60:
            loop.processEvents(QEventLoop.ProcessEventsFlag.WaitForMoreEvents, 50)
    finally:
        runs.finished.disconnect(keep)
    return ended[0]


def sample_inspection(context: AppContext, profile) -> tuple[DirectInspection, DirectInspection]:
    """An inspection with a manual assessment, and a reviewed retest of two applications."""
    service = context.direct
    full = run_plan(context, context.direct_planner.plan(profile))
    service.assess(
        full.id, [(1, APP_LEVEL)], Assessment.REVIEW, Remediation.PENDING,
        "The 403 page belongs to the load balancer. The owner checks which system answers.",
        "Page title and Server header of both responses.", "", "Alex Sample",
    )  # fmt: skip
    service.assess(
        full.id, [(0, APP_LEVEL)], None, Remediation.OPEN,
        "The first origin serves the same page as the public address.", "",
        "Restrict 192.0.2.10 to the addresses of the Cloud WAF.", "Alex Sample",
    )  # fmt: skip
    retest = run_plan(context, context.direct_planner.plan_retest(profile, full, [0, 1]))
    service.assess(
        retest.id, [(1, APP_LEVEL)], Assessment.OBSERVED, Remediation.UNDER_REVIEW,
        "Still answers with 403.", "", "", "Alex Sample",
    )  # fmt: skip
    return full, retest
