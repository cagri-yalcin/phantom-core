"""JSON and CSV report serialisation.

Both formats carry the three counts the contract asks for (valid, duplicate,
invalid) and every finding's evidence and risk justification. The JSON form is
the complete record; the CSV form is one row per finding with the contributions
flattened, because that is what opens in a spreadsheet.
"""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Callable
from typing import Any

from phantom_core.domain.errors import UnsupportedFormatError
from phantom_core.domain.models import AnalysisResult
from phantom_core.report.attack import techniques_for
from phantom_core.report.hints import hints_for

#: A spreadsheet treats a cell that starts with one of these as a formula.
#: Event fields come from the untrusted input file, so an ``event_id`` such as
#: ``=HYPERLINK(...)`` would run when an analyst opens the CSV report.
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _text_cell(value: str) -> str:
    """Neutralise spreadsheet formula injection (OWASP "CSV Injection").

    A leading apostrophe makes Excel, LibreOffice and Google Sheets show the
    text as text. Only free-text columns pass through here; numeric columns
    are written by the report itself and keep their sign.
    """
    return f"'{value}" if value.startswith(_FORMULA_PREFIXES) else value


def _summary(result: AnalysisResult) -> dict[str, Any]:
    return {
        "valid_events": result.ingest.valid_count,
        "duplicate_records": result.ingest.duplicate_count,
        "invalid_records": result.ingest.invalid_count,
        "total_records": result.ingest.total_records,
        "incidents": len(result.incidents),
        "findings": len(result.findings),
    }


class JsonReportWriter:
    """Full result as a single JSON document."""

    format_name = "json"

    def write(self, result: AnalysisResult) -> str:
        run = result.run
        hints = hints_for(result.findings)
        payload: dict[str, Any] = {
            "run": {
                "run_id": run.run_id,
                "status": run.status.value,
                "created_at": run.created_at.isoformat(),
                "reference_time": run.reference_time.isoformat() if run.reference_time else None,
                "fingerprint": {
                    "value": run.fingerprint.value,
                    "data_hash": run.fingerprint.data_hash,
                    "config_hash": run.fingerprint.config_hash,
                    "ruleset_version": run.fingerprint.ruleset_version,
                    "code_version": run.fingerprint.code_version,
                },
            },
            "summary": _summary(result),
            "rejected_records": [
                {"line_no": r.line_no, "reasons": list(r.reasons), "raw": dict(r.raw)}
                for r in result.ingest.rejected
            ],
            "duplicate_records": [
                {"line_no": d.line_no, "event_id": d.event_id, "identical": d.identical}
                for d in result.ingest.duplicates
            ],
            "incidents": [
                {
                    "incident_id": i.incident_id,
                    "actors": sorted(i.actors),
                    "assets": sorted(i.assets),
                    "started_at": i.started_at.isoformat(),
                    "ended_at": i.ended_at.isoformat(),
                    "stages": [s.value for s in i.stages],
                    "event_ids": list(i.event_ids),
                }
                for i in result.incidents
            ],
            "findings": [
                {
                    "finding_id": f.finding_id,
                    "rule_id": f.rule_id,
                    "plugin": f.plugin,
                    "title": f.title,
                    "incident_id": f.incident_id,
                    "evidence": list(f.evidence),
                    "attack": [t.as_dict() for t in techniques_for(f.rule_id)],
                    "details": dict(f.details),
                    "hint": hints[f.finding_id].as_dict() if f.finding_id in hints else None,
                    "risk": None
                    if f.risk is None
                    else {
                        "score": f.risk.score,
                        "level": f.risk.level.value,
                        "raw": f.risk.raw,
                        "contributions": [
                            {
                                "name": c.name,
                                "value": c.value,
                                "weight": c.weight,
                                "inputs": dict(c.inputs),
                                "reason": c.reason,
                            }
                            for c in f.risk.contributions
                        ],
                    },
                }
                for f in result.findings
            ],
            "plugin_runs": [
                {
                    "plugin": p.plugin,
                    "status": p.status.value,
                    "duration_ms": p.duration_ms,
                    "findings": p.finding_count,
                    "error": p.error,
                }
                for p in result.plugin_runs
            ],
        }
        return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


class CsvReportWriter:
    """One row per finding, with the risk justification flattened into a column."""

    format_name = "csv"

    def write(self, result: AnalysisResult) -> str:
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(
            [
                "run_id", "finding_id", "rule_id", "plugin", "incident_id", "score",
                "level", "raw_score", "evidence", "title", "risk_justification",
                "attack_techniques", "hint",
            ]
        )
        hints = hints_for(result.findings)
        for finding in result.findings:
            risk = finding.risk
            hint = hints.get(finding.finding_id)
            justification = (
                " | ".join(f"{c.name} {c.value:+.2f}: {c.reason}" for c in risk.contributions)
                if risk
                else ""
            )
            writer.writerow(
                [
                    _text_cell(result.run.run_id),
                    _text_cell(finding.finding_id),
                    _text_cell(finding.rule_id),
                    _text_cell(finding.plugin),
                    _text_cell(finding.incident_id or ""),
                    f"{risk.score:.2f}" if risk else "",
                    risk.level.value if risk else "",
                    f"{risk.raw:.6f}" if risk else "",
                    _text_cell(";".join(finding.evidence)),
                    _text_cell(finding.title),
                    _text_cell(justification),
                    _text_cell(";".join(t.technique_id for t in techniques_for(finding.rule_id))),
                    _text_cell(hint.text if hint else ""),
                ]
            )
        writer.writerow([])
        writer.writerow(["summary_key", "summary_value"])
        for key, value in _summary(result).items():
            writer.writerow([key, value])
        return buffer.getvalue()


class AttackLayerWriter:
    """The run's ATT&CK techniques as a MITRE ATT&CK Navigator layer (format 4.5).

    Open the file in the Navigator ("Open Existing Layer" > "Upload from local")
    and the techniques this run found are coloured by their highest finding
    score. Each technique's comment and metadata name the rules and findings
    behind it, so the picture leads back to the evidence. Sub-techniques show
    under their parent. Deterministic like the other reports: same run, same bytes.
    """

    format_name = "attack-layer"

    def write(self, result: AnalysisResult) -> str:
        by_technique: dict[str, list[Any]] = {}
        for finding in result.findings:
            for technique in techniques_for(finding.rule_id):
                by_technique.setdefault(technique.technique_id, []).append(finding)

        entries: dict[str, dict[str, Any]] = {}
        for technique_id in sorted(by_technique):
            findings = sorted(
                by_technique[technique_id],
                key=lambda f: (-(f.risk.score if f.risk else 0.0), f.finding_id),
            )
            top = findings[0]
            rules = sorted({f.rule_id for f in findings})
            entries[technique_id] = {
                "techniqueID": technique_id,
                "score": round(top.risk.score, 2) if top.risk else 0,
                "comment": f"{len(findings)} finding(s) from {', '.join(rules)}",
                "metadata": [
                    {"name": "rules", "value": ", ".join(rules)},
                    {"name": "top finding", "value": f"{top.finding_id} {top.title}"},
                ],
                "enabled": True,
            }
        for technique_id in list(entries):
            parent = technique_id.split(".")[0]
            if parent != technique_id:
                entries.setdefault(parent, {"techniqueID": parent, "enabled": True})
                entries[parent]["showSubtechniques"] = True

        # Named by the run fingerprint, not the run id: the same data and
        # configuration give the same file, wherever and whenever it is made.
        fingerprint = result.run.fingerprint.value[:12]
        layer: dict[str, Any] = {
            "name": f"Phantom Core {fingerprint}",
            "domain": "enterprise-attack",
            "description": (
                f"Techniques behind the findings of the run with fingerprint {fingerprint}. "
                "Score = highest finding score."
            ),
            "techniques": [entries[k] for k in sorted(entries)],
            "gradient": {"colors": ["#ffffff", "#ff6666"], "minValue": 0, "maxValue": 100},
            "legendItems": [],
            "hideDisabled": False,
        }
        return json.dumps(layer, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


ReportWriterFactory = Callable[[], "JsonReportWriter | CsvReportWriter | AttackLayerWriter"]

_WRITERS: dict[str, ReportWriterFactory] = {
    "json": JsonReportWriter,
    "csv": CsvReportWriter,
    "attack-layer": AttackLayerWriter,
}


def writer_for(format_name: str) -> JsonReportWriter | CsvReportWriter | AttackLayerWriter:
    try:
        return _WRITERS[format_name.lower()]()
    except KeyError:
        supported = ", ".join(sorted(_WRITERS))
        raise UnsupportedFormatError(
            f"no report writer for '{format_name}'; supported: {supported}"
        ) from None
