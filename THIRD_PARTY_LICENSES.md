# Third-party components

| Component | License | Use |
|---|---|---|
| Qt 6, PySide6, Shiboken6 | LGPL-3.0-only (or commercial) | User interface; linked dynamically and unmodified |
| openpyxl | MIT | Excel import and export |
| et_xmlfile | MIT | Dependency of openpyxl |
| defusedxml | PSF-2.0 | Safe XML parsing for Excel import |
| Lucide icons | ISC (parts MIT, from Feather) | Icons; full text in `assets/icons/LICENSE.lucide.txt` |
| Python | PSF-2.0 | Included in packaged builds |
| PyInstaller bootloader | GPL-2.0 with an exception for bundled applications | Included in packaged builds |

LGPL note: packaged builds keep the Qt libraries as separate files so that they can be replaced.
Source code for Qt and PySide6: https://download.qt.io/official_releases/QtForPython/
