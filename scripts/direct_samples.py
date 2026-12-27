"""Write sample Direct Access reports and evidence with synthetic data.

Usage: python scripts/direct_samples.py OUTPUT_FOLDER [NUMBER_OF_MORE_APPLICATIONS]
Nothing is sent: DNS answers and HTTP responses are fakes for example domains.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from PySide6.QtGui import QGuiApplication

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from tests.direct_sample import sample_context, sample_inspection, sample_profile  # noqa: E402

from dns_inspector.services.direct_export import DirectFormat, ExportRequest  # noqa: E402


def main() -> None:
    out = Path(sys.argv[1]).resolve()
    more = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    app = QGuiApplication(sys.argv[:1])
    for language in ("en", "th"):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            context = sample_context(Path(folder))
            profile = sample_profile(context, more, language)
            full, _ = sample_inspection(context, profile)
            formats = list(DirectFormat) if language == "en" else [DirectFormat.XLSX,
                                                                   DirectFormat.PPTX]  # fmt: skip
            for kind in formats:
                request = ExportRequest(full.id, kind, profile.report)
                print(context.direct_exports.export(out / language, request).relative_to(out))
            context.close()
    del app


if __name__ == "__main__":
    main()
