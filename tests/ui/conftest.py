import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication

from waf_dns_inspector.app import AppContext
from waf_dns_inspector.models.profile import ExecutionSettings
from waf_dns_inspector.services.storage_service import StorageService
from waf_dns_inspector.ui.main_window import MainWindow
from waf_dns_inspector.ui.themes.theme import theme


@pytest.fixture
def context(qapp, tmp_path, resolver):
    qapp.setStyle("Fusion")
    storage = StorageService(tmp_path / "store", remember_location=False)
    theme().apply("light")
    context = AppContext(storage, lambda: resolver)
    yield context
    context.close()


@pytest.fixture
def window(qtbot, context):
    w = MainWindow(context)
    w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    # Closing during a run opens a confirmation, so stop any run first.
    qtbot.addWidget(w, before_close_func=lambda _: context.inspections.shutdown())
    w.show()
    return w


@pytest.fixture
def profile(context):
    p = context.profiles.create("Example")
    p.domain_text = "\n".join(f"h{i}.example.com" for i in range(6))
    p.subnet_text = "10.0.14.0/24"
    p.settings = ExecutionSettings(0, 5, 1, 0, 0)
    context.profiles.save(p)
    return p


class FakeClipboard:
    def __init__(self):
        self._text = ""

    def setText(self, text):
        self._text = text

    def text(self):
        return self._text


@pytest.fixture(autouse=True)
def clipboard(monkeypatch):
    """The real clipboard belongs to the user and is shared by parallel test runs."""
    fake = FakeClipboard()
    monkeypatch.setattr(QGuiApplication, "clipboard", lambda: fake)
    return fake
