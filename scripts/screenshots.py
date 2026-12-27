"""Render every page in both themes with synthetic data, for visual review.

Usage: python scripts/screenshots.py OUTPUT_FOLDER [light|dark [hosts]]
With `hosts` only the Hosts File page is rendered. Without a theme both are rendered; two
processes with one theme each are faster.
No DNS query is sent: a fake runner returns fixed answers for example domains.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from tests.conftest import FakeRunner  # noqa: E402
from tests.fixtures import WIN_HEADER  # noqa: E402

from dns_inspector.app import AppContext  # noqa: E402
from dns_inspector.core.dns_resolver import NslookupResolver  # noqa: E402
from dns_inspector.core.validators import analyze_domains  # noqa: E402
from dns_inspector.models.profile import ExecutionSettings  # noqa: E402
from dns_inspector.models.resolver import (  # noqa: E402
    PUBLIC_RESOLVERS,
    SYSTEM,
    AddressUse,
    DnsConfig,
    DnsMode,
    ResolverChoice,
)
from dns_inspector.platform.command_runner import CommandOutput  # noqa: E402
from dns_inspector.platform.hosts_file import HostsLocation  # noqa: E402
from dns_inspector.services.storage_service import StorageService  # noqa: E402
from dns_inspector.ui.components.inspection_status import DetailsPopover  # noqa: E402
from dns_inspector.ui.dialogs.base import NameDialog  # noqa: E402
from dns_inspector.ui.dialogs.compare_dialog import (  # noqa: E402
    AnalysisCompareDialog,
    CompareDialog,
)
from dns_inspector.ui.dialogs.import_dialog import ImportDialog, domain_import  # noqa: E402
from dns_inspector.ui.dialogs.resolver_dialog import (  # noqa: E402
    CustomDnsDialog,
    ResolverForm,
    confirm_public_dns,
)
from dns_inspector.ui.dialogs.review_dialog import ReviewDialog  # noqa: E402
from dns_inspector.ui.dialogs.storage_dialog import StorageDialog  # noqa: E402
from dns_inspector.ui.main_window import (  # noqa: E402
    HISTORY,
    PROFILES,
    SETTINGS,
    MainWindow,
)
from dns_inspector.ui.main_window import HOSTS as HOSTS_PAGE  # noqa: E402
from dns_inspector.ui.themes.theme import theme  # noqa: E402


class Clipboard:
    text = staticmethod(lambda: "")

    def setText(self, text: str) -> None:
        self.text = lambda: text


clipboard = Clipboard()
NAMES = ("portal", "medical", "careers", "sso", "api", "cdn", "erp", "vpn", "mail", "docs", "crm",
         "assets", "billing", "reports", "status")  # fmt: skip


HOSTS = """# Synthetic Hosts file
127.0.0.1       localhost
::1             localhost
192.0.2.10      portal.example.com portal-admin.example.com   # test server
192.0.2.10      portal.example.com
192.0.2.20      sso.example.com
192.0.2.21      sso.example.com   # second address
# 192.0.2.30    docs.example.com   # switched off
2001:db8::15    api.example.com
not-an-address  crm.example.com
"""


def alias(domain: str, target: str, address: str) -> CommandOutput:
    """An answer with a CNAME record."""
    text = f"{WIN_HEADER}\nName:    {target}\nAddress:  {address}\nAliases:  {domain}\n"
    return CommandOutput(text, "", 0)


def main() -> None:
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    storage = StorageService(Path(folder.name) / "s", remember_location=False)
    runner = FakeRunner()
    hosts = Path(folder.name) / "hosts"
    hosts.write_text(HOSTS, "utf-8")
    context = AppContext(
        storage,
        lambda: NslookupResolver(runner, system="win32", executable="nslookup"),
        HostsLocation("Windows 11", hosts),
    )
    theme().apply("light")
    window = MainWindow(context)
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.show()

    def shot(name: str, widget=None) -> None:
        window._toast.hide()
        QTest.qWait(60)
        (widget or window).grab().save(str(out / f"{name}.png"))

    def popover_shot(name: str) -> None:
        """A popover is a window of its own, so it is drawn over the page here."""
        results = window.workspace.results
        results.show_inspection_details()
        QTest.qWait(80)
        popover = window.findChild(DetailsPopover)
        button = results.status_row.details_button
        place = button.mapTo(window, button.rect().bottomRight())
        page, front = window.grab(), popover.grab()
        painter = QPainter(page)
        painter.drawPixmap(place.x() - popover.width(), place.y() + 4, front)
        painter.end()
        page.save(str(out / f"{name}.png"))
        popover.close()

    def modal_shot(name: str) -> None:
        dialog = QApplication.activeModalWidget()
        dialog.grab().save(str(out / f"{name}.png"))
        dialog.reject()

    def finish() -> None:
        while context.inspections.is_running:
            QTest.qWait(10)
        QTest.qWait(20)

    def hosts_shots(mode: str) -> None:
        page = window.hosts
        theme().apply(mode)
        window.resize(1280, 820)
        window.navigate(HOSTS_PAGE)
        QTest.qWait(200)
        shot(f"{mode}-hosts")
        page.table.select_block([0, 1], [3])
        QGuiApplication.clipboard = lambda: clipboard  # the real one belongs to the user
        page.add_entry()
        clipboard.setText("192.0.2.61\tapp.example.com\n192.0.2.62\tuat.example.com\tpasted")
        page.paste()
        page.table.go_to(2, 3)
        page.toggle_entries()
        page.add_entry()
        page.model.cell_edited.emit(page.model.rows[-1].line, "address", "192.0.2.999")
        page.table.go_to(9, 5)
        page.table.setFocus()
        shot(f"{mode}-hosts-edited")
        window.resize(1000, 640)
        shot(f"{mode}-small-hosts")
        window.resize(1280, 820)
        page.show_view(1)
        shot(f"{mode}-hosts-raw")
        page.show_view(0)
        lines = page.document.text
        page.forget_changes()
        page.backup()
        QTest.qWait(150)
        page.document.type_text(lines.replace("192.0.2.999", "192.0.2.63\tdev.example.com"))
        page.refresh()
        page._parse()
        page.save()
        while page.saving:
            QTest.qWait(20)
        old = context.hosts.backups.folder / "hosts_2026-03-02_101500_000000.txt"
        old.write_text("127.0.0.1 localhost\n192.0.2.10 portal.example.com\n", "utf-8")
        page.show_view(2)
        while len(page.history.model.rows) < 3:
            QTest.qWait(20)
        QTest.qWait(200)
        shot(f"{mode}-backups")
        window.resize(1000, 640)
        shot(f"{mode}-small-backups")
        window.resize(1280, 820)
        page.history.table.selectRow(2)
        page.history.preview.search.setText("example")
        QTest.qWait(250)
        shot(f"{mode}-backup-older")
        page.history.table.selectRow(1)
        page.history.preview.search.clear()
        page.history.preview.show_mode(1)
        QTest.qWait(250)
        shot(f"{mode}-backup-parsed")
        page.history.preview.show_mode(0)
        backup = page.history.selected
        for name, run in (("compare", page.compare_backup), ("restore", page.prepare_restore)):
            seen = []

            def grab(name=name, seen=seen) -> None:
                dialog = QApplication.activeModalWidget()
                if dialog is None:
                    QTimer.singleShot(30, grab)
                    return
                QTest.qWait(80)
                dialog.grab().save(str(out / f"{mode}-backup-{name}.png"))
                seen.append(1)
                dialog.reject()

            QTimer.singleShot(0, grab)
            run(backup)
            while not seen:
                QTest.qWait(20)
        page.show_view(0)
        hosts.write_text(HOSTS, "utf-8")
        for path in context.hosts.backups.folder.iterdir():
            path.unlink()
        page.read_again()
        QTest.qWait(200)

    if sys.argv[3:4] == ["hosts"]:
        for mode in (sys.argv[2],):
            hosts_shots(mode)
        window.close()
        context.close()
        return
    shot("01-empty")
    for name in ("Head office", "Regional sites"):
        context.profiles.create(name)
    profile = context.profiles.create("Example Internal WAF")
    profile.domain_text = "\n".join(f"{n}.example.com" for n in NAMES)
    profile.settings = ExecutionSettings(0, 5, 1, 0, 0)
    context.profiles.save(profile)
    runner.answers = {
        "careers.example.com": ["10.0.15.21"],
        "cdn.example.com": ["10.0.14.43", "10.0.15.21"],
        "vpn.example.com": "Non-existent domain",
        "crm.example.com": "Server failed",
        "sso.example.com": ["10.0.18.25"],
        "assets.example.com": alias("assets.example.com", "a1.waf.example.net", "203.0.113.9"),
        "api.example.com": alias("api.example.com", "b2.waf.example.net", "192.0.2.77"),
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
    long_name = "a-very-long-service-name.internal-applications.regional-office"
    longest = context.profiles.create("Example long values")
    longest.domain_text = f"{long_name}.example.com\nshort.example.com\nold.example.com"
    longest.settings = ExecutionSettings(0, 5, 1, 0, 0)
    context.profiles.save(longest)
    runner.answers |= {
        f"{long_name}.example.com": alias(
            f"{long_name}.example.com",
            "edge-0123456789abcdef.eu-central.long-provider-zone.waf.example.net",
            "2001:db8:1234:5678:9abc:def0:1234:5678",
        ),
        "old.example.com": "Non-existent domain",
    }
    lengthy = context.inspections.start(longest)
    finish()
    sample = Path(folder.name) / "hosts.csv"
    sample.write_text("No,Host,Owner\n1,a.example.com,Jo\n2,bad host,Al\n3,a.example.com,Al\n")

    rules = {"addresses": "10.0.14.0/24  Primary\n10.0.18.0/24  Secondary"}
    subnets = context.analyses.create_configuration("internal_waf", None, "Head office", rules)
    old_analysis = context.analyses.apply(first.id, subnets)
    analysis = context.analyses.apply(second.id, subnets)
    context.analyses.apply(compared.id, subnets)
    reference = context.analyses.create_configuration(
        "radware_cwaf",
        profile.id,
        "Example reference",
        {
            "cnames": "*.waf.example.net  Service pattern",
            "addresses": "203.0.113.0/24  Example range",
            "source": "Example onboarding document",
            "updated": "2026-01-15",
        },
    )
    cloud = context.analyses.apply(second.id, reference)
    long_cloud = context.analyses.apply(lengthy.id, reference)
    ranges = {"addresses": "203.0.113.0/24  Partner\n10.0.15.0/24  Data centre"}
    partner = context.analyses.create_configuration("custom_cidr", profile.id, "Partner", ranges)

    for mode in sys.argv[2:3] or ("light", "dark"):
        theme().apply(mode)
        window.resize(1280, 820)
        window.navigate(PROFILES)
        shot(f"{mode}-profiles")
        window.open_profile(profile.id)
        shot(f"{mode}-configuration")
        config = window.workspace.configuration
        config.dedupe.setChecked(False)
        config.resolvers.rows["google"].check.setChecked(True)
        config.resolvers.rows["quad9"].check.setChecked(True)
        shot(f"{mode}-configuration-several")
        window.resize(1920, 1040)
        shot(f"{mode}-large-configuration")
        window.resize(1000, 640)
        shot(f"{mode}-small-configuration-several")
        config.side_area.verticalScrollBar().setValue(10_000)
        shot(f"{mode}-small-configuration-end")
        window.resize(1280, 820)
        config.dedupe.setChecked(True)
        for key in ("google", "quad9"):
            config.resolvers.rows[key].check.setChecked(False)
        window.workspace.show_session(second)
        shot(f"{mode}-results")
        results = window.workspace.results
        results.dns.table.selectRow(5)
        results.dns.open_details()
        shot(f"{mode}-details")
        results.dns.table.selectRow(0)
        shot(f"{mode}-details-override")
        results.dns.table.selectRow(5)
        popover_shot(f"{mode}-results-popover")
        results.dns.close_details()
        window.workspace.show_session(second, analysis)
        shot(f"{mode}-internal-waf")
        popover_shot(f"{mode}-internal-waf-popover")
        view = results.current_view
        view.table.selectRow(5)
        view.open_details()
        shot(f"{mode}-internal-waf-details")
        view.close_details()
        window.workspace.show_session(second, cloud)
        shot(f"{mode}-radware")
        results.show_module("custom_cidr")
        shot(f"{mode}-custom-empty")
        panel = results.current_view.panel
        panel.choose("preset:cloudflare")
        shot(f"{mode}-custom-preset")
        panel.selector.showPopup()
        shot(f"{mode}-reference-list", panel.selector.view().window())
        panel.selector.hidePopup()
        panel.choose("")
        panel.editors["cnames"].setPlainText("*.example.net")
        shot(f"{mode}-manual-rules")
        window.workspace.show_session(second, context.analyses.apply(second.id, partner))
        shot(f"{mode}-custom")
        window.resize(1920, 1040)
        shot(f"{mode}-large-custom")
        results.show_module("radware_cwaf")
        shot(f"{mode}-large-radware")
        results.show_view(0)
        shot(f"{mode}-large-results")
        window.resize(1280, 820)
        window.workspace.show_session(lengthy, long_cloud)
        results.current_view.table.selectRow(0)
        results.current_view.open_details()
        shot(f"{mode}-long-values")
        results.current_view.close_details()
        results.show_module("dns_comparison")
        window.open_session(second)
        results.show_module("dns_comparison")
        results.show_module("dns_comparison")
        shot(f"{mode}-comparison-empty")
        window.open_profile(several.id)
        window.workspace.show_tab(0)
        shot(f"{mode}-resolvers")
        window.workspace.show_session(compared)
        shot(f"{mode}-compared-results")
        results.show_module("side_by_side")
        shot(f"{mode}-side-by-side")
        view = results.current_view
        view.table.selectRow(0)
        view.open_details()
        shot(f"{mode}-side-by-side-details")
        view.close_details()
        results.show_module("dns_comparison")
        shot(f"{mode}-comparison")
        popover_shot(f"{mode}-comparison-popover")
        view = results.current_view
        view.table.setCurrentIndex(view.filter.index(1, 3))
        view.open_details()
        shot(f"{mode}-comparison-details")
        view.close_details()
        results.show_module("internal_waf")
        shot(f"{mode}-internal-waf-compared")
        window.navigate(HISTORY)
        window.history.table.selectRow(0)
        shot(f"{mode}-history")
        hosts_shots(mode)
        window.navigate(SETTINGS)
        window.settings.folder.setText("C:/Users/you/Documents/DNS Inspector")
        shot(f"{mode}-settings")
        dialogs = {
            "new": NameDialog(window, "New profile", "Create Profile", context.profiles.create),
            "import": ImportDialog(window, sample, domain_import(), has_existing=True),
            "compare": CompareDialog(window, context.history.compare(first.id, second.id)),
            "compare-analyses": AnalysisCompareDialog(
                window, context.analyses.compare(old_analysis, analysis)
            ),
            "storage": StorageDialog(Path("C:/Users/you/OneDrive/Desktop/DNS Inspector")),
        }
        dialogs["custom-dns"] = CustomDnsDialog(window, context.resolvers, context.logos)
        dialogs["review"] = ReviewDialog(
            window,
            analyze_domains("https://portal.example.com:8443/login\nportal.example.com\nbad one"),
            remove_duplicates=True,
        )
        dialogs["custom-form"] = ResolverForm(window, context.resolvers, context.logos, lab)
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
    shot(f"{mode}-small-configuration")
    window.open_profile(several.id)
    window.workspace.show_session(compared)
    shot(f"{mode}-small-results")
    window.workspace.results.show_module("side_by_side")
    shot(f"{mode}-small-side-by-side")
    window.workspace.results.show_module("dns_comparison")
    shot(f"{mode}-small-comparison")
    window.workspace.show_tab(0)
    shot(f"{mode}-small-resolvers")
    window.navigate(HISTORY)
    shot(f"{mode}-small-history")
    window.open_session(second, cloud)
    shot(f"{mode}-small-radware")
    popover_shot(f"{mode}-small-popover")
    window.open_session(second, analysis)
    shot(f"{mode}-small-internal-waf")
    window.open_profile(profile.id)
    runner.delay = 0.4
    context.inspections.start(profile)
    window.workspace.show_session(context.inspections.session)
    window.workspace._update_controls()
    QTest.qWait(1500)
    shot(f"{mode}-small-running")
    context.inspections.cancel()
    finish()
    window.workspace.show_session(context.history.list(profile.id)[0])
    shot(f"{mode}-small-cancelled")
    window.close()
    context.close()


main()
