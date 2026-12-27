"""Export a Direct Access inspection: customer reports, raw evidence, or all of it as a ZIP."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import tempfile
import zipfile
from collections.abc import Collection, Iterable
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from enum import StrEnum
from pathlib import Path

from dns_inspector import APP_NAME, __version__
from dns_inspector.core.clock import utc_now
from dns_inspector.core.direct_filter import ResultQuery, filter_options, provider_counts
from dns_inspector.core.errors import ExportError, ValidationError
from dns_inspector.core.redaction import redact_text
from dns_inspector.core.validators import sanitize_filename
from dns_inspector.models.analysis_profile import PRESET_PREFIX
from dns_inspector.models.direct_access import (
    APP_LEVEL,
    ExportRecord,
    InspectionKind,
    LogEntry,
    ReportSettings,
    Stage,
)
from dns_inspector.services.direct_pptx import write_presentation
from dns_inspector.services.direct_report import (
    DirectReport,
    Sheet,
    only,
    with_errors,
    with_responses,
)
from dns_inspector.services.direct_service import DirectService, Loaded, RetestRow
from dns_inspector.services.direct_xlsx import write_workbook
from dns_inspector.services.export_service import _reserve, csv_safe
from dns_inspector.services.logo_service import LogoService

log = logging.getLogger(__name__)
_RULE = "=" * 80


class DirectFormat(StrEnum):
    XLSX = "xlsx"
    PPTX = "pptx"
    TXT = "txt"
    LOG = "log"
    JSON = "json"
    CSV = "csv"
    ZIP = "zip"

    @property
    def is_report(self) -> bool:
        return self in (DirectFormat.XLSX, DirectFormat.PPTX)


class Scope(StrEnum):
    ALL = "All Applications"
    SELECTED = "Selected Applications"
    RESPONSES = "HTTP Responses Only"
    ERRORS = "Connection Errors Only"
    FILTERED = "Filtered Results"


@dataclass(frozen=True, slots=True)
class ExportRequest:
    inspection_id: str
    format: DirectFormat
    settings: ReportSettings
    scope: Scope = Scope.ALL
    selected: frozenset[int] = frozenset()
    include_retests: bool = False  # replace results by reviewed retests
    query: ResultQuery | None = None  # of the Results tab, for the scope FILTERED


class DirectExports:
    def __init__(self, service: DirectService, logos: LogoService) -> None:
        self._service = service
        self._logos = logos

    # -- what goes in ----------------------------------------------------------------------------

    def report(self, request: ExportRequest) -> DirectReport:
        loaded = self._service.load(request.inspection_id)
        if not loaded.inspection.ended_at:
            raise ValidationError("Wait until the inspection has ended.")
        retests = self._service.retest_rows(loaded) if loaded.retests else []
        if request.include_retests:
            loaded = self._service.with_reviewed_retests(loaded)
        apps, origins, filter_text = self._apps(loaded, request), None, ""
        if request.scope is Scope.FILTERED:
            query = request.query
            if query is None or not query.is_active:
                raise ValidationError("Set a filter on the Results tab first.")
            filter_text = query.describe(filter_options(loaded.rows))
            origins = {
                r.target.index: listed
                for r in loaded.rows
                if (listed := query.origins(r)) is not None
            }
        if apps is not None:
            loaded = only(loaded, apps, origins)
            retests = [
                _limited(p, (origins or {}).get(p.original.target.index))
                for p in retests
                if p.original.target.index in apps
            ]
            if not loaded.rows:
                raise ValidationError("No application of this inspection is in the chosen scope.")
        parent = loaded.inspection.parent_id
        return DirectReport(
            loaded,
            replace(request.settings),
            tuple(retests),
            self._logos.load(request.settings.customer_logo) or b"",
            self._logos.load(request.settings.provider_logo) or b"",
            utc_now(),
            self._service.inspection(parent).started_at if parent else "",
            filter_text,
            {
                p.key: self._logos.provider(p.provider_id, p.logo)
                for p, _ in provider_counts(loaded.rows)
                if p
            },
        )

    @staticmethod
    def _apps(loaded: Loaded, request: ExportRequest) -> Collection[int] | None:
        match request.scope:
            case Scope.SELECTED:
                if not request.selected:
                    raise ValidationError("Select applications on the Results tab first.")
                return request.selected
            case Scope.FILTERED:
                query = request.query or ResultQuery()
                return {r.target.index for r in loaded.rows if query.matches(r)}
            case Scope.RESPONSES:
                return with_responses(loaded.rows)
            case Scope.ERRORS:
                return with_errors(loaded.rows)
        return None

    def summary(self, inspection_id: str, settings: ReportSettings) -> str:
        """The facts and findings of an ended inspection as text."""
        report = self.report(ExportRequest(inspection_id, DirectFormat.TXT, settings))
        w = report.words
        parts = [_header(report), w("findings")]
        parts += [f"- {text}" for text in report.findings()]
        parts += ["", w("limitations")] + [f"- {text}" for text in report.limitations()]
        return "\n".join(parts) + "\n"

    # -- writing ---------------------------------------------------------------------------------

    def export(self, folder: Path, request: ExportRequest) -> Path:
        """Write one file. An existing file is never replaced, and an incomplete one not kept."""
        report = self.report(request)
        inspection = report.loaded.inspection
        base = sanitize_filename(inspection.profile_name)
        kind = "Direct_Access" if request.format.is_report else "Direct_Access_Evidence"
        if inspection.kind is InspectionKind.RETEST:
            kind += "_Retest"
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        # Evidence with raw logs is internal, and does not lie beside the files for customers.
        target = folder / base / ("Direct Access" if request.format.is_report else "Evidence")
        try:
            target.mkdir(parents=True, exist_ok=True)
            path = _reserve(target, f"{base}_{kind}_{stamp}", request.format.value)
            try:
                self._write(path, request, report)
            except BaseException:
                path.unlink(missing_ok=True)
                raise
        except OSError as exc:
            log.error("Direct Access export failed: %s", exc.strerror or type(exc).__name__)
            raise ExportError(f"The file could not be written: {exc.strerror or exc}") from exc
        record = ExportRecord(utc_now(), request.format.value, path.name, request.scope.value)
        self._service.record_export(inspection.id, record)
        return path

    def _write(self, path: Path, request: ExportRequest, report: DirectReport) -> None:
        match request.format:
            case DirectFormat.XLSX:
                write_workbook(path, report)
            case DirectFormat.PPTX:
                write_presentation(path, report)
            case DirectFormat.JSON:
                path.write_text(self._json(report), "utf-8")
            case DirectFormat.CSV:
                path.write_bytes(_csv(report.origin_table()))
            case DirectFormat.TXT:
                path.write_text(_text(report), "utf-8")
            case DirectFormat.LOG:
                path.write_text(self._log(report), "utf-8")
            case DirectFormat.ZIP:
                self._bundle(path, report)

    def _entries(self, report: DirectReport) -> list[tuple[str, LogEntry]]:
        """Logs of this inspection, and of the retests of its applications."""
        listed = {
            (r.target.index, origin)
            for r in report.rows
            for origin in (APP_LEVEL, *(o.index for o in r.listed))
        }
        own = report.loaded.inspection
        found = [("", e) for e in self._service.logs(own.id) if (e.app, e.origin) in listed]
        for retest in reversed(report.loaded.retests):
            moment = report.moment(retest.started_at)
            stamp = f"{moment:%Y-%m-%d_%H%M%S}_{retest.id[:6]}"
            found += [
                (stamp, e) for e in self._service.logs(retest.id) if (e.app, e.origin) in listed
            ]
        return found

    def _log(self, report: DirectReport) -> str:
        parts = [_header(report)]
        for retest, entry in self._entries(report):
            title = f"Retest {retest}, {entry.stage.label}" if retest else entry.stage.label
            parts.append(f"{_RULE}\n{_place(report, entry)} - {title}\n{_RULE}\n{entry.text}")
        return "\n".join(parts)

    def _json(self, report: DirectReport) -> str:
        loaded = report.loaded
        inspection = asdict(loaded.inspection)
        inspection["settings"] = loaded.inspection.settings.to_dict()
        inspection.pop("targets")
        inspection["mapping"] = _used_rules(report)
        inspection["report"] = {
            k: v for k, v in inspection["report"].items() if not k.endswith("logo")
        }
        data = {
            "format": "dns-inspector-direct-access",
            "format_version": 3,  # 2: route status and mapping rules, 3: combined results
            "application": f"{APP_NAME} {__version__}",
            "created_at": report.created_at,
            "filter": report.filter_text,
            "inspection": inspection,
            "includes_retests": [i.id for i in loaded.included],
            "retests": [
                {"id": i.id, "started_at": i.started_at, "status": i.status.value}
                for i in loaded.retests
            ],
            "applications": [_app_json(row) for row in report.rows],
            "assessment_history": [
                asdict(r)
                for r in loaded.records
                if r.app in {row.target.index for row in report.rows}
            ],
        }
        return json.dumps(data, ensure_ascii=False, indent=2) + "\n"

    def _bundle(self, path: Path, report: DirectReport) -> None:
        """Reports for the customer and internal evidence, in folders of their own."""
        base = sanitize_filename(report.loaded.inspection.profile_name)
        with tempfile.TemporaryDirectory(prefix="dns-inspector-") as name:
            work = Path(name)
            write_workbook(work / "report.xlsx", report)
            write_presentation(work / "report.pptx", report)
            files: list[tuple[str, bytes | Path]] = [
                (f"Reports/{base}_Direct_Access.xlsx", work / "report.xlsx"),
                (f"Reports/{base}_Direct_Access.pptx", work / "report.pptx"),
                ("Data/inspection.json", self._json(report).encode("utf-8")),
                ("Data/applications.csv", _csv(report.application_results())),
                ("Data/dns.csv", _csv(report.dns_evidence())),
                ("Data/origins.csv", _csv(report.origin_table())),
                ("Data/retests.csv", _csv(report.retest_comparison())),
                ("Raw Logs/Summary.txt", _text(report).encode("utf-8")),
            ]
            files += self._log_files(report)
            sums: list[tuple[str, str, int]] = []
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as out:
                for place, content in files:
                    if isinstance(content, Path):
                        digest = hashlib.sha256(content.read_bytes()).hexdigest()
                        size = content.stat().st_size
                        out.write(content, place)
                    else:
                        digest, size = hashlib.sha256(content).hexdigest(), len(content)
                        out.writestr(place, content)
                    sums.append((place, digest, size))
                manifest = self._manifest(report, sums)
                out.writestr("Manifest.json", manifest)
                sums.append(("Manifest.json", hashlib.sha256(manifest).hexdigest(), len(manifest)))
                out.writestr(
                    "SHA256SUMS.txt", "".join(f"{d}  {p}\n" for p, d, _ in sums).encode("utf-8")
                )

    @staticmethod
    def _manifest(report: DirectReport, sums: Iterable[tuple[str, str, int]]) -> bytes:
        i = report.loaded.inspection
        data = {
            "created_at": report.created_at,
            "created_by": f"{APP_NAME} {__version__}",
            "inspection": {
                "id": i.id, "kind": i.kind.value, "status": i.status.value,
                "started_at": i.started_at, "ended_at": i.ended_at, "retest_of": i.parent_id,
                "profile": i.profile_name,
            },
            "retests": [r.id for r in report.loaded.retests],
            "redaction": "Cookies, credentials, tokens and page contents are left out.",
            "for_customers": "Reports/",
            "internal_evidence": ["Raw Logs/", "Data/"],
            "files": [{"path": p, "sha256": d, "size": s} for p, d, s in sums],
        }  # fmt: skip
        return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

    def _log_files(self, report: DirectReport) -> list[tuple[str, bytes]]:
        folders = {Stage.DNS: "DNS", Stage.NORMAL: "Normal Access", Stage.DIRECT: "Direct Access"}
        found = []
        for retest, entry in self._entries(report):
            row = report.loaded.row(entry.app)
            assert row is not None
            name = f"{entry.app + 1:04d}_{sanitize_filename(row.target.name, 'Application')}"
            if entry.origin != APP_LEVEL:
                name += f"_origin_{entry.origin + 1:02d}"
            if retest:
                place = f"Raw Logs/Retest/{retest}/{name}_{entry.stage.value}.log"
            else:
                place = f"Raw Logs/{folders[entry.stage]}/{name}.log"
            found.append((place, f"{_place(report, entry)}\n\n{entry.text}".encode()))
        return found


# -- text, csv and json ----------------------------------------------------------------------


def _header(report: DirectReport) -> str:
    facts = "\n".join(f"{name}: {value}" for name, value in report.facts())
    return f"{_RULE}\n{report.title}\n{_RULE}\n{facts}\n"


def _place(report: DirectReport, entry: LogEntry) -> str:
    row = report.loaded.row(entry.app)
    assert row is not None
    text = f"{row.target.name} ({row.target.domain})"
    if entry.origin == APP_LEVEL:
        return text
    # A retest uses the inventory of the original, so the positions are the same.
    return f"{text}, origin {row.target.origins[entry.origin].label}"


def _text(report: DirectReport) -> str:
    w = report.words
    parts = [_header(report), w("findings")]
    parts += [f"- {text}" for text in report.findings()]
    parts += ["", w("limitations")] + [f"- {text}" for text in report.limitations()]
    for sheet in report.sheets()[:-1]:
        parts += ["", _RULE, sheet.name.upper(), _RULE]
        if not sheet.rows:
            parts.append(sheet.empty or w("nothing"))
        for row in sheet.rows:
            for (name, _), value in zip(sheet.columns, row, strict=True):
                if value not in ("", None):
                    shown = str(value).replace("\n", "\n    ")
                    parts.append(f"{name}: {shown}")
            parts.append("-" * 80)
    return "\n".join(parts) + "\n"


def _limited(pair: RetestRow, scope: frozenset[int] | None) -> RetestRow:
    """Both sides of a retest with the origins of a filtered report."""
    latest = replace(pair.latest, scope=scope) if pair.latest else None
    return replace(pair, original=replace(pair.original, scope=scope), latest=latest)


def _used_rules(report: DirectReport) -> list[dict]:
    """The built-in rules, and only those of the user's references that this evidence names.
    Others can belong to another customer."""
    named = {
        name
        for row in report.rows
        for provider in (*row.detected, *([row.expected] if row.expected else []))
        for name in provider.references
    }
    return [
        asdict(r)
        for r in report.loaded.inspection.mapping
        if r.id.startswith(PRESET_PREFIX) or r.name in named
    ]


def _csv(sheet: Sheet) -> bytes:
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow([csv_safe(title) for title, _ in sheet.columns])
    writer.writerows([csv_safe(value) for value in row] for row in sheet.rows)
    return out.getvalue().encode("utf-8-sig")


def _app_json(row) -> dict:
    target = asdict(row.target)
    target["path"] = redact_text(row.target.path)
    return {
        "target": target,
        "dns": asdict(row.evidence.dns) if row.evidence.dns else None,
        "normal_access": asdict(row.evidence.normal) if row.evidence.normal else None,
        "origins": [
            {
                "configured": asdict(o.origin) if o.origin else None,
                "observed": asdict(o.exchange),
                "automatic_result": o.automatic.value,
                "reason": o.reason,
                "manual_assessment": asdict(o.manual) if o.manual else None,
                "final_assessment": o.final.value,
                "combined_result": o.combined.value,
            }
            for o in row.listed
        ],
        "origins_outside_the_filter": len(row.origins) - len(row.listed),
        "automatic_result": row.automatic.value,
        "manual_assessment": asdict(row.manual) if row.manual else None,
        "final_assessment": row.final.value,
        "combined_result": row.combined.value,
        "remediation": row.remediation.value,
    }
