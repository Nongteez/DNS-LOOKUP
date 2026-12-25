"""Facts that every package needs, in one place. Run it to print them for the build scripts.

Usage: python packaging/release_info.py [version|revision|checksums DIST]
"""

import hashlib
import json
import platform
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLISHER = "The DNS Inspector authors"  # as in LICENSE
ARTIFACTS = (".exe", ".zip", ".dmg")


def version() -> str:
    text = (ROOT / "src" / "dns_inspector" / "__init__.py").read_text("utf-8")
    return re.search(r'^__version__ = "([^"]+)"', text, re.M)[1]


def _git(*arguments: str) -> str:
    done = subprocess.run(  # noqa: S603
        ["git", "-C", str(ROOT), *arguments],  # noqa: S607
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    return done.stdout.strip() if done.returncode == 0 else ""


def revision() -> str:
    """The commit, marked when the working tree differs from it."""
    commit = _git("rev-parse", "--short=12", "HEAD")
    if not commit:
        return "unknown"
    return f"{commit}-modified" if _git("status", "--porcelain") else commit


def write_build_info(path: Path) -> None:
    from importlib.metadata import version as installed

    names = ("PySide6_Essentials", "openpyxl", "defusedxml", "pyinstaller")
    info = {
        "version": version(),
        "revision": revision(),
        "system": platform.system(),
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "packages": {name: installed(name) for name in names},
    }
    path.write_text(json.dumps(info, indent=2) + "\n", "utf-8")


def write_checksums(dist: Path) -> Path:
    """SHA-256 of every artifact, in the format that `sha256sum -c` and `shasum -c` read."""
    files = sorted(
        p for folder in ("windows", "macos") for p in (dist / folder).glob("DNS-Inspector-*")
        if p.suffix in ARTIFACTS
    )  # fmt: skip
    lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in files]
    target = dist / "checksums" / "SHA256SUMS.txt"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("".join(lines), "utf-8", newline="\n")
    return target


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "version"
    if command == "checksums":
        print(write_checksums(Path(sys.argv[2])).read_text("utf-8"), end="")
    else:
        print({"version": version, "revision": revision}[command]())
