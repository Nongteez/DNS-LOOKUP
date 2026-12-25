"""Provider logos, the reference selector and the reference dialog, as a user sees them."""

import math

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QStyleOptionViewItem

from dns_inspector.models.analysis_result import AnalysisStatus
from dns_inspector.models.lookup_result import DnsStatus
from dns_inspector.platform.command_runner import CommandOutput
from dns_inspector.ui.components.provider_logo import LogoCells, LogoImages, ProviderLogo
from dns_inspector.ui.dialogs.reference_dialog import ReferenceDialog
from dns_inspector.ui.table_models.list_model import LOGO_ROLE
from dns_inspector.ui.themes.theme import theme
from dns_inspector.ui.themes.tokens import Size
from tests.fixtures import WIN_HEADER
from tests.ui.test_analysis_workspace import apply, enter
from tests.ui.test_app import answer_dialog, press, run_all, texts_in

CHAINS = {
    "h0.example.com": ["a.v1.radwarecloud.net"],
    "h1.example.com": ["d13wrwt4cu6u6r.cloudfront.net"],
    "h2.example.com": ["a.v1.radwarecloud.net", "d1.cloudfront.net"],
    "h3.example.com": [
        "a.v1.radwarecloud.net",
        "d1.cloudfront.net",
        "x.azurefd.net",
        "x.cdn.cloudflare.net",
    ],
    "h4.example.com": ["edge.example.net"],
}


def answer(domain, chain):
    aliases = "\n          ".join([domain, *chain[:-1]])
    text = f"Name:    {chain[-1]}\nAddress:  192.0.2.10\nAliases:  {aliases}\n\n"
    return CommandOutput(WIN_HEADER + text, "", 0)


@pytest.fixture
def results(qtbot, window, context, runner, profile):
    runner.answers |= {d: answer(d, chain) for d, chain in CHAINS.items()}
    window.resize(1366, 768)
    window.open_profile(profile.id)
    run_all(qtbot, window, context)
    page = window.workspace.results
    assert all(r.dns_status is DnsStatus.RESOLVED for r in page.results)
    return page


@pytest.fixture
def custom(results):
    results.show_module("custom_cidr")
    return results.current_view


@pytest.fixture
def picture(tmp_path):
    image = QImage(80, 40, QImage.Format.Format_RGB32)
    image.fill(QColor("#c81e5a"))
    path = tmp_path / "partner.png"
    assert image.save(str(path))
    return path


def shown(view):
    """Provider names by domain, in the order of their logos."""
    column = [c.title for c in view.model.columns].index("Provider")
    rows = range(view.model.rowCount())
    return {
        view.model.index(r, 0).data(): [p.name for p in view.model.index(r, column).data(LOGO_ROLE)]
        for r in rows
    }


def test_provider_column_follows_the_domain(results):
    for module, expected in (
        ("radware_cwaf", True),
        ("custom_cidr", True),
        ("internal_waf", False),
    ):
        results.show_module(module)
        view = results.current_view
        header = view.table.horizontalHeader()
        titles = [
            view.model.columns[i].title
            for i in range(header.count())
            if not header.isSectionHidden(i)
        ]
        if expected:
            assert titles[:4] == ["Domain", "Provider", "Analysis Status", "CNAME"]
        else:
            assert "Provider" not in titles


def test_presets_are_chosen_and_analysed_without_lookups(qtbot, runner, custom, context):
    calls = len(runner.calls)
    selector = custom.panel.selector
    texts = [selector.itemText(i) for i in range(selector.count())]
    assert texts == [
        "Not used", "Built-in Presets", "Radware Cloud WAF", "Cloudflare", "AWS",
        "Microsoft Azure", "Custom Profiles", "Create Reference Profile…",
    ]  # fmt: skip
    headings = [i for i in range(selector.count()) if not selector.model().item(i).isEnabled()]
    assert headings == [1, 6]
    assert all(not selector.itemIcon(i).isNull() for i in (0, 2, 3, 4, 5, 7))

    selector.setCurrentIndex(4)
    selector.activated.emit(4)
    values = custom.panel.values()
    assert "*.cloudfront.net" in values["cnames"] and values["source"] and values["updated"]
    assert custom.panel.origin.isVisible() and custom.panel.selector.currentText() == "AWS"
    assert custom.analysis is None and shown(custom) == {}  # choosing alone shows no logo
    apply(qtbot, custom)
    assert shown(custom) == {
        "h0.example.com": [], "h1.example.com": ["AWS"], "h2.example.com": ["AWS"],
        "h3.example.com": ["AWS"], "h4.example.com": [], "h5.example.com": [],
    }  # fmt: skip
    assert context.analyses.configurations("custom_cidr", custom.session.profile_id) == []
    assert len(runner.calls) == calls


def test_radware_does_not_claim_cloudfront(qtbot, results):
    results.show_module("radware_cwaf")
    view = results.current_view
    view.panel.choose("preset:radware")
    apply(qtbot, view)
    found = shown(view)
    assert found["h0.example.com"] == found["h2.example.com"] == ["Radware"]
    assert found["h1.example.com"] == []


def test_several_references_show_several_logos(qtbot, runner, custom):
    calls = len(runner.calls)
    custom.panel.choose("preset:cloudflare")
    custom.panel._build_more_menu()
    actions = {a.text(): a for a in custom.panel._more_menu.actions()}
    assert set(actions) == {"Radware Cloud WAF", "AWS", "Microsoft Azure"}
    for action in actions.values():
        action.setChecked(True)
    assert custom.panel.more_button.text().endswith("(3)")
    assert "Microsoft Azure" in custom.panel.more_button.toolTip()
    apply(qtbot, custom)
    found = shown(custom)
    assert found["h2.example.com"] == ["Radware", "AWS"]
    assert set(found["h3.example.com"]) == {"Cloudflare", "Radware", "AWS", "Microsoft Azure"}
    assert found["h4.example.com"] == [] and not custom.panel.stale.isVisible()
    custom.panel.set_more([])
    assert custom.panel.stale.isVisible()
    custom.show_analysis(custom.analysis.id)
    assert len(custom.panel.more()) == 3 and not custom.panel.stale.isVisible()

    custom.search.setText("azure")  # a name that no cell shows
    assert [r.lookup.domain for r in custom.filter.visible_rows()] == ["h3.example.com"]
    custom.clear_filters()
    custom.table.sortByColumn(1, Qt.SortOrder.DescendingOrder)
    assert custom.filter.row_at(0).lookup.domain in ("h0.example.com", "h2.example.com")
    assert len(runner.calls) == calls


def test_cells_show_logos_and_never_names(qtbot, custom):
    custom.panel.choose("preset:aws")
    apply(qtbot, custom)
    cells = custom.table.itemDelegateForColumn(1)
    assert isinstance(cells, LogoCells)
    matched = custom.filter.index(1, 1)
    option = QStyleOptionViewItem()
    cells.initStyleOption(option, matched)
    assert matched.data() == "AWS" and option.text == ""
    tip = matched.data(Qt.ItemDataRole.ToolTipRole)
    for text in (
        "AWS",
        "Reference profile: AWS",
        "Service: CloudFront",
        "matches *.cloudfront.net",
    ):
        assert text in tip
    assert matched.data(Qt.ItemDataRole.AccessibleTextRole) == "AWS"
    empty = custom.filter.index(0, 1)
    assert empty.data(Qt.ItemDataRole.AccessibleTextRole) == "No matching provider"
    assert custom.table.rowHeight(1) == Size.ROW
    assert "\tAWS\tMatched" in custom.row_text(1)  # copied rows name the provider


def test_logos_that_do_not_fit_are_counted():
    width = 96
    assert [LogoCells.fitting(n, width) for n in (0, 1, 3, 4, 9)] == [0, 1, 3, 2, 2]
    assert LogoCells.fitting(4, 200) == 4 and LogoCells.fitting(4, 40) == 1


@pytest.mark.parametrize("mode", ["light", "dark"])
@pytest.mark.parametrize("size", [Size.LOGO_CELL, Size.LOGO, Size.LOGO_LARGE])
def test_logos_stay_inside_a_white_circle(context, mode, size):
    theme().apply(mode)
    images = LogoImages(context.logos)
    for provider in ("radware", "cloudflare", "aws", "azure", ""):
        pixmap = images.pixmap(provider, "", size)
        assert pixmap.deviceIndependentSize().toSize().width() == size
        image = pixmap.toImage()
        side = image.width()
        assert image.pixelColor(1, 1).alpha() == 0  # outside
        colours = set()
        for angle in range(0, 360, 5):
            turn = math.radians(angle)
            r = side / 2 - 3 - max(2, round(size * 0.09)) * 3 * 0.45
            point = QPoint(int(side / 2 + r * math.cos(turn)), int(side / 2 + r * math.sin(turn)))
            colours.add(image.pixelColor(point).lightness())
        assert min(colours) >= 235, provider  # free space all around: nothing is cut off
        inner = {
            image.pixelColor(x, y).name()
            for x in range(side // 4, 3 * side // 4)
            for y in range(side // 4, 3 * side // 4)
        }
        assert len(inner) > 3, provider


def test_missing_logos_fall_back(context, picture, monkeypatch):
    images = LogoImages(context.logos)
    icon = images.pixmap("", "", 32).toImage()
    assert images.pixmap("", "a" * 32, 32).toImage() == icon
    assert images.pixmap("unknown", "", 32).toImage() == icon
    built_in = images.pixmap("aws", "", 32).toImage()
    assert built_in != icon and images.pixmap("aws", "a" * 32, 32).toImage() == built_in
    monkeypatch.setattr("dns_inspector.ui.components.provider_logo._packaged", lambda _file: None)
    assert LogoImages(context.logos).pixmap("aws", "", 32).toImage() == icon
    logo = context.logos.save(context.logos.read_file(picture))
    assert images.pixmap("aws", logo, 32).toImage() != built_in


def test_a_changed_preset_is_saved_only_as_a_copy(qtbot, custom, context):
    panel, profile = custom.panel, custom.session.profile_id
    panel.choose("preset:aws")
    panel.editors["cnames"].setPlainText("d13wrwt4cu6u6r.cloudfront.net")
    apply(qtbot, custom)  # works without saving
    assert context.analyses.configurations("custom_cidr", profile) == []
    assert custom.analysis.title == "AWS (edited)" and panel.unsaved.isVisible()
    assert shown(custom)["h1.example.com"] == ["AWS"] and shown(custom)["h2.example.com"] == []

    answer_dialog(lambda dialog: dialog.save_button.click())
    panel.save_button.click()
    (copy,) = context.analyses.configurations("custom_cidr", profile)
    assert copy.name == "AWS (custom)" and copy.values["provider"] == "aws"
    assert panel.current.id == copy.id and not panel.unsaved.isVisible()
    panel.choose("preset:aws")
    assert "*.cloudfront.net" in panel.values()["cnames"] and not panel.has_changes
    panel._build_menu()
    enabled = {a.text(): a.isEnabled() for a in panel._menu.actions() if a.text()}
    assert not enabled["Edit Reference Profile…"] and not enabled["Delete…"]
    assert enabled["Duplicate…"] and enabled["Create Reference Profile…"]


def test_create_edit_and_delete_a_profile_with_a_logo(qtbot, custom, context, runner, picture):
    calls, panel = len(runner.calls), custom.panel
    before = picture.read_bytes()

    def create(dialog):
        assert isinstance(dialog, ReferenceDialog)
        assert dialog.logo.size().width() == 76 and not dialog.remove.isVisible()
        empty = dialog.logo.pixmap().toImage()
        dialog.save_button.click()
        assert "Enter a configuration name" in dialog.name_error.text()
        dialog.name.setText("Partner CDN")
        dialog.use_image(picture)
        assert dialog.logo.pixmap().toImage() != empty and dialog.remove.isVisible()
        assert not context.storage.layout.logos.exists()  # nothing is stored before saving
        dialog.editors["cnames"].setPlainText("edge.example.net  Edge")
        dialog.editors["updated"].setText("soon")
        assert "YYYY-MM-DD" in dialog.messages["updated"].text()
        dialog.editors["updated"].setText("2026-12-01")
        dialog.save_button.click()

    answer_dialog(create)
    panel.selector.create_requested.emit()
    config = panel.current
    logo = config.values["logo"]
    assert config.name == "Partner CDN" and context.logos.load(logo)
    apply(qtbot, custom)
    assert shown(custom)["h4.example.com"] == ["Partner CDN"]
    first = custom.analysis

    def replace(dialog):
        dialog.name.setText("Partner network")
        dialog.use_image(picture)
        dialog.save_button.click()

    answer_dialog(replace)
    panel.edit()
    assert (
        panel.current.values["logo"] != logo and panel.selector.currentText() == "Partner network"
    )
    assert not panel.stale.isVisible()  # another logo is no other rule

    def remove(dialog):
        dialog.remove_image()
        assert dialog.upload.text() == "Upload Image…"
        dialog.save_button.click()

    answer_dialog(remove)
    panel.edit()
    assert "logo" not in panel.current.values
    answer_dialog(press("Delete"))
    panel.delete()

    custom.show_analysis(first.id)  # history keeps the name and the image
    (provider,) = custom.providers_of(custom.results[4])
    assert (provider.name, provider.logo) == ("Partner CDN", logo) and context.logos.load(logo)
    assert picture.read_bytes() == before and len(runner.calls) == calls


def test_a_bad_image_is_explained_and_the_dialog_stays(custom, context, tmp_path):
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"no picture")
    said = []

    def fill(dialog):
        dialog.use_image(bad)
        said.append((dialog.logo_error.text(), dialog.logo_error.isVisible(), dialog.isVisible()))
        dialog.reject()

    answer_dialog(fill)
    custom.panel.create()
    assert said == [("This file is not a PNG, JPG or SVG image.", True, True)]


def test_a_taken_name_does_not_store_the_logo_twice(custom, context, picture):
    context.analyses.create_configuration("custom_cidr", custom.session.profile_id, "Taken")

    def fill(dialog):
        dialog.use_image(picture)
        dialog.name.setText("Taken")
        dialog.save_button.click()
        assert "already exists" in dialog.name_error.text()
        dialog.name.setText("Free")
        dialog.save_button.click()

    answer_dialog(fill)
    custom.panel.create()
    assert custom.panel.current.name == "Free"
    assert len(list(context.storage.layout.logos.iterdir())) == 1


def test_details_name_the_provider_and_its_evidence(qtbot, custom):
    custom.panel.choose("preset:aws")
    custom.panel.set_more(["preset:radware"])
    apply(qtbot, custom)
    custom.table.selectRow(2)
    custom.open_details()
    said = texts_in(custom.details)
    for text in (
        "AWS",
        "Radware",
        "CloudFront",
        "Cloud WAF",
        "*.cloudfront.net",
        "d1.cloudfront.net",
    ):
        assert text in said, text
    assert any("Quick Start Guide" in t for t in said)
    assert len([w for w in custom.details.findChildren(ProviderLogo) if w.isVisible()]) == 2
    custom.table.selectRow(4)
    qtbot.wait(20)  # the replaced facts are deleted
    assert "Matched service" not in texts_in(custom.details)


def test_a_used_preset_is_selected_again(qtbot, window, context, custom, profile):
    custom.panel.choose("preset:aws")
    apply(qtbot, custom)
    other = context.profiles.create("Other")
    window.open_profile(other.id)
    window.open_profile(profile.id)
    window.workspace.results.show_module("custom_cidr")
    assert custom.panel.current.id == "preset:aws" and not custom.panel.stale.isVisible()


@pytest.mark.parametrize("size", [(1000, 640), (1366, 768), (1920, 1040)])
def test_layout_fits(qtbot, window, custom, context, size):
    long = "A reference profile with a very long name for the network of a regional office"
    config = context.analyses.create_configuration(
        "custom_cidr", custom.session.profile_id, long, {"cnames": "edge.example.net"}
    )
    custom.panel.load(custom.session.profile_id, config.id)
    custom.panel.set_more(["preset:aws", "preset:azure", "preset:radware", "preset:cloudflare"])
    apply(qtbot, custom)
    window.resize(*size)
    qtbot.wait(50)
    assert (window.width(), window.height()) == size
    panel = custom.panel
    for widget in (panel.selector, panel.more_button, panel.apply_button, panel.menu_button):
        area = widget.rect().translated(widget.mapTo(panel, QPoint(0, 0)))
        assert widget.isVisible() and panel.rect().contains(area)
    assert panel.editors["cnames"].visibleRegion().boundingRect().height() >= 70
    table = custom.table
    assert table.columnViewportPosition(2) + 85 < table.viewport().width()  # status is in view
    dialog = ReferenceDialog(
        window, "Create", "Create", custom.module, custom.images, context.logos, lambda *_: None
    )
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    qtbot.addWidget(dialog)
    dialog.show()
    assert dialog.height() <= 600 and dialog.width() <= 960


def test_enter_rules_for_names_in_custom_analysis(qtbot, custom):
    enter(custom, "edge.example.net", "cnames")
    apply(qtbot, custom)
    assert custom.filter.row_at(4).analysis.status is AnalysisStatus.MATCHED
    assert shown(custom)["h4.example.com"] == []  # manual rules name nobody
