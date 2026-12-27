"""Render the Direct Access pages with synthetic data. Nothing is sent and no file is read.

Usage: python scripts/direct_screenshots.py OUTPUT_FOLDER [light|dark]
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QWidget
from tests.direct_sample import sample_context, sample_inspection, sample_profile

from dns_inspector.app import AppContext
from dns_inspector.models.direct_access import Application
from dns_inspector.ui.direct.page import (
    CONFIGURATION,
    HISTORY,
    LOGS,
    OVERVIEW,
    REPORTS,
    RESULTS,
    RETEST,
)
from dns_inspector.ui.main_window import DIRECT, MainWindow
from dns_inspector.ui.themes.theme import theme
from dns_inspector.workers.task import finish_background_work

SIZES = {"wide": (1360, 860), "small": (1000, 640)}
CSV = """Application,Hostname,Origin IPs,Port,Owner,Remark
Portal,portal.example.com,"192.0.2.10, 192.0.2.11",443,Web,
Shop,shop.example.com,192.0.2.20,443,Sales,Old server
Broken,not a domain,192.0.2.300,99999,IT,
"""


def main() -> None:
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    context: AppContext = sample_context(Path(folder.name))
    profile = sample_profile(context)
    sample_inspection(context, profile)
    context.direct.create("Second Example")
    table = Path(folder.name) / "applications.csv"
    table.write_text(CSV, "utf-8")

    def settle() -> None:
        for _ in range(4):
            finish_background_work()
            app.processEvents()

    for mode in sys.argv[2:3] or ("light", "dark"):
        theme().apply(mode)
        window = MainWindow(context)
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        window.show()
        page, space = window.direct, window.direct.workspace

        def shot(name: str, widget: QWidget | None = None, mode=mode, window=window) -> None:
            settle()
            (widget or window).grab().save(str(out / f"{mode}-{name}.png"))

        def dialog(name: str, open_it) -> None:
            def grab() -> None:
                shown = QApplication.activeModalWidget()
                if shown is None:
                    return
                shot(name, shown)
                shown.reject()

            QTimer.singleShot(150, grab)
            open_it()

        for size, (width, height) in SIZES.items():
            window.resize(width, height)
            page.show_list()
            window.navigate(DIRECT)
            shot(f"{size}-profiles")
            page.open(profile.id)
            settle()
            configuration = space.configuration
            shot(f"{size}-configuration")
            for part, name in ((1, "settings"), (2, "profile-details")):
                configuration.show_part(part)
                shot(f"{size}-{name}")
            configuration.show_part(0)
            for tab, name in (
                (OVERVIEW, "overview"), (RESULTS, "results"), (RETEST, "retest"),
                (LOGS, "logs"), (HISTORY, "history"), (REPORTS, "reports"),
            ):  # fmt: skip
                space.show_tab(tab)
                settle()
                if tab == RESULTS:
                    space.results.tree.expandAll()
                    shot(f"{size}-results-list")
                    space.results.open_application(0)
                elif tab == RETEST:
                    space.retest.table.selectRow(0)
                elif tab == LOGS:
                    space.logs.open_place(0, 0)
                elif tab == HISTORY:
                    space.history.table.selectRow(1)
                shot(f"{size}-{name}")
                if tab == RESULTS:
                    details_shots(space, lambda n, w=None, s=size: shot(f"{s}-{n}", w), settle)
        window.resize(*SIZES["wide"])
        space.show_tab(CONFIGURATION)
        inventory = space.configuration.inventory
        kept = list(inventory.applications)
        inventory._store([*kept, Application("Broken", "not a domain", "192.0.2.300")])
        shot("invalid-row")
        dialog("preflight", space.run)
        inventory._store(kept)
        dialog("import", lambda i=inventory: i.import_file(table))
        space.show_tab(RESULTS)
        settle()
        space.results.open_application(0)
        dialog("assess", space.results.assess)
        first, second = context.direct.inspections(profile.id)[:2]
        space.show_tab(HISTORY)
        space.history.table.selectAll()
        dialog("compare", lambda: compare(space, context, first.id, second.id))  # noqa: B023
        space.close_profile()
        window.close()
    context.close()


def details_shots(space, shot, settle) -> None:
    """Every tool of one application, its raw output, and the filters."""
    results, details = space.results, space.results.details
    for tab, name in ((1, "dns"), (2, "normal"), (3, "direct"), (4, "assessment")):
        details.show_tab(tab)
        shot(f"details-{name}")
    details.show_tab(3)
    details.show_raw(True)
    details.log.find.setText("resolve")
    shot("details-raw")
    details.show_raw(False)
    details.set_wide(True)
    details.show_tab(1)
    shot("details-wide")
    results.close_details()
    details.show_tab(0)
    results.filters.choose({"route": {"other_provider", "not_routed"}})
    shot("filter-route")
    results.filters.choose({"direct": {"4xx", "timeout"}})
    shot("filter-response")
    menu = results.filter_button.menu()
    menu.popup(results.filter_button.mapToGlobal(results.filter_button.rect().bottomLeft()))
    settle()
    shot("filter-menu", menu)
    menu.hide()
    results.clear_filters()
    results.select_shown()
    shot("selection")
    results.clear_selection()


def compare(space, context: AppContext, first: str, second: str) -> None:
    from dns_inspector.ui.direct.history import CompareDialog

    CompareDialog(space, *context.direct.compare(first, second)).exec()


if __name__ == "__main__":
    main()
