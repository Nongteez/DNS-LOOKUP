import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication

from dns_inspector.app import AppContext
from dns_inspector.models.profile import ExecutionSettings
from dns_inspector.services.storage_service import StorageService
from dns_inspector.ui.main_window import MainWindow
from dns_inspector.ui.themes.theme import theme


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

    # Closing during a run or with unsaved references opens a confirmation.
    def stop(_):
        context.inspections.shutdown()
        for view in w.workspace.results.rule_views:
            view.panel.discard()
            view.panel.forget_drafts()

    qtbot.addWidget(w, before_close_func=stop)
    w.show()
    return w


@pytest.fixture
def profile(context):
    p = context.profiles.create("Example")
    p.domain_text = "\n".join(f"h{i}.example.com" for i in range(6))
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
