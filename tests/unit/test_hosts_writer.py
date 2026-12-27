"""Saving to a temporary file: directly, through the helper process and with the macOS script."""

import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

import dns_inspector
from dns_inspector.core.errors import AppError
from dns_inspector.platform import hosts_file, hosts_writer
from dns_inspector.platform.hosts_writer import WriteResult, digest, write_checked
from dns_inspector.services.hosts_service import HostsService, version_of

NEW = b"192.0.2.7 new.example.com\r\n"
real_shell_execute = hosts_file._shell_execute  # before conftest.py replaces it
real_run_authorised = hosts_writer._run_authorised


@pytest.fixture
def service(tmp_path):
    return HostsService(lambda: tmp_path / "backups")


@pytest.fixture
def backups(tmp_path):
    return lambda: [p.read_bytes() for p in (tmp_path / "backups").rglob("*.txt")]


@pytest.fixture
def protected(monkeypatch):
    """The state of a normal user: readable, not writable."""
    monkeypatch.setattr(hosts_file, "is_writable", lambda _: False)


def save(service, data=NEW):
    return service.save(data, version_of(service.read()))


# -- direct ----------------------------------------------------------------------------


def test_a_writable_file_is_saved_without_a_question(service, hosts_path, backups):
    """The fixture in conftest.py fails the test if administrator rights are asked for."""
    before = hosts_path.read_bytes()
    saved = save(service)
    assert hosts_path.read_bytes() == NEW == saved.snapshot.source.data
    assert saved.snapshot.mappings_of("new.example.com")
    assert backups() == [before] == [service.backups.verified(saved.backup)]


def test_an_external_change_stops_saving(service, hosts_path, backups):
    version = version_of(service.read())
    hosts_path.write_bytes(b"other")
    with pytest.raises(AppError, match="Another program changed"):
        service.save(NEW, version)
    assert hosts_path.read_bytes() == b"other" and backups() == []


def test_a_change_in_the_last_moment_is_noticed(hosts_path):
    before = hosts_path.read_bytes()
    assert write_checked(hosts_path, NEW, digest(b"older")) is WriteResult.CHANGED
    assert hosts_path.read_bytes() == before


def test_a_read_only_mark_is_explained(service, hosts_path, backups):
    hosts_path.chmod(stat.S_IREAD)
    if sys.platform != "win32":
        pytest.skip("Only Windows has this mark as a permission of the file")
    try:
        with pytest.raises(AppError, match="marked read-only"):
            save(service)
    finally:
        hosts_path.chmod(stat.S_IREAD | stat.S_IWRITE)
    assert backups() == []


def test_without_a_backup_nothing_is_written(tmp_path, hosts_path):
    blocked = tmp_path / "file"
    blocked.write_text("not a folder")
    before = hosts_path.read_bytes()
    with pytest.raises(AppError, match="No backup"):
        save(HostsService(lambda: blocked))
    assert hosts_path.read_bytes() == before


def test_a_failed_write_restores_the_old_content(hosts_path, monkeypatch):
    before = hosts_path.read_bytes()

    def fail(_):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(hosts_writer.os, "fsync", fail)
    assert write_checked(hosts_path, NEW, digest(before)) is WriteResult.FAILED
    assert hosts_path.read_bytes() == before


def test_the_file_itself_decides_about_success(service, hosts_path, monkeypatch, backups):
    """Security software can undo a change that seemed to work."""
    before = hosts_path.read_bytes()
    monkeypatch.setattr(hosts_writer, "write_checked", lambda *_: WriteResult.WRITTEN)
    with pytest.raises(AppError, match="old content is back"):
        save(service)
    assert backups() == [before]

    def spoil(path, *_):
        path.write_bytes(b"half")
        return WriteResult.WRITTEN

    monkeypatch.setattr(hosts_writer, "write_checked", spoil)
    with pytest.raises(AppError, match="does not contain what was saved"):
        save(service)


# -- with administrator rights -------------------------------------------------------------


def test_rights_are_requested_only_when_needed(
    service, hosts_path, protected, monkeypatch, backups
):
    asked = []

    def allow(data, version, window):
        asked.append(window)
        return write_checked(hosts_path, data, version)

    monkeypatch.setattr(hosts_writer, "write_elevated", allow)
    service.read()
    assert asked == []
    service.save(NEW, version_of(service.read()), 42)
    assert asked == [42] and hosts_path.read_bytes() == NEW and len(backups()) == 1


def test_a_cancelled_question_changes_nothing(service, hosts_path, protected, monkeypatch, backups):
    before = hosts_path.read_bytes()
    monkeypatch.setattr(hosts_writer, "write_elevated", lambda *_: WriteResult.CANCELLED)
    assert save(service) is None
    assert hosts_path.read_bytes() == before and backups() == []


def test_refused_rights_are_explained(service, protected, monkeypatch):
    def refuse(*_):
        raise OSError(1260, "Blocked by policy")

    monkeypatch.setattr(hosts_writer, "write_elevated", refuse)
    with pytest.raises(AppError, match="refused to write"):
        save(service)


def test_the_helper_has_no_argument_for_a_target(tmp_path, hosts_path):
    staged = tmp_path / "staged"
    staged.write_bytes(NEW)
    before = hosts_path.read_bytes()
    good = [str(staged), digest(NEW), digest(before)]
    assert hosts_writer.run_helper([*good, "extra"]) == WriteResult.FAILED
    assert hosts_writer.run_helper([good[0], "0" * 64, good[2]]) == WriteResult.BAD_COPY
    assert hosts_writer.run_helper([str(tmp_path / "x"), *good[1:]]) == WriteResult.BAD_COPY
    assert hosts_path.read_bytes() == before
    assert hosts_writer.run_helper(good) == WriteResult.WRITTEN
    assert hosts_path.read_bytes() == NEW


@pytest.mark.parametrize("entry", ["module", "package"])
def test_both_entry_points_start_the_helper(tmp_path, entry):
    """With a wrong checksum it stops before it looks for the Hosts file."""
    staged = tmp_path / "staged"
    staged.write_bytes(NEW)
    argv = hosts_writer._helper_command([str(staged), "0" * 64, "0" * 64])
    if entry == "package":
        launcher = Path(dns_inspector.__file__).parents[2] / "packaging" / "launcher.py"
        argv = [argv[0], str(launcher), *argv[argv.index("--write-hosts") :]]
    assert subprocess.run(argv, timeout=30, cwd=tmp_path).returncode == WriteResult.BAD_COPY


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
@pytest.mark.parametrize("changed", [False, True])
def test_real_helper_process_without_elevation(
    service, hosts_path, protected, monkeypatch, changed
):
    """Everything is real except the verb, which would ask through UAC, and the target."""
    child = (
        "import sys; from pathlib import Path\n"
        "from dns_inspector.platform import hosts_file, hosts_writer\n"
        "place = hosts_file.HostsLocation('test', Path(sys.argv[1]))\n"
        "hosts_file.locate = lambda: place\n"
        "sys.exit(hosts_writer.run_helper(sys.argv[2:]))\n"
    )
    script = hosts_path.with_name("child helper.py")
    script.write_text(child, "utf-8")
    python = str(Path(sys.executable).with_name("pythonw.exe"))

    def command(arguments):
        if changed:
            hosts_path.write_bytes(b"other")  # between the question and the write
        return [python, str(script), str(hosts_path), *arguments]

    monkeypatch.setattr(hosts_writer, "_helper_command", command)
    monkeypatch.setattr(hosts_file, "_VERB", "open")
    monkeypatch.setattr(hosts_file, "_shell_execute", real_shell_execute)
    if changed:
        with pytest.raises(AppError, match="Another program changed"):
            save(service)
        assert hosts_path.read_bytes() == b"other"
    else:
        assert save(service).snapshot.source.data == NEW
        assert hosts_path.read_bytes() == NEW


def test_the_prepared_copy_is_removed(monkeypatch, hosts_path):
    seen = []

    def run(argv, _window):
        seen.append(Path(argv[-3]))
        assert seen[0].read_bytes() == NEW

    monkeypatch.setattr(hosts_file, "run_elevated_and_wait", run)
    assert hosts_writer.write_elevated(NEW, "0" * 64, system="win32") is WriteResult.CANCELLED
    assert not seen[0].parent.exists()


# -- macOS -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("code", "stderr", "result"),
    [
        (0, "", 0),
        (1, "0:91: execution error: User canceled. (-128)\n", 7),
        (1, "0:91: execution error: The command exited with a non-zero status. (3)\n", 3),
        (1, "something else", 5),
    ],
)
def test_outcome_of_the_macos_dialog(monkeypatch, code, stderr, result):
    seen = []

    def run(argv, **_):
        seen.append(argv)
        return subprocess.CompletedProcess(argv, code, "", stderr)

    monkeypatch.setattr(hosts_writer.subprocess, "run", run)
    assert real_run_authorised("the script") == result
    assert seen[0][0] == "/usr/bin/osascript" and seen[0][-1] == "the script"
    assert "with administrator privileges" in " ".join(seen[0])


def test_macos_saves_through_the_system_dialog(monkeypatch):
    scripts = []
    monkeypatch.setattr(hosts_writer, "_run_authorised", lambda s: scripts.append(s) or 0)
    assert hosts_writer.write_elevated(NEW, "0" * 64, system="darwin") is WriteResult.WRITTEN
    assert "target=/etc/hosts\n" in scripts[0] and digest(NEW) in scripts[0]


SHELL = shutil.which("sh")


@pytest.mark.skipif(SHELL is None, reason="Needs a POSIX shell")
@pytest.mark.parametrize("case", ["saved", "changed", "bad copy", "refused"])
def test_macos_script_on_temporary_files(tmp_path, case):
    folder = tmp_path / "it's a folder"
    folder.mkdir()
    staged, target = folder / "staged", folder / "hosts"
    staged.write_bytes(NEW)
    target.write_bytes(b"old\n")
    new = "0" * 64 if case == "bad copy" else digest(NEW)
    old = "0" * 64 if case == "changed" else digest(b"old\n")
    script = hosts_writer.mac_script(staged.as_posix(), new, old, target.as_posix())
    if sys.platform == "win32":  # Git for Windows keeps shasum in another folder
        script = script.replace("/sbin;", "/sbin:/usr/bin/core_perl;", 1)
    if case == "refused":
        target.chmod(stat.S_IREAD)
    try:
        code = subprocess.run([SHELL, "-c", script], timeout=30, capture_output=True).returncode
    finally:
        target.chmod(stat.S_IREAD | stat.S_IWRITE)
    expected = {"saved": 0, "changed": 3, "bad copy": 6, "refused": 4}[case]
    assert code == expected
    assert target.read_bytes() == (NEW if case == "saved" else b"old\n")
