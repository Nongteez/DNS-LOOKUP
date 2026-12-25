"""Render every page in both themes with synthetic data, for visual review.

Usage: python scripts/screenshots.py OUTPUT_FOLDER [light|dark]
Without a theme both are rendered; two processes with one theme each are faster.
No DNS query is sent: a fake runner returns fixed answers for example domains.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from tests.conftest import FakeRunner  # noqa: E402

from waf_dns_inspector.app import AppContext  # noqa: E402
from waf_dns_inspector.core.dns_resolver import NslookupResolver  # noqa: E402
from waf_dns_inspector.models.profile import ExecutionSettings  # noqa: E402
from waf_dns_inspector.models.resolver import (  # noqa: E402
    PUBLIC_RESOLVERS,
    SYSTEM,
    AddressUse,
    DnsConfig,
    DnsMode,
    ResolverChoice,
)
from waf_dns_inspector.services.storage_service import StorageService  # noqa: E402
from waf_dns_inspector.ui.dialogs.base import NameDialog  # noqa: E402
from waf_dns_inspector.ui.dialogs.compare_dialog import CompareDialog  # noqa: E402
from waf_dns_inspector.ui.dialogs.import_dialog import ImportDialog  # noqa: E402
from waf_dns_inspector.ui.dialogs.resolver_dialog import (  # noqa: E402
    CustomDnsDialog,
    ResolverForm,
    confirm_public_dns,
)
from waf_dns_inspector.ui.dialogs.storage_dialog import StorageDialog  # noqa: E402
from waf_dns_inspector.ui.main_window import HISTORY, PROFILES, SETTINGS, MainWindow  # noqa: E402
from waf_dns_inspector.ui.themes.theme import theme  # noqa: E402

NAMES = ("portal", "medical", "careers", "sso", "api", "cdn", "erp", "vpn", "mail", "docs", "crm",
         "assets", "billing", "reports", "status")  # fmt: skip


def main() -> None:
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    storage = StorageService(Path(folder.name) / "s", remember_location=False)
    runner = FakeRunner()
    context = AppContext(
        storage, lambda: NslookupResolver(runner, system="win32", executable="nslookup")
    )
    theme().apply("light")
    window = MainWindow(context)
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.show()

    def shot(name: str, widget=None) -> None:
        QTest.qWait(120)
        (widget or window).grab().save(str(out / f"{name}.png"))

    def modal_shot(name: str) -> None:
        dialog = QApplication.activeModalWidget()
        dialog.grab().save(str(out / f"{name}.png"))
        dialog.reject()

    def finish() -> None:
        while context.inspections.is_running:
            QTest.qWait(10)
        QTest.qWait(20)

    shot("01-empty")
    for name in ("Head office", "Regional sites"):
        context.profiles.create(name)
    profile = context.profiles.create("Example Internal WAF")
    profile.domain_text = "\n".join(f"{n}.example.com" for n in NAMES)
    profile.subnet_text = "10.0.14.0/24  Primary\n10.0.18.0/24  Secondary"
    profile.settings = ExecutionSettings(0, 5, 1, 0, 0)
    context.profiles.save(profile)
    runner.answers = {
        "careers.example.com": ["10.0.15.21"],
        "cdn.example.com": ["10.0.14.43", "10.0.15.21"],
        "vpn.example.com": "Non-existent domain",
        "crm.example.com": "Server failed",
        "sso.example.com": ["10.0.18.25"],
    }
    first = context.inspections.start(profile)
    finish()
    runner.answers |= {"careers.example.com": ["10.0.14.9"], "docs.example.com": ["192.0.2.8"]}
    profile.domain_text = profile.domain_text.replace("status.", "new.")
    second = context.inspections.start(profile)
    finish()
    profile.domain_text += "\nPORTAL.example.com\nhttps://bad.example.com/x"
    profile.settings = ExecutionSettings()
    context.profiles.save(profile)
    lab = context.resolvers.save("Example branch", "192.0.2.53", "192.0.2.54")
    several = context.profiles.create("Example comparison")
    several.domain_text = profile.domain_text
    several.subnet_text = profile.subnet_text
    several.settings = ExecutionSettings(0, 5, 1, 0, 0)
    several.dns = DnsConfig(
        DnsMode.COMPARE,
        (
            ResolverChoice(SYSTEM),
            ResolverChoice(PUBLIC_RESOLVERS[0]),
            ResolverChoice(lab, AddressUse.BOTH),
        ),
    )
    context.profiles.save(several)
    for name in ("portal", "medical", "erp", "api"):
        runner.answers[f"{name}.example.com", "1.1.1.1"] = "Non-existent domain"
    runner.answers["billing.example.com", "192.0.2.54"] = ["203.0.113.9"]
    runner.answers["assets.example.com", "1.1.1.1"] = ["203.0.113.20", "203.0.113.21"]
    compared = context.inspections.start(several, public_confirmed=True)
    finish()
    plain = context.profiles.create("Example DNS only")
    plain.domain_text = "\n".join(f"{n}.example.com" for n in NAMES)
    plain.settings = ExecutionSettings(0, 5, 1, 0, 0)
    context.profiles.save(plain)
    dns_only = context.inspections.start(plain)
    finish()
    sample = Path(folder.name) / "hosts.csv"
    sample.write_text("No,Host,Owner\n1,a.example.com,Jo\n2,bad host,Al\n3,a.example.com,Al\n")

    for mode in sys.argv[2:3] or ("light", "dark"):
        theme().apply(mode)
        window.resize(1280, 820)
        window.navigate(PROFILES)
        shot(f"{mode}-profiles")
        window.open_profile(profile.id)
        shot(f"{mode}-configuration")
        window.workspace.show_session(second)
        shot(f"{mode}-results")
        results = window.workspace.results
        results.table.selectRow(5)
        results._open_details()
        shot(f"{mode}-details")
        results.close_details()
        window.open_profile(several.id)
        window.workspace.show_tab(0)
        shot(f"{mode}-resolvers")
        window.workspace.show_session(compared)
        shot(f"{mode}-comparison")
        results.comparison_table.setCurrentIndex(results.comparison_filter.index(1, 3))
        results._open_details()
        shot(f"{mode}-comparison-details")
        results.close_details()
        results.lookups_button.click()
        shot(f"{mode}-comparison-lookups")
        window.open_profile(plain.id)
        shot(f"{mode}-dns-only-configuration")
        window.workspace.show_session(dns_only)
        results.table.selectRow(7)
        shot(f"{mode}-dns-only")
        results.table.selectRow(5)
        results._open_details()
        shot(f"{mode}-dns-only-details")
        results.close_details()
        window.navigate(HISTORY)
        window.history.table.selectRow(0)
        shot(f"{mode}-history")
        window.navigate(SETTINGS)
        window.settings.folder.setText("C:/Users/you/Documents/WAF DNS Inspector")
        shot(f"{mode}-settings")
        dialogs = {
            "new": NameDialog(window, "New profile", "Create Profile", context.profiles.create),
            "import": ImportDialog(window, sample, has_existing=True),
            "compare": CompareDialog(window, context.history.compare(first.id, second.id)),
            "storage": StorageDialog(Path("C:/Users/you/OneDrive/Desktop/WAF DNS Inspector")),
        }
        dialogs["custom-dns"] = CustomDnsDialog(window, context.resolvers)
        dialogs["custom-form"] = ResolverForm(window, context.resolvers, lab)
        QTimer.singleShot(0, lambda m=mode: modal_shot(f"{m}-dialog-public"))
        confirm_public_dns(window, 12, several.dns.public_targets)
        for name, dialog in dialogs.items():
            dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
            dialog.show()
            QTest.qWait(150)
            shot(f"{mode}-dialog-{name}", dialog)
            dialog.close()
    window.resize(1000, 640)
    window.open_profile(profile.id)
    window.workspace.configuration.advanced_button.click()
    shot(f"{mode}-small-configuration")
    window.open_profile(several.id)
    window.workspace.show_session(compared)
    shot(f"{mode}-small-comparison")
    window.workspace.results.lookups_button.click()
    shot(f"{mode}-small-lookups")
    window.workspace.show_tab(0)
    shot(f"{mode}-small-resolvers")
    window.navigate(HISTORY)
    shot(f"{mode}-small-history")
    window.open_profile(plain.id, dns_only)
    shot(f"{mode}-small-dns-only")
    window.open_profile(profile.id)
    runner.delay = 0.4
    context.inspections.start(profile)
    window.workspace.show_session(context.inspections.session)
    window.workspace._update_controls()
    QTest.qWait(1500)
    shot(f"{mode}-small-running")
    context.inspections.cancel()
    finish()
    window.close()
    context.close()


main()
