"""Parsing, location, permissions and starting programs for the Hosts file."""

import ctypes
import socket
import stat
import sys
from pathlib import Path

import pytest

from dns_inspector.core.errors import AppError
from dns_inspector.core.hosts_parser import parse_hosts
from dns_inspector.models.hosts import EntryStatus, HostsAvailability, HostsIssue
from dns_inspector.models.resolver import DnsTarget
from dns_inspector.platform import hosts_file, system_resolver
from dns_inspector.platform.hosts_file import EditStart
from dns_inspector.services import hosts_service
from dns_inspector.services.hosts_service import HostsService

# Taken at import, before the fixture in conftest.py replaces them for the tests.
real_locate, real_resolve = hosts_file.locate, system_resolver.resolve


@pytest.fixture
def service(tmp_path):
    return HostsService(lambda: tmp_path / "backups")


# -- parsing ---------------------------------------------------------------------------


def test_every_kind_of_line():
    content = parse_hosts(
        "# A title\r\n"
        "\r\n"
        "192.0.2.1  one.example.com  Two.example.com # both\r\n"
        "\t2001:DB8:0::1\tone.example.com\r\n"
        "# 192.0.2.9 off.example.com # old\r\n"
        "   \r\n"
        "nonsense three.example.com\r\n"
        "192.0.2.4\r\n"
    )
    found = [(e.line, e.status, e.address, e.hostnames, e.comment) for e in content.entries]
    active, commented, invalid = EntryStatus.ACTIVE, EntryStatus.COMMENTED, EntryStatus.INVALID
    assert found == [
        (3, active, "192.0.2.1", ("one.example.com", "Two.example.com"), "both"),
        (4, active, "2001:db8::1", ("one.example.com",), ""),
        (5, commented, "192.0.2.9", ("off.example.com",), "old"),
        (7, invalid, "nonsense", ("three.example.com",), ""),
        (8, invalid, "192.0.2.4", (), ""),
    ]
    assert [e.family for e in content.entries] == ["IPv4", "IPv6", "IPv4", "", ""]
    assert set(content.mappings) == {"one.example.com", "two.example.com"}


@pytest.mark.parametrize("line", ["# just words", "#", "", "# 10 hosts below", "#192.0.2.1", "##"])
def test_prose_is_no_entry(line):
    assert parse_hosts(line).entries == ()


@pytest.mark.parametrize(
    "line", ["999.0.0.1 a.example.com", "192.0.2.1 bad/name", "192.0.2.1 a..b"]
)
def test_unusable_lines_are_kept_and_map_nothing(line):
    content = parse_hosts(line)
    assert content.entries[0].status is EntryStatus.INVALID and content.entries[0].problem
    assert not content.mappings


def test_duplicates_and_conflicts():
    content = parse_hosts(
        "192.0.2.1 same.example.com\n192.0.2.1 SAME.example.com.\n"
        "192.0.2.1 clash.example.com\n192.0.2.2 clash.example.com\n"
        "127.0.0.1 localhost\n::1 localhost\n"
        "192.0.2.3 off.example.com\n# 192.0.2.4 off.example.com\n"
        "192.0.2.5 twice.example.com twice.example.com\n"
    )
    assert content.duplicates == {"same.example.com", "twice.example.com"}
    assert content.conflicts == {"clash.example.com"}  # neither localhost nor a commented line
    assert content.entries[0].issues == (("same.example.com", HostsIssue.DUPLICATE),)
    assert content.entries[3].issues == (("clash.example.com", HostsIssue.CONFLICT),)


def test_a_name_matches_exactly(service, hosts_path):
    hosts_path.write_text("192.0.2.1 WWW.example.com xn--mnchen-3ya.example\n", "utf-8")
    snapshot = service.read()
    assert [m.address for m in snapshot.mappings_of("www.example.com")] == ["192.0.2.1"]
    assert snapshot.mappings_of("example.com") == ()
    assert snapshot.mappings_of("a.www.example.com") == ()


def test_international_names_compare_in_ascii_form():
    assert "xn--mnchen-3ya.example" in parse_hosts("192.0.2.1 münchen.example").mappings


@pytest.mark.parametrize(
    "data", [b"\xef\xbb\xbf192.0.2.1 a.example.com", b"192.0.2.1 a.example.com # \xe9"]
)
def test_other_encodings_can_be_read(service, hosts_path, data):
    hosts_path.write_bytes(data)
    assert service.read().mappings_of("a.example.com")


# -- operating system ------------------------------------------------------------------


def test_windows_path_follows_the_system_directory(monkeypatch):
    monkeypatch.setattr(hosts_file, "_windows_system_directory", lambda: Path("D:/Win/System32"))
    place = real_locate("win32")
    assert place.path == Path("D:/Win/System32/drivers/etc/hosts")
    assert place.system.startswith("Windows")


def test_macos_path():
    place = real_locate("darwin")
    assert place.path == Path("/etc/hosts") and place.system.startswith("macOS")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_this_windows_has_the_file_where_it_is_expected():
    assert real_locate().path.is_file()  # its content is not read


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
def test_this_mac_has_the_file_where_it_is_expected():
    assert real_locate().resolved == Path("/private/etc/hosts")


def test_resolved_path_follows_a_link(tmp_path, hosts_path):
    link = tmp_path / "link"
    try:
        link.symlink_to(hosts_path)
    except OSError:
        pytest.skip("Links need a permission on this computer")
    assert hosts_file.HostsLocation("x", link).resolved == hosts_path.resolve()


# -- permissions and errors --------------------------------------------------------------


def test_write_permission_is_checked_without_changing_the_file(service, hosts_path):
    before = hosts_path.stat().st_mtime_ns
    assert service.read().writable
    hosts_path.chmod(stat.S_IREAD)
    try:
        snapshot = service.read()
        assert snapshot.is_available and not snapshot.writable
        # Only Windows has a read-only mark that also stops administrators.
        assert snapshot.locked is (sys.platform == "win32")
    finally:
        hosts_path.chmod(stat.S_IREAD | stat.S_IWRITE)
    assert hosts_path.stat().st_mtime_ns == before


def test_failures_are_explained(service, hosts_path, monkeypatch):
    def fail(error):
        def read(_path, _limit=-1):
            raise error

        return read

    monkeypatch.setattr(hosts_file, "read_bytes", fail(PermissionError(13, "Permission denied")))
    assert service.read().availability is HostsAvailability.DENIED
    monkeypatch.setattr(hosts_file, "read_bytes", fail(OSError(5, "Input/output error")))
    assert service.read().availability is HostsAvailability.UNREADABLE
    monkeypatch.undo()


def test_missing_and_oversized_files(tmp_path, monkeypatch):
    path = tmp_path / "other"
    service = HostsService(lambda: tmp_path, hosts_file.HostsLocation("x", path))
    assert service.read().availability is HostsAvailability.MISSING
    with pytest.raises(AppError, match="no Hosts file"):
        service.edit_as_admin()
    with pytest.raises(AppError, match="could not be backed up"):
        service.backup()
    monkeypatch.setattr(hosts_service, "MAX_BYTES", 10)
    path.write_text("x" * 11)
    assert service.read().availability is HostsAvailability.UNREADABLE


def test_backups_are_exact_and_never_replaced(service, hosts_path):
    data = b"\xef\xbb\xbf192.0.2.1 a.example.com\r\n# \xff"
    hosts_path.write_bytes(data)
    first, second = service.backup(), service.backup()
    assert first != second and first.name != second.name
    assert {service.backups.path(b).read_bytes() for b in (first, second)} == {data}
    assert hosts_path.read_bytes() == data


# -- programs --------------------------------------------------------------------------


@pytest.fixture
def started(monkeypatch):
    calls = []
    monkeypatch.setattr(hosts_file, "_start", calls.append)
    monkeypatch.setattr(hosts_file, "_windows_system_directory", lambda: Path("C:/Win/System32"))
    return calls


def test_the_file_is_selected_in_the_file_manager(started):
    hosts_file.reveal(Path("C:/Win/hosts"), "win32")
    hosts_file.reveal(Path("/private/etc/hosts"), "darwin")
    assert started == [
        [str(Path("C:/Win/explorer.exe")), "/select,", str(Path("C:/Win/hosts"))],
        ["/usr/bin/open", "-R", str(Path("/private/etc/hosts"))],
    ]
    with pytest.raises(OSError):
        hosts_file.reveal(Path("/etc/hosts"), "linux")


@pytest.mark.parametrize(
    ("error", "outcome"), [(0, EditStart.STARTED), (1223, EditStart.CANCELLED)]
)
def test_windows_elevates_only_notepad(started, monkeypatch, error, outcome):
    seen = []
    monkeypatch.setattr(hosts_file, "_shell_execute", lambda info: seen.append(info) or error)
    assert hosts_file.edit_as_admin(Path("C:/Win/hosts"), 7, "win32") is outcome
    info = seen[0]
    assert info.lpVerb == "runas" and info.lpFile == str(Path("C:/Win/System32/notepad.exe"))
    assert info.lpParameters == f'"{Path("C:/Win/hosts")}"' and info.hwnd == 7
    assert info.cbSize == ctypes.sizeof(info)
    assert started == []


def test_a_refused_elevation_is_explained(service, monkeypatch):
    def refuse(*_):
        raise OSError(5, "Windows error 5")

    monkeypatch.setattr(hosts_file, "edit_as_admin", refuse)
    with pytest.raises(AppError, match="administrator rights"):
        service.edit_as_admin()


def test_macos_edits_in_terminal(started):
    assert hosts_file.edit_as_admin(Path("/etc/hosts"), system="darwin") is EditStart.STARTED
    argv = started[0]
    assert argv[:3] == ["/usr/bin/open", "-a", "Terminal"]
    script = Path(argv[3])
    try:
        text = script.read_bytes().decode()
        assert text.startswith("#!/bin/sh\n") and "\r" not in text
        assert text.endswith("sudo /usr/bin/nano /etc/hosts\n")
        assert script.suffix == ".command"
        if sys.platform != "win32":
            assert stat.S_IMODE(script.stat().st_mode) == 0o700
    finally:
        script.unlink()


# -- names -----------------------------------------------------------------------------


def test_system_answer(service, monkeypatch):
    monkeypatch.setattr(system_resolver, "resolve", real_resolve)
    row = (socket.AF_INET, socket.SOCK_STREAM, 0, "", ("192.0.2.1", 0))
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_a, **_k: [row, row])
    assert service.ask_system("a.example.com").addresses == ("192.0.2.1",)

    def fail(code):
        def ask(*_a, **_k):
            raise socket.gaierror(code, "x")

        return ask

    monkeypatch.setattr(socket, "getaddrinfo", fail(socket.EAI_NONAME))
    assert service.ask_system("a.example.com").problem == "No address found"
    monkeypatch.setattr(socket, "getaddrinfo", fail(socket.EAI_AGAIN))
    assert "could not answer" in service.ask_system("a.example.com").problem
    with pytest.raises(AppError):
        service.ask_system("-bad name")


@pytest.mark.parametrize(
    ("target", "title"),
    [
        (DnsTarget("System default"), "Local DNS Lookup"),
        (DnsTarget("Google Public DNS", "8.8.4.4"), "Google DNS Lookup"),
        (DnsTarget("Cloudflare", "1.1.1.1"), "Cloudflare DNS Lookup"),
        (DnsTarget("Cloudflare", "192.0.2.53"), "Custom DNS Lookup"),  # only its name
        (DnsTarget("Branch", "192.0.2.53"), "Custom DNS Lookup"),
    ],
)
def test_every_origin_has_its_own_name(target, title):
    assert target.lookup_title == title
