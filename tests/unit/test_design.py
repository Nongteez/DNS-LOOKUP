"""Rules of the design system and the architecture that can be checked by a program."""

import ast
import re
from pathlib import Path

import pytest

import dns_inspector
from dns_inspector.ui.themes.tokens import DARK, LIGHT

PACKAGE = Path(dns_inspector.__file__).parent
SURFACES = ("background", "sidebar", "surface", "raised", "hover", "selected")
TEXT = ("text", "text_secondary", "text_muted", "success", "danger", "error", "warning",
        "neutral", "info")  # fmt: skip


def _luminance(color):
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return sum(weight * c for weight, c in zip((0.2126, 0.7152, 0.0722), linear, strict=True))


def contrast(first, second):
    low, high = sorted((_luminance(first), _luminance(second)))
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("palette", [LIGHT, DARK], ids=["light", "dark"])
def test_contrast_meets_wcag_aa(palette):
    pairs = [(text, surface) for text in TEXT for surface in SURFACES]
    soft = [f"{tone}_soft" for tone in ("success", "danger", "warning", "neutral", "info")]
    pairs += [(text, surface) for text in ("text", "text_secondary") for surface in soft]
    pairs += [
        ("on_primary", "primary"),
        ("on_primary", "primary_hover"),
        ("on_focus", "focus"),
        ("danger", "danger_soft"),
    ]
    pairs += [
        (f"terminal_{part}", surface)
        for part in ("text", "muted", "program", "name", "server")
        for surface in ("terminal", "terminal_bar")
    ]  # fmt: skip
    values = {pair: contrast(*(getattr(palette, name) for name in pair)) for pair in pairs}
    assert {pair: round(v, 2) for pair, v in values.items() if v < 4.5} == {}
    # Edges and marks that are needed to recognise a control.
    marks = [("border_control", "surface"), ("focus", "surface"), ("focus", "background"),
             ("primary", "surface")]  # fmt: skip
    for pair in marks:
        assert contrast(*(getattr(palette, name) for name in pair)) >= 3, pair


def _imports(path):
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module:
            yield node.module
        elif isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)


# A layer may import the layers listed for it, and itself.
LAYERS = {
    "models": set(),
    "platform": set(),
    "core": {"models", "platform"},
    "storage": {"models", "core"},
    # An analysis works on stored results, so it can reach neither nslookup nor a worker.
    "analysis": {"models", "core"},
    "services": {"models", "core", "platform", "storage", "analysis"},
    "workers": {"models", "core", "storage", "services"},
}


@pytest.mark.parametrize("layer", LAYERS)
def test_layers_only_depend_downwards(layer):
    wrong = []
    for path in (PACKAGE / layer).rglob("*.py"):
        for module in _imports(path):
            parts = module.split(".")
            ours = parts[0] == PACKAGE.name and len(parts) > 1
            if ours and parts[1] not in {layer, *LAYERS[layer]}:
                wrong.append(f"{path.name} imports {module}")
    assert wrong == []


def test_nothing_uses_a_shell_or_the_network():
    forbidden = {"socket", "http", "urllib", "requests", "ssl", "ftplib", "smtplib",
                 "PySide6.QtNetwork", "PySide6.QtWebEngineWidgets", "asyncio"}  # fmt: skip
    for path in PACKAGE.rglob("*.py"):
        text = path.read_text("utf-8")
        assert not re.search(r"shell\s*=\s*True|os\.system|os\.popen|\beval\(|\bexec\(\"", text), (
            path
        )
        # Taking a web address apart is allowed; opening one (urllib.request) is not.
        modules = set(_imports(path)) - {"urllib.parse"}
        if path.name == "system_resolver.py":
            modules -= {"socket"}  # asks the operating system for one name on request (ADR-036)
        used = {m for m in modules if m in forbidden or m.split(".")[0] in forbidden}
        assert not used, (path, used)


def test_analyses_cannot_start_a_lookup():
    """Analysing must never cause a DNS query, not even through an indirect import."""
    lookups = {"dns_resolver", "command_runner", "lookup_service", "worker_manager", "subprocess"}
    paths = [*(PACKAGE / "analysis").glob("*.py"), PACKAGE / "services" / "analysis_service.py"]
    for path in paths:
        used = {part for module in _imports(path) for part in module.split(".")}
        assert not used & lookups, path


def test_only_the_hosts_service_asks_the_system_resolver():
    users = {p.name for p in PACKAGE.rglob("*.py") if "system_resolver" in p.read_text("utf-8")}
    assert users == {"hosts_service.py"}


def test_only_direct_access_can_send_requests():
    """curl is reached through the planner and the controller of Direct Access, nowhere else."""

    def users(module):
        return {p.name for p in PACKAGE.rglob("*.py") if f"dns_inspector.{module}" in _imports(p)}

    assert users("platform.curl") == {"http_probe.py"}
    probe = users("core.http_probe")
    probe -= {"direct_assessment.py", "direct_route.py", "evidence.py"}  # only compare addresses
    assert probe == {"app.py", "direct_inspector.py", "direct_controller.py"}


def test_icons_are_used_and_exist():
    names = {p.stem for p in (PACKAGE / "assets" / "icons").glob("*.svg")}
    source = "\n".join(
        p.read_text("utf-8") for d in ("ui", "analysis") for p in (PACKAGE / d).rglob("*.py")
    )
    assert [n for n in names if f'"{n}"' not in source] == []
