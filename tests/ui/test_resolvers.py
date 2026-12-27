"""Resolver selection, consent for public DNS and the comparison view."""

import sys
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QWheelEvent
from PySide6.QtWidgets import QApplication

from dns_inspector.analysis.dns_comparison import Difference
from dns_inspector.models.lookup_result import LookupState
from dns_inspector.models.resolver import (
    PUBLIC_RESOLVERS,
    SYSTEM,
    AddressUse,
    DnsConfig,
    DnsMode,
    ResolverChoice,
)
from dns_inspector.services.settings_service import SettingsService
from dns_inspector.ui.components import provider_logo
from dns_inspector.ui.components.provider_logo import LogoImages, ProviderLogo
from dns_inspector.ui.dialogs.resolver_dialog import CustomDnsDialog, ResolverForm
from dns_inspector.ui.pages.workspace_page import CONFIGURATION, RESULTS
from dns_inspector.ui.table_models.comparison_model import FIRST_TARGET
from tests.ui.test_app import answer_dialog, press, run_all


@pytest.fixture
def lab(context):
    return context.resolvers.save("Lab", "192.0.2.53", "192.0.2.54")


@pytest.fixture
def page(window, lab, profile):
    window.open_profile(profile.id)
    return window.workspace.configuration


def row(page, name):
    return next(r for r in page.resolvers.rows.values() if r.resolver.name == name)


def choose(page, *names):
    """Select exactly these resolvers."""
    for item in page.resolvers.rows.values():
        item.check.setChecked(item.resolver.name in names)


def chosen(page):
    return [c.resolver.name for c in page.resolvers.config().choices]


def compare_with_lab(page):
    choose(page, "System default", "Lab")


def test_resolver_choice_is_saved_per_profile(window, context, page, profile):
    assert chosen(page) == ["System default"]
    assert page.public_note.isHidden()
    choose(page, "Quad9")
    row(page, "Quad9").address.set_use(AddressUse.SECONDARY)
    assert page.preview.commands[0].startswith("nslookup ")
    assert page.preview.commands[0].endswith("149.112.112.112")
    assert not page.public_note.isHidden() and "Quad9" in page.public_note.toolTip()
    assert "may receive internal domain names" in page.public_note.text.text()
    other = context.profiles.create("Other")
    window.open_profile(other.id)
    assert chosen(page) == ["System default"]
    window.open_profile(profile.id)
    assert chosen(page) == ["Quad9"]
    assert row(page, "Quad9").address.use is AddressUse.SECONDARY


def test_mode_follows_from_the_selection(window, context, page):
    assert page.resolvers.config().mode is DnsMode.SINGLE
    assert page.mode_title.text() == "Single resolver"
    choose(page, "System default", "Lab")
    config = page.resolvers.config()
    assert config.mode is DnsMode.COMPARE and page.mode_title.text() == "Resolver comparison"
    assert [t.server for t in config.targets] == ["", "192.0.2.53"]
    assert page.mode_count.text() == "2 resolvers selected"
    assert page.mode_lookups.text() == "12 lookups"
    row(page, "Lab").address.set_use(AddressUse.BOTH)
    assert len(page.resolvers.config().targets) == 3
    # Outside Windows, nslookup needs one command for IPv4 and one for IPv6.
    assert len(page.preview.commands) == (3 if sys.platform == "win32" else 6)
    assert page.mode_count.text() == "2 resolvers selected, 3 servers"
    assert page.overview["Planned lookups"].text() == "18"
    choose(page, "Lab")  # both addresses of one resolver are still a comparison
    assert page.resolvers.config().mode is DnsMode.COMPARE


def test_nothing_selected_cannot_run(window, context, page, profile):
    choose(page)
    assert "at least one DNS resolver" in page.dns_error.text()
    assert not window.workspace.run_button.isEnabled()
    assert "Select a DNS resolver" in window.workspace.run_button.toolTip()
    assert page.overview["Planned lookups"].text() == "0"
    said = answer_dialog(press("Close"))
    window.workspace.run()  # the keyboard shortcut
    assert any("at least one DNS resolver" in text for text in said)
    assert not context.inspections.is_running
    window.navigate(0)
    window.open_profile(profile.id)
    assert chosen(page) == []  # kept, not replaced by a server that was not chosen
    choose(page, "System default")
    assert window.workspace.run_button.isEnabled()


@pytest.mark.parametrize(
    ("stored", "names", "mode"),
    [
        (DnsConfig(choices=(ResolverChoice(PUBLIC_RESOLVERS[2], AddressUse.SECONDARY),)),
         ["Quad9"], DnsMode.SINGLE),
        (DnsConfig(DnsMode.COMPARE, (ResolverChoice(SYSTEM), ResolverChoice(PUBLIC_RESOLVERS[1]))),
         ["System default", "Google Public DNS"], DnsMode.COMPARE),
        (DnsConfig(DnsMode.COMPARE, (ResolverChoice(PUBLIC_RESOLVERS[0]),)),
         ["Cloudflare"], DnsMode.SINGLE),
        (DnsConfig.from_dict({"mode": "custom", "server": "192.0.2.77"}),
         ["Custom DNS"], DnsMode.SINGLE),
    ],
    ids=["single", "compare", "compare-with-one", "version-1.0"],
)  # fmt: skip
def test_earlier_profiles_keep_their_resolvers(window, context, profile, stored, names, mode):
    profile.dns = stored
    context.profiles.save(profile)
    before = context.profiles.get(profile.id)
    window.open_profile(profile.id)
    page = window.workspace.configuration
    assert chosen(page) == names
    assert page.resolvers.config().mode is mode
    assert page.resolvers.config().targets == stored.targets
    window.navigate(0)
    assert context.profiles.get(profile.id) == before  # opening changes nothing


def test_the_whole_row_can_be_clicked(qtbot, window, page):
    item = row(page, "Cloudflare")
    qtbot.mouseClick(item, Qt.MouseButton.LeftButton, pos=QPoint(item.width() - 60, 30))
    assert item.check.isChecked() and item.property("on")
    qtbot.keyClick(item.check, Qt.Key.Key_Space)
    assert not item.check.isChecked() and not item.property("on")
    assert item.check.accessibleName() == "Cloudflare, 1.1.1.1"


def test_public_dns_needs_consent_for_every_run(qtbot, window, context, runner, page):
    choose(page, "Cloudflare")
    said = answer_dialog(press("Cancel"))
    window.workspace.run()
    assert any("6 domain names" in t and "Cloudflare (1.1.1.1)" in t for t in said)
    assert runner.calls == [] and context.history.list() == []
    for expected in (6, 12):
        answer_dialog(press("Send to Public DNS"))
        run_all(qtbot, window, context)
        assert len(runner.calls) == expected
    assert {c[-1] for c in runner.calls} == {"1.1.1.1"}


def test_enter_does_not_send_to_public_dns(qtbot, window, runner, page):
    choose(page, "Cloudflare")
    answer_dialog(lambda dialog: qtbot.keyClick(dialog, Qt.Key.Key_Return))
    window.workspace.run()
    assert runner.calls == []


def test_system_and_private_servers_do_not_ask(qtbot, window, context, runner, page):
    choose(page, "Lab")
    run_all(qtbot, window, context)
    assert {c[-1] for c in runner.calls} == {"192.0.2.53"}


def test_scrolling_does_not_change_the_resolver(page):
    choose(page, "Quad9")
    box = row(page, "Quad9").address
    event = QWheelEvent(
        QPointF(5, 5), QPointF(5, 5), QPoint(), QPoint(0, -120), Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False,
    )  # fmt: skip
    QApplication.sendEvent(box, event)
    assert box.use is AddressUse.PRIMARY


def test_custom_dns_dialogs(qtbot, window, context):
    form = ResolverForm(window, context.resolvers, context.logos)
    qtbot.addWidget(form)
    form.name.setText("Branch")
    form.primary.setText("not an address")
    form.submit_button.click()
    assert "Primary server" in form.error.text() and context.resolvers.custom() == []
    form.primary.setText("192.0.2.60")
    form.submit_button.click()
    assert [r.name for r in context.resolvers.custom()] == ["Branch"]
    edit = ResolverForm(window, context.resolvers, context.logos, context.resolvers.custom()[0])
    qtbot.addWidget(edit)
    assert (edit.name.text(), edit.primary.text()) == ("Branch", "192.0.2.60")
    edit.secondary.setText("192.0.2.61")
    edit.submit_button.click()
    assert [r.secondary for r in context.resolvers.custom()] == ["192.0.2.61"]
    manager = CustomDnsDialog(window, context.resolvers, context.logos)
    qtbot.addWidget(manager)
    assert not manager.remove.isEnabled()
    manager.table.selectRow(0)
    answer_dialog(press("Delete"))
    manager.remove.click()
    assert context.resolvers.custom() == [] and manager._stack.currentIndex() == 1


def test_changed_and_deleted_presets(window, context, page, profile, lab, monkeypatch):
    choose(page, "Lab")
    page.flush()
    monkeypatch.setattr(
        CustomDnsDialog, "exec", lambda _: context.resolvers.save("Lab", "192.0.2.99", key=lab.key)
    )
    page._manage_custom()
    assert page.preview.commands[0].endswith("192.0.2.99")
    monkeypatch.setattr(CustomDnsDialog, "exec", lambda _: context.resolvers.delete(lab.key))
    page._manage_custom()
    assert chosen(page) == ["Lab"]  # the profile keeps its server
    assert page.resolvers.config().targets[0].server == "192.0.2.99"


def test_comparison_view(qtbot, window, context, runner, page):
    runner.answers["h1.example.com", "192.0.2.53"] = ["10.0.15.21"]
    runner.answers["h2.example.com", "192.0.2.53"] = "Server failed"
    compare_with_lab(page)
    run_all(qtbot, window, context)
    results = window.workspace.results
    dns, view = results.dns, results.view_of("dns_comparison")
    assert window.workspace.current_tab == RESULTS and results.current_view is dns
    assert dns.metrics.values["Total Domains"].text() == "12"
    calls = len(runner.calls)
    results.show_module("dns_comparison")
    assert len(runner.calls) == calls
    values = view.metrics.values
    assert [values[k].text() for k in ("Total Domains", "Same Answer", "With Differences")] == [
        "6", "4", "2",
    ]  # fmt: skip
    table = view.table
    header = [table.model().headerData(i, Qt.Orientation.Horizontal) for i in range(4)]
    assert header == ["Domain", "Differences", "System default", "Lab (192.0.2.53)"]
    assert table.model().index(1, FIRST_TARGET + 1).data() == "10.0.15.21"

    pick = {a.text(): a for a in view.difference_group.actions()}
    pick[Difference.DNS.value].trigger()
    assert view.status_button.text() == Difference.DNS.value
    assert [r.domain for r in view.filter.visible_rows()] == ["h2.example.com"]
    pick["Any difference"].trigger()
    assert table.model().rowCount() == 2
    view.search.setText("SERVFAIL")
    assert table.model().rowCount() == 1
    view.clear_filters()
    assert table.model().rowCount() == 6

    table.setCurrentIndex(table.model().index(1, FIRST_TARGET + 1))
    qtbot.keyClick(table, Qt.Key.Key_Return)
    details = view.details
    assert details.isVisible() and details.result.requested_server == "192.0.2.53"
    details.target_chosen.emit(0)
    assert details.result.requested_server == "" and details.result.domain == "h1.example.com"
    assert details.target.currentText() == "System default"
    table.selectRow(1)
    view.copy_domains()
    assert QGuiApplication.clipboard().text() == "h1.example.com"

    results.show_view(0)
    assert dns.filter.rowCount() == 12
    dns.target_group.actions()[2].trigger()
    assert dns.filter.rowCount() == 6 and dns.status_button.text() == "1 resolver"
    dns.status_actions[LookupState.ERROR].setChecked(True)
    assert [r.domain for r in dns.filter.visible_rows()] == ["h2.example.com"]
    dns.clear_filters()
    assert dns.filter.rowCount() == 12

    # With one resolver the comparison explains what it needs.
    window.workspace.show_tab(CONFIGURATION)
    choose(page, "Lab")
    run_all(qtbot, window, context)
    results.show_module("dns_comparison")
    assert view.empty.isVisible() and not view.table.isVisible()
    assert "asked only Lab (192.0.2.53)" in view.empty.text.text()
    assert not details._targets
    results.configure_requested.emit()
    assert window.workspace.current_tab == CONFIGURATION
    assert context.history.list()[0].dns.describe() == "Lab (192.0.2.53)"


def test_live_comparison_keeps_the_selection(qtbot, window, context, runner, page):
    runner.delay = 0.03
    compare_with_lab(page)
    window.workspace.run()
    results = window.workspace.results
    results.show_module("dns_comparison")
    view = results.current_view
    view.table.selectRow(3)
    qtbot.waitUntil(lambda: not context.inspections.is_running, timeout=10_000)
    qtbot.waitUntil(lambda: not results._live)
    assert view.table.selected_rows() == [3]
    assert view.model.rows[5].text == "Same answer"


def test_comparison_fits_the_smallest_window(qtbot, window, context, page):
    compare_with_lab(page)
    run_all(qtbot, window, context)
    window.resize(1000, 640)
    for button in window.workspace.results.tabs.buttons:
        button.click()
        assert window.minimumSizeHint().width() <= 1000, button.text()


# -- logos -----------------------------------------------------------------------------------------


def image_of(widget):
    return widget.pixmap().toImage()


def test_rows_have_logos(qtbot, page, context):
    def drawn(owner, fallback):
        logo = ProviderLogo(LogoImages(context.logos), fallback=fallback)
        qtbot.addWidget(logo)
        logo.show_logo(owner, "", owner)
        return image_of(logo)

    for item in page.resolvers.rows.values():
        logo = item.logo
        assert (logo.width(), logo.height()) == (32, 32)
        assert item.check.geometry().right() < logo.x() < logo.geometry().right() < item.name.x()
        assert item.height() == 44 and item.name.text() == item.resolver.name
    assert image_of(row(page, "Cloudflare").logo) == drawn("cloudflare", "cloud")
    system = drawn("system", "monitor")
    missing = drawn("custom", "server")
    assert image_of(row(page, "System default").logo) == system != missing
    assert image_of(row(page, "Lab").logo) == missing
    qtbot.mouseClick(row(page, "Quad9").logo, Qt.MouseButton.LeftButton)
    assert "Quad9" in chosen(page)  # like the rest of the row


@pytest.mark.parametrize("kind", ["png", "svg"])
def test_resolver_files_are_optional(context, monkeypatch, tmp_path, kind):
    folder = tmp_path / "assets" / "resolvers"
    folder.mkdir(parents=True)
    monkeypatch.setattr(provider_logo, "resources", SimpleNamespace(files=lambda _: tmp_path))
    images = LogoImages(context.logos)
    neutral = images.pixmap("custom", "", 32, "server").toImage()
    assert images.pixmap("google", "", 32, "server").toImage() == neutral
    if kind == "png":
        picture(folder / "google.png")
    else:
        (folder / "google.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9">'
            '<rect width="9" height="9" fill="red"/></svg>'
        )
    assert images.pixmap("google", "", 32, "server").toImage() != neutral  # without a restart


def picture(path, color="#7a3fb0"):
    image = QImage(90, 60, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    assert image.save(str(path))
    return path


def test_custom_dns_logo(qtbot, window, context, page, lab, tmp_path):
    service, folder = context.resolvers, context.storage.layout.logos

    def form():
        resolver = next(r for r in service.custom() if r.key == lab.key)
        dialog = ResolverForm(window, service, context.logos, resolver)
        qtbot.addWidget(dialog)
        return dialog

    def reload():
        page.resolvers.load(page.resolvers.config(), service.available())
        return image_of(row(page, "Lab").logo)

    neutral = image_of(row(page, "Lab").logo)
    dialog = form()
    picker = dialog.picker
    assert picker.upload.text() == "Upload Image…" and picker.remove.isHidden()
    broken = tmp_path / "broken.png"
    broken.write_bytes(b"no image")
    picker.use_image(broken)
    assert "not a PNG" in picker.error.text()
    source = picture(tmp_path / "logo.png")
    picker.use_image(source)
    assert picker.upload.text() == "Replace Image…" and not picker.remove.isHidden()
    assert not folder.exists()  # nothing is stored before saving
    dialog.primary.setText("x")
    dialog.submit_button.click()
    assert "Primary server" in dialog.error.text() and service.logo(lab.key) == ""
    dialog.primary.setText("192.0.2.53")
    dialog.submit_button.click()
    first = service.logo(lab.key)
    assert len(list(folder.iterdir())) == 1 and context.logos.load(first)
    source.unlink()
    assert reload() != neutral
    again = SettingsService(context.storage.layout.root / "settings.json")
    assert again.values.resolver_logos == {lab.key: first}

    dialog = form()
    dialog.name.setText("Lab")  # saving other changes keeps the logo
    dialog.submit_button.click()
    assert service.logo(lab.key) == first
    dialog = form()
    dialog.picker.remove.click()
    assert dialog.picker.remove.isHidden()
    dialog.submit_button.click()
    assert service.logo(lab.key) == "" and reload() == neutral
    service.set_logo(lab.key, first)
    service.delete(lab.key)
    assert context.settings.values.resolver_logos == {}


def test_names_of_public_servers_fit_the_smallest_window(qtbot, window, page):
    choose(page, *(r.name for r in PUBLIC_RESOLVERS))
    window.resize(1000, 640)
    qtbot.wait(30)
    for resolver in PUBLIC_RESOLVERS:
        line = row(page, resolver.name)
        needed = line.name.fontMetrics().horizontalAdvance(resolver.name)
        parts = [line.check, line.logo, line.address, line, page.side_area, page]
        assert needed <= line.name.width(), [(p.sizeHint().width(), p.width()) for p in parts]


def test_custom_dns_button_is_beside_the_heading(window, page):
    button, first = page.custom_button, next(iter(page.resolvers.rows.values()))
    top = button.mapTo(page, QPoint(0, 0)).y()
    assert top + button.height() < first.mapTo(page, QPoint(0, 0)).y()
    right = button.mapTo(page, QPoint(button.width(), 0)).x()
    assert right == first.mapTo(page, QPoint(first.width(), 0)).x()
