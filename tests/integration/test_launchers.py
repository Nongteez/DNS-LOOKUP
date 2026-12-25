"""Icon files, the Windows shortcut script and the macOS scripts."""

import json
import struct
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ICO = ROOT / "src" / "dns_inspector" / "assets" / "app.ico"


def test_ico_has_every_size_with_intact_corners():
    data = ICO.read_bytes()
    count = struct.unpack_from("<HHH", data)[2]
    sizes = set()
    for index in range(count):
        side, *_, length, offset = struct.unpack_from("<BBBBHHII", data, 6 + 16 * index)
        sizes.add(side or 256)
        assert offset + length <= len(data)
        if side:  # bitmap rows start at the bottom left; the rounded corner is transparent
            assert data[offset + 40 : offset + 44] == bytes(4) or side < 32
            assert length == 40 + side * side * 4 + (side + 31) // 32 * 4 * side
        else:
            assert data[offset : offset + 8] == b"\x89PNG\r\n\x1a\n"
    assert sizes == {16, 20, 24, 32, 40, 48, 64, 128, 256}


def test_icns_entries_match_their_type():
    data = (ROOT / "packaging" / "icon" / "app.icns").read_bytes()
    assert data[:4] == b"icns"
    assert struct.unpack_from(">I", data, 4)[0] == len(data)
    expected = {b"ic11": 32, b"ic12": 64, b"ic07": 128, b"ic13": 256}
    expected |= {b"ic08": 256, b"ic14": 512, b"ic09": 512, b"ic10": 1024}
    found, position = {}, 8
    while position < len(data):
        kind, length = struct.unpack_from(">4sI", data, position)
        found[kind] = struct.unpack_from(">I", data, position + 8 + 16)[0]  # PNG width
        position += length
    assert found == expected


@pytest.mark.skipif(sys.platform != "win32", reason="Windows shortcut")
def test_shortcut_script(tmp_path):
    def powershell(command):
        return subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "RemoteSigned", "-Command", command],
            capture_output=True, text=True, timeout=60,
        )  # fmt: skip

    pythonw = Path(sys.executable).with_name("pythonw.exe")
    install = (
        f"& '{ROOT / 'scripts' / 'install_shortcut.ps1'}' "
        f"-Python '{pythonw}' -Destination '{tmp_path}'"
    )
    link = tmp_path / "DNS Inspector.lnk"
    read = (
        f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{link}'); "
        "$s | Select-Object TargetPath,Arguments,WorkingDirectory,IconLocation | ConvertTo-Json"
    )
    done = powershell(f"{install}; if ($?) {{ {install} | Out-Null; {read} }}")
    assert done.returncode == 0, done.stderr
    saved = json.loads(done.stdout[done.stdout.index("{") :])
    assert Path(saved["TargetPath"]) == pythonw
    assert saved["Arguments"] == "-m dns_inspector"
    assert Path(saved["WorkingDirectory"]) == ROOT
    assert Path(saved["IconLocation"].removesuffix(",0")) == ICO

    # The shortcut with the former name is replaced, unless it starts something else
    former = tmp_path / "WAF DNS Inspector.lnk"
    make = (
        f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{former}'); "
        f"$s.TargetPath = '{pythonw}'; $s.Arguments = '%s'; $s.Save(); "
    )
    assert powershell(make % "-m something_else" + install).returncode == 0
    assert former.exists()
    assert powershell(make % "-m waf_dns_inspector" + install).returncode == 0
    assert not former.exists() and link.exists()

    # A shortcut of the same name that starts something else is kept
    other = (
        f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{link}'); "
        "$s.Arguments = 'other'; $s.Save(); "
    )
    refused = powershell(other + install)
    assert refused.returncode != 0
    assert "different shortcut" in refused.stderr


@pytest.mark.parametrize(
    "name",
    [
        "setup.command",
        "launch.command",
        "build_app.command",
        "package.command",
        "test_package.command",
    ],
)
def test_macos_scripts_have_unix_line_endings(name):
    data = (ROOT / "scripts" / "macos" / name).read_bytes()
    assert data.startswith(b"#!/bin/bash\n")
    assert b"\r" not in data


def test_application_icon_loads(qapp):
    from dns_inspector.main import app_icon

    sizes = {size.width() for size in app_icon().availableSizes()}
    assert {16, 32, 256} <= sizes
