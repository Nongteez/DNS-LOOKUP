"""Which proxy this computer is set to use. Only read, to explain a connection problem."""

from __future__ import annotations

import os
import re
import subprocess
import sys

_VARIABLES = ("https_proxy", "http_proxy", "all_proxy")
_USERINFO = re.compile(r"[^/\s@=;]+@")


def configured_proxy() -> str:
    """A short description, or an empty text. Credentials are left out."""
    found = [
        f"{name.upper()}={value}"
        for name in _VARIABLES
        if (value := os.environ.get(name) or os.environ.get(name.upper()))
    ]
    try:
        found += _windows() if sys.platform == "win32" else _macos()
    except (OSError, subprocess.SubprocessError):
        found.append("The proxy settings of the system could not be read")
    return _USERINFO.sub("", "; ".join(found))


def _windows() -> list[str]:
    import winreg

    path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
    found = []
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:

        def value(name: str) -> object:
            try:
                return winreg.QueryValueEx(key, name)[0]
            except FileNotFoundError:
                return None

        if value("ProxyEnable") and (server := value("ProxyServer")):
            found.append(f"Windows proxy {server}")
        if script := value("AutoConfigURL"):
            found.append(f"Windows proxy script {script}")
    return found


def _macos() -> list[str]:
    if sys.platform != "darwin":
        return []
    text = subprocess.run(
        ["/usr/sbin/scutil", "--proxy"], capture_output=True, text=True, timeout=5, check=False
    ).stdout
    values = dict(re.findall(r"^\s*(\w+) : (.+)$", text, re.MULTILINE))
    found = [
        f"macOS {kind} proxy {values.get(f'{kind}Proxy', '')}:{values.get(f'{kind}Port', '')}"
        for kind in ("HTTPS", "HTTP", "SOCKS")
        if values.get(f"{kind}Enable") == "1"
    ]
    if values.get("ProxyAutoConfigEnable") == "1":
        found.append(f"macOS proxy script {values.get('ProxyAutoConfigURLString', '')}")
    return found
