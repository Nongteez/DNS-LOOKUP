"""Layout of the disk image, read by dmgbuild. See scripts/macos/package.command."""

from pathlib import Path

HERE = Path(defines["here"])
APP = Path(defines["app"])

format = "UDZO"
filesystem = "HFS+"
files = [str(APP)]
symlinks = {"Applications": "/Applications"}
icon = str(HERE.parent / "icon" / "app.icns")
background = str(HERE / "dmg-background.png")  # the @2x file beside it is used on Retina displays
window_rect = ((200, 160), (640, 400))
default_view = "icon-view"
show_toolbar = show_status_bar = show_sidebar = show_pathbar = False
icon_size = 112
text_size = 13
icon_locations = {APP.name: (170, 200), "Applications": (470, 200)}
