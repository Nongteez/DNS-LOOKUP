"""The build configuration: one version, checksums, and nothing private or unsafe in it."""

import hashlib
import importlib.util
import plistlib
import re
import tomllib
from pathlib import Path

import pytest

from dns_inspector import __version__

ROOT = Path(__file__).resolve().parents[2]
PACKAGING = ROOT / "packaging"
WORKFLOW, DRAFT = (
    (ROOT / ".github" / "workflows" / name).read_text("utf-8")
    for name in ("build.yml", "draft-release.yml")
)


@pytest.fixture(scope="module")
def release_info():
    spec = importlib.util.spec_from_file_location("release_info", PACKAGING / "release_info.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_package_uses_the_version_of_the_source(release_info):
    project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]
    assert project["version"] == release_info.version() == __version__
    installer = (PACKAGING / "installer.iss").read_text("utf-8")
    specification = (PACKAGING / "dns_inspector.spec").read_text("utf-8")
    assert __version__ not in installer and __version__ not in specification
    assert release_info.PUBLISHER in (ROOT / "LICENSE").read_text("utf-8")
    assert release_info.PUBLISHER in installer


def test_checksums_cover_the_packages_only(release_info, tmp_path):
    for name in ("windows/DNS-Inspector-1-Setup.exe", "macos/DNS-Inspector-1.dmg"):
        path = tmp_path / name
        path.parent.mkdir()
        path.write_bytes(name.encode())
    (tmp_path / "windows" / "BUILD-INFO.txt").write_text("x")
    lines = release_info.write_checksums(tmp_path).read_bytes().decode().split("\n")
    expected = hashlib.sha256(b"windows/DNS-Inspector-1-Setup.exe").hexdigest()
    assert lines[0].endswith("  DNS-Inspector-1.dmg")
    assert lines[1:] == [f"{expected}  DNS-Inspector-1-Setup.exe", ""]


def test_identities_never_change():
    """Updates find the installed application by these names."""
    installer = (PACKAGING / "installer.iss").read_text("utf-8")
    assert '#define AppGuid "7E0B9C1D-52B4-4E0C-9A43-6B7E5D0F4A11"' in installer
    assert "PrivilegesRequired=lowest" in installer
    source = (ROOT / "src" / "dns_inspector" / "main.py").read_text("utf-8")
    mutex = re.search(r"^AppMutex=(.+)$", installer, re.M)[1]
    assert f'CreateMutexW(None, False, "{mutex}")' in source
    assert '"local.dns-inspector"' in (PACKAGING / "dns_inspector.spec").read_text("utf-8")


def test_uninstaller_has_no_rule_that_removes_user_data():
    installer = (PACKAGING / "installer.iss").read_text("utf-8")
    assert "[UninstallDelete]" not in installer
    removed = re.search(r"\[InstallDelete\]\n(.*?)\n\n", installer, re.S)[1]
    assert re.findall(r'Name: "([^"]+)"', removed) == [r"{app}\_internal"]


def test_mac_entitlements_are_minimal():
    rights = plistlib.loads((PACKAGING / "macos" / "entitlements.plist").read_bytes())
    assert rights == {"com.apple.security.cs.allow-unsigned-executable-memory": True}


def test_workflow_publishes_nothing_and_pins_its_actions():
    assert "contents: read" in WORKFLOW and "write" not in WORKFLOW.split("jobs:")[0]
    assert not re.search(r"gh release|action-gh-release|create-release|pull_request", WORKFLOW)
    uses = re.findall(r"uses: (\S+)", WORKFLOW + DRAFT)
    assert uses and all(re.fullmatch(r"actions/[\w-]+@[0-9a-f]{40}", u) for u in uses)


def test_the_release_workflow_only_makes_a_draft():
    """Publishing is a decision of the owner, made by hand on GitHub."""
    assert "contents: read" in DRAFT.split("jobs:")[0]
    commands = re.findall(r"gh release (\w+)", DRAFT)
    assert commands.count("create") == 1 and set(commands) == {"view", "delete", "create"}
    assert "gh release create" in DRAFT and " --draft --target " in DRAFT
    assert not re.search(r"draft=|--latest|git push|git tag|tags:|pull_request", DRAFT)
    assert "branches: [release/draft]" in DRAFT


def test_there_are_release_notes_for_this_version():
    notes = (ROOT / "docs" / "releases" / f"{__version__}.md").read_text("utf-8")
    assert f"DNS-Inspector-{__version__}-Windows-x64-Setup.exe" in notes


def test_scripts_switch_off_no_protection():
    files = [*ROOT.glob("scripts/**/*"), *PACKAGING.glob("**/*"), *ROOT.glob(".github/**/*")]
    text = "\n".join(
        p.read_text("utf-8") for p in files
        if p.suffix in (".ps1", ".command", ".sh", ".iss", ".spec", ".yml", ".py")
    )  # fmt: skip
    for unsafe in ("master-disable", "com.apple.quarantine", "Set-MpPreference", "SmartAppControl"):
        assert unsafe not in text


def test_constraints_cover_every_dependency():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]
    wanted = [*project["dependencies"], *project["optional-dependencies"]["dev"]]
    pinned = (PACKAGING / "constraints.txt").read_text("utf-8").lower().replace("_", "-")
    for requirement in wanted:
        name = re.match(r"[\w.-]+", requirement)[0].lower().replace("_", "-")
        assert re.search(rf"^{re.escape(name)}==\d", pinned, re.M), name
