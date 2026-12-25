"""Reference profiles, their logos and what finished analyses keep."""

import shutil

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QImageReader

from dns_inspector.app import AppContext
from dns_inspector.core.errors import ImportFileError, StorageError, ValidationError
from dns_inspector.models.profile import ExecutionSettings
from dns_inspector.services.logo_service import MAX_BYTES, STORED_SIDE, LogoService
from dns_inspector.services.reports import AnalysisData, analysis_report, combined_report
from dns_inspector.services.storage_migration import copy_storage
from dns_inspector.services.storage_service import StorageService

SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 20">{}</svg>'
BOX = '<rect width="40" height="20" fill="#c00"/>'


def picture(path, width=60, height=40, color="#3355aa"):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    assert image.save(str(path))
    return path


@pytest.fixture
def logos(qapp, tmp_path):
    return LogoService(lambda: tmp_path / "store" / "assets" / "providers")


@pytest.fixture
def context(qapp, tmp_path, resolver):
    c = AppContext(StorageService(tmp_path / "store", remember_location=False), lambda: resolver)
    yield c
    c.close()


@pytest.fixture
def inspection(context, qtbot, runner):
    """A finished run whose answers are replaced by names of providers."""
    profile = context.profiles.create("Example")
    profile.domain_text = "a.example.com\na.example.com\nb.example.com"
    profile.settings = ExecutionSettings(0, 5, 1, 0, 0, remove_duplicates=False)
    context.profiles.save(profile)
    with qtbot.waitSignal(context.inspections.finished, timeout=10_000):
        session = context.inspections.start(profile)
    chains = (["x.cloudfront.net"], ["y.v1.radwarecloud.net", "x.cloudfront.net"], [])
    for position, chain in enumerate(chains):
        domain = "ab"[position // 2] + ".example.com"
        with context.storage.db.transaction() as tx:
            tx.execute(
                "UPDATE results SET cname_json = ? WHERE session_id = ? AND position = ?",
                (str([domain, *chain] if chain else []).replace("'", '"'), session.id, position),
            )
    return session


# -- images ------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["logo.png", "logo.jpg", "logo.jpeg", "LOGO.PNG"])
def test_images_are_converted_and_survive_the_original(logos, tmp_path, name):
    source = picture(tmp_path / name)
    before = source.read_bytes()
    logo = logos.save(logos.read_file(source))
    assert source.read_bytes() == before
    source.unlink()
    stored = QImage.fromData(LogoService(logos._folder).load(logo))  # as after a restart
    assert (stored.width(), stored.height()) == (60, 40)


def test_large_images_shrink_and_ids_are_unique(logos, tmp_path):
    png = logos.read_file(picture(tmp_path / "big.png", 2000, 1000))
    assert QImage.fromData(png).width() == STORED_SIDE
    first, second = logos.save(png), logos.save(png)
    assert first != second and logos.load(first) == logos.load(second)
    assert sorted(p.name for p in logos._folder().iterdir()) == sorted(
        [f"{first}.png", f"{second}.png"]
    )


def test_metadata_is_removed(logos, tmp_path):
    image = QImage(40, 40, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.red)
    image.setText("Comment", "private place")
    image.save(str(tmp_path / "a.png"))
    assert QImageReader(str(tmp_path / "a.png")).text("Comment") == "private place"
    assert b"private" not in logos.read_file(tmp_path / "a.png")


def test_the_content_decides_about_the_format(logos, tmp_path):
    picture(tmp_path / "a.jpg").rename(tmp_path / "a.png")
    assert logos.read_file(tmp_path / "a.png")
    for name, data in (
        ("text.png", b"hello"),
        ("page.jpg", b"<html></html>"),
        ("gif.png", b"GIF89a" + b"\0" * 40),
        ("empty.png", b""),
        ("cut.png", (picture(tmp_path / "ok.png").read_bytes())[:60]),
        ("logo.gif", b"GIF89a"),
        ("big.png", b"\x89PNG\r\n\x1a\n" + b"\0" * MAX_BYTES),
    ):
        (tmp_path / name).write_bytes(data)
        with pytest.raises(ImportFileError):
            logos.read_file(tmp_path / name)
    with pytest.raises(ImportFileError, match="cannot be read"):
        logos.read_file(tmp_path / "missing.png")
    with pytest.raises(ImportFileError, match="larger than 4096"):
        logos.read_file(picture(tmp_path / "wide.png", 5000, 20))
    with pytest.raises(ImportFileError, match="smaller than 16"):
        logos.read_file(picture(tmp_path / "tiny.png", 8, 8))


@pytest.mark.parametrize(
    "content",
    [
        BOX,
        f'<defs><g id="a">{BOX}</g></defs><use href="#a"/>',
        '<style>.a { fill: url("#g") } .b { fill: url(#g) }</style>' + BOX,
        '<title>Logo</title><g style="fill:#123456"><circle cx="9" cy="9" r="5"/></g>',
    ],
)
def test_plain_svg_is_drawn(logos, tmp_path, content):
    path = tmp_path / "logo.svg"
    doctype = '<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/svg11.dtd">'
    path.write_text(f'<?xml version="1.0"?>\n{doctype}\n{SVG.format(content)}')
    image = QImage.fromData(logos.read_file(path))
    assert (image.width(), image.height()) == (512, 256)
    assert any(image.pixelColor(x, 100).alpha() for x in range(0, 512, 8))


@pytest.mark.parametrize(
    "content",
    [
        "<script>alert(1)</script>",
        '<rect onload="x()" width="9" height="9"/>',
        '<image href="file:///C:/Windows/win.ini"/>',
        '<image xmlns:x="http://www.w3.org/1999/xlink" x:href="https://example.com/a.png"/>',
        '<use href="https://example.com/a.svg#x"/>',
        '<a href="javascript:alert(1)"/>',
        "<style>@import 'https://example.com/a.css';</style>",
        '<rect style="fill:url( https://example.com/a )"/>',
        "<style>.a { fill: url('file:///a') }</style>",
        "<foreignObject><p>x</p></foreignObject>",
        '<g id="a"><use href="#b"/></g><g id="b"><use href="#c"/></g><use href="#a"/>',
        "<rect/>" * 6000,
        "<rect",
    ],
)
def test_unsafe_svg_is_refused(logos, tmp_path, content):
    path = tmp_path / "logo.svg"
    path.write_text(SVG.format(content))
    with pytest.raises(ImportFileError):
        logos.read_file(path)


def test_svg_entities_and_other_xml_are_refused(logos, tmp_path):
    path = tmp_path / "logo.svg"
    for text in (
        '<!DOCTYPE svg [<!ENTITY a "aaaa">]>' + SVG.format("<text>&a;</text>"),
        '<!DOCTYPE svg [<!ENTITY a SYSTEM "file:///C:/a">]>' + SVG.format("<text>&a;</text>"),
        "<html/>",
        '<svg xmlns="http://www.w3.org/2000/svg"/>',
    ):
        path.write_text(text)
        with pytest.raises(ImportFileError):
            logos.read_file(path)


@pytest.mark.parametrize("logo", ["", "../../data/inspector", "a" * 32, "A" * 32, "C:/x", "a" * 33])
def test_unknown_logo_ids_load_nothing(logos, tmp_path, logo):
    (tmp_path / "store" / "data").mkdir(parents=True)
    picture(tmp_path / "store" / "data" / "inspector.png")
    assert logos.load(logo) is None


def test_damaged_logos_load_nothing(logos, tmp_path):
    logo = logos.save(logos.read_file(picture(tmp_path / "a.png")))
    (logos._folder() / f"{logo}.png").write_bytes(b"damaged")
    assert logos.load(logo) is None


# -- storage -----------------------------------------------------------------------------------


def test_logos_move_with_the_storage_folder(qapp, tmp_path):
    storage = StorageService(tmp_path / "one", remember_location=False)
    logos = LogoService(lambda: storage.layout.logos)
    logo = logos.save(logos.read_file(picture(tmp_path / "a.png")))
    storage.move_to(tmp_path / "two")
    assert logos._folder().is_relative_to(tmp_path / "two") and logos.load(logo)
    assert (tmp_path / "one" / "assets" / "providers" / f"{logo}.png").is_file()
    storage.close()
    copy_storage(tmp_path / "two", tmp_path / "three")
    assert LogoService(lambda: tmp_path / "three" / "assets" / "providers").load(logo)


def test_a_move_that_cannot_copy_logos_changes_nothing(qapp, tmp_path, monkeypatch):
    storage = StorageService(tmp_path / "one", remember_location=False)
    logos = LogoService(lambda: storage.layout.logos)
    logos.save(logos.read_file(picture(tmp_path / "a.png")))

    def fail(*_args, **_options):
        raise shutil.Error("disk full")

    monkeypatch.setattr(shutil, "copytree", fail)
    with pytest.raises(StorageError, match="not changed"):
        storage.move_to(tmp_path / "two")
    assert storage.layout.root == tmp_path / "one"
    assert not (tmp_path / "two" / "data" / "inspector.db").exists()
    storage.close()


# -- profiles and analyses ---------------------------------------------------------------------


def test_presets_are_templates(context):
    service = context.analyses
    assert [c.name for c in service.presets("custom_cidr")] == [
        "Radware Cloud WAF", "Cloudflare", "AWS", "Microsoft Azure",
    ]  # fmt: skip
    assert [c.id for c in service.presets("radware_cwaf")] == [
        "preset:radware", "preset:cloudflare", "preset:aws", "preset:azure",
    ]  # fmt: skip
    assert service.presets("internal_waf") == []
    preset = service.presets("custom_cidr")[2]
    preset.values["cnames"] = "changed.example.net"
    with pytest.raises(ValidationError, match="copy"):
        service.save_configuration(preset)
    with pytest.raises(StorageError):
        service.rename_configuration(preset.id, "Mine")
    assert "cloudfront" in service.presets("custom_cidr")[2].values["cnames"]
    assert context.storage.db.query("SELECT * FROM analysis_configs") == []


def test_an_analysis_keeps_references_and_logos(context, inspection, runner, tmp_path):
    calls, service = len(runner.calls), context.analyses
    logo = context.logos.save(context.logos.read_file(picture(tmp_path / "a.png")))
    values = {"cnames": "x.cloudfront.net  Ours", "logo": logo, "source": "Note"}
    own = service.create_configuration("custom_cidr", inspection.profile_id, "Partner", values)
    presets = service.presets("custom_cidr")
    done = service.apply(inspection.id, own, [presets[0], presets[2]])
    before = [service.list(inspection.id), service.rows(done)]

    service.update_configuration(own.id, "Renamed", {"cnames": "other.example.net"})
    service.delete_configuration(own.id)
    assert [service.list(inspection.id), service.rows(done)] == before
    (stored,) = before[0]
    assert stored.title == "Partner + Radware Cloud WAF + AWS" and stored == done
    assert stored.values["logo"] == logo and context.logos.load(logo)
    assert len(runner.calls) == calls == 3

    data = AnalysisData(stored, service.rows(stored))
    results = context.history.results(inspection.id)
    report = analysis_report(inspection, data)
    column = [c.title for c in report.tables[0].columns].index("Matched Provider")
    assert [row[column] for row in report.tables[0].rows] == [
        "Partner\nAWS", "Partner\nRadware\nAWS", "",
    ]  # fmt: skip
    text = str(report.tables[0].rows[1])
    assert "x.cloudfront.net -> *.cloudfront.net (CloudFront) [AWS]" in text
    assert "x.cloudfront.net -> x.cloudfront.net (Ours) [Partner]" in text
    rules = report.tables[1].rows
    assert {row[1] for row in rules} == {"Partner", "Radware Cloud WAF", "AWS"}
    flat = combined_report(inspection, results, [data]).csv
    column = [c.title for c in flat.columns].index("Custom Analysis: Matched Provider")
    assert [row[column] for row in flat.rows] == ["Partner\nAWS", "Partner\nRadware\nAWS", ""]
    assert logo not in str(report) + str(flat)


def test_the_internal_waf_does_not_combine_references(context, inspection):
    service = context.analyses
    radware = service.presets("radware_cwaf")[0]
    own = service.create_configuration("internal_waf", None, "Ours", {"addresses": "192.0.2.1"})
    with pytest.raises(ValidationError, match="one reference"):
        service.apply(inspection.id, own, [radware])
    done = service.apply(inspection.id, radware)
    assert [r.analysis.status.value for r in service.rows(done)] == [
        "not_matched", "matched", "insufficient_data",
    ]  # fmt: skip


def test_analyses_from_before_providers_still_open(context, inspection):
    service = context.analyses
    done = service.apply(inspection.id, service.presets("custom_cidr")[2])
    with context.storage.db.transaction() as tx:
        tx.execute("""UPDATE analysis_sessions SET values_json = '{"addresses": "10.0.0.0/8"}'""")
        tx.execute(
            """UPDATE analysis_results SET matches_json =
               '[{"value": "10.0.14.1", "rule": "10.0.0.0/8", "label": "", "kind": "ip"}]'"""
        )
    (old,) = service.list(inspection.id)
    assert old.more == () and old.values == {"addresses": "10.0.0.0/8"}
    data = AnalysisData(old, service.rows(old))
    assert "10.0.14.1 -> 10.0.0.0/8" in str(analysis_report(inspection, data).tables[0].rows)
    assert context.storage.db.version == 3 and done.id == old.id


def test_copying_a_profile_keeps_its_references(context):
    source = context.profiles.create("One")
    values = {"cnames": "a.example.net", "provider": "aws", "logo": "b" * 32}
    context.analyses.create_configuration("custom_cidr", source.id, "Mine", values)
    copy = context.profiles.duplicate(source.id)
    (config,) = context.analyses.configurations("custom_cidr", copy.id)
    assert config.values == values
