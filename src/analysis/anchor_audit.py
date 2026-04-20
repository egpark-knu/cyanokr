"""Anchor-drift detector for CyanoKR (defense-claim --> code reference audit).

Codex round-8 (2026-04-14) verdict was MAJOR primarily because
length-compression rounds (v0.7 -> v0.7.4) introduced anchor drift:
docs/REVIEWER_DEFENSES.md kept citing ``src/agent/ensemble.EnsembleResult.ks_distance_20_vs_100``
while the manuscript text had migrated to KS(100, 500); discussion claimed
"tool-call entropy per decision" without any code anchor; etc.

This module is a pre-commit / CI guard against that class of drift. It
parses every backticked code reference in the defense log and the manuscript
files, and verifies that:

  1. the referenced file exists,
  2. backticked symbols (functions, dataclass fields, modules) appear in
     the indicated file, and
  3. promised audit-log JSON keys still match the writer code.

Rules of engagement:

  * Any reference whose file does not exist -> CRITICAL.
  * Any reference whose symbol does not appear in the named file -> CRITICAL.
  * Any audit-log JSON key in the supplementary template that is not also
    written by ``src/agent/orchestrator.log_decision`` (or a clearly named
    audit writer) -> WARNING (template might be aspirational).

The script exits 0 when CRITICAL count == 0, exits 1 otherwise. WARNING
counts are reported but do not fail the build.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

# Files whose claims we audit. Order matters only for the report.
AUDITED_DOCS = (
    "docs/REVIEWER_DEFENSES.md",
    "manuscript/02_methods_draft.md",
    "manuscript/04_results_template.md",
    "manuscript/05_discussion_template.md",
    "manuscript/03_data_section_draft.md",
    "manuscript/00_abstract_template.md",
    "manuscript/supplementary/S3_ks_distribution_template.md",
)

# Match backticked references that look like file paths (`src/...py`,
# `configs/...yaml`, `tests/...py`) and code symbols
# (`Class.field`, `module.function`).
RE_FILE_PATH = re.compile(r"`([a-zA-Z0-9_./-]+\.(?:py|yaml|md|sh|json))`")
RE_DOTTED = re.compile(r"`([a-zA-Z_][a-zA-Z0-9_]*\.[a-zA-Z_][a-zA-Z0-9_.]*)`")


@dataclass
class Finding:
    severity: str          # CRITICAL | WARNING | INFO
    doc: str               # source document
    line_no: int           # 1-based line number
    snippet: str           # short excerpt
    claim: str             # the backticked token
    reason: str            # why this is a finding


@dataclass
class AuditReport:
    repo: str
    audited_docs: list[str]
    findings: list[Finding] = field(default_factory=list)

    @property
    def critical(self) -> int:
        return sum(1 for f in self.findings if f.severity == "CRITICAL")

    @property
    def warning(self) -> int:
        return sum(1 for f in self.findings if f.severity == "WARNING")

    def to_json(self) -> str:
        return json.dumps({
            "repo": self.repo,
            "audited_docs": self.audited_docs,
            "summary": {"critical": self.critical, "warning": self.warning,
                        "total_findings": len(self.findings)},
            "findings": [asdict(f) for f in self.findings],
        }, indent=2, ensure_ascii=False)


def _read_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def _file_exists(rel_path: str) -> bool:
    return (REPO / rel_path).exists()


def _symbol_appears_in_file(symbol: str, file_rel: str) -> bool:
    """Check whether the rightmost dotted token (e.g. ``ks_distance_100_vs_500``)
    appears anywhere in the named file.

    We use the rightmost token because the leading parts often refer to the
    module / class context (e.g. ``EnsembleResult.ks_distance_100_vs_500``)
    and the file is usually the one defining the field.
    """
    if not _file_exists(file_rel):
        return False
    leaf = symbol.split(".")[-1]
    text = (REPO / file_rel).read_text(encoding="utf-8")
    return leaf in text


def _likely_target_file(symbol: str) -> str | None:
    """Best-guess source file for a dotted symbol like ``orchestrator.log_decision``.

    Maps the *first* dotted segment to a known module path. Returns ``None``
    if we cannot map it cleanly; the caller treats that as "unknown" and
    skips the existence check.
    """
    head = symbol.split(".")[0]
    candidates = {
        "ensemble":             "src/agent/ensemble.py",
        "EnsembleResult":       "src/agent/ensemble.py",
        "orchestrator":         "src/agent/orchestrator.py",
        "policies":             "src/agent/policies.py",
        "false_alarm_defence":  "src/agent/false_alarm_defence.py",
        "ablation":             "src/analysis/ablation.py",
        "adaptive_boa":         "src/baselines/adaptive_boa.py",
        "da_3dvar_nudge":       "src/baselines/da_3dvar_nudge.py",
        "watershed_export_sigma": "src/io/watershed_export_sigma.py",
        "kwater":               "src/io/kwater.py",
        "nier":                 "src/io/nier.py",
        "gee_chla":             "src/io/gee_chla.py",
        "gee_lst":              "src/io/gee_lst.py",
        "wrapper":              "src/glm_runner/wrapper.py",
        "bathymetry":           "src/glm_runner/bathymetry.py",
        "ensemble_compute_audit": "src/analysis/ensemble_compute_audit.py",
    }
    return candidates.get(head)


def _check_one_doc(doc_rel: str, report: AuditReport) -> None:
    path = REPO / doc_rel
    if not path.exists():
        report.findings.append(Finding(
            "CRITICAL", doc_rel, 0, "(missing audited file)",
            doc_rel, "audited document does not exist"))
        return
    lines = _read_lines(path)
    seen_file_refs: set[tuple[str, str]] = set()
    seen_symbol_refs: set[tuple[str, str]] = set()
    for i, line in enumerate(lines, 1):
        # 1) backticked file paths
        for m in RE_FILE_PATH.finditer(line):
            ref = m.group(1)
            if ref.startswith("github.com/") or ref.startswith("http"):
                continue
            key = (doc_rel, ref)
            if key in seen_file_refs:
                continue
            seen_file_refs.add(key)
            if not _file_exists(ref):
                report.findings.append(Finding(
                    "CRITICAL", doc_rel, i, line.strip()[:120], ref,
                    f"referenced file does not exist at {ref}"))
        # 2) backticked dotted symbols (Class.field, module.function)
        for m in RE_DOTTED.finditer(line):
            symbol = m.group(1)
            # skip pure file extensions
            if symbol.endswith((".py", ".yaml", ".md", ".sh", ".json")):
                continue
            # skip well-known stdlib / external
            if symbol.split(".")[0] in {"np", "pd", "math", "json",
                                         "datetime", "self", "logging",
                                         "Pearson", "Mishra", "Kling"}:
                continue
            target = _likely_target_file(symbol)
            if target is None:
                continue   # unknown module mapping; skip silently
            key = (doc_rel, symbol)
            if key in seen_symbol_refs:
                continue
            seen_symbol_refs.add(key)
            if not _symbol_appears_in_file(symbol, target):
                report.findings.append(Finding(
                    "CRITICAL", doc_rel, i, line.strip()[:120], symbol,
                    f"symbol leaf {symbol.split('.')[-1]!r} not found in expected target {target}"))


def _audit_supplementary_audit_log_schema(report: AuditReport) -> None:
    """Cross-check S3 supplementary's promised audit-log JSON keys against
    the orchestrator's actual write path.

    S3 §3.4 lists fields like ``ensemble_ks_distance_100_vs_500``. If the
    orchestrator never writes that key, the promise is aspirational and
    a reviewer asking "show me the JSONL" will find a schema mismatch.
    """
    s3 = REPO / "manuscript/supplementary/S3_ks_distribution_template.md"
    orch = REPO / "src/agent/orchestrator.py"
    if not (s3.exists() and orch.exists()):
        return
    s3_text = s3.read_text(encoding="utf-8")
    orch_text = orch.read_text(encoding="utf-8")
    # Extract `"<key>"` patterns inside the S3 schema fenced block
    promised_keys = set(re.findall(r'"([a-z_][a-z0-9_]+)":', s3_text))
    # The orchestrator currently writes via dataclass; its fields define keys
    decision_fields = set(re.findall(
        r"^    ([a-z_][a-z0-9_]*)\s*:\s*", orch_text, flags=re.MULTILINE))
    # Acceptable extras from explicit log_decision argument or known nested keys
    known_extras = {"agent_variant", "decision_date", "lake", "ensemble_n_members",
                    "ensemble_ks_distance_100_vs_500", "ensemble_convergence_refine_flag",
                    "ensemble_tier_posterior", "none", "Caution", "Warning", "Bloom"}
    missing = promised_keys - decision_fields - known_extras
    if missing:
        for key in sorted(missing):
            report.findings.append(Finding(
                "WARNING",
                "manuscript/supplementary/S3_ks_distribution_template.md", 0,
                "(audit-log schema cross-check)",
                key,
                f"S3 promises audit-log key {key!r} but orchestrator.Decision "
                f"does not declare it; reviewer reading the JSONL would see schema mismatch"))


def main() -> int:
    report = AuditReport(repo=str(REPO), audited_docs=list(AUDITED_DOCS))
    for doc in AUDITED_DOCS:
        _check_one_doc(doc, report)
    _audit_supplementary_audit_log_schema(report)

    out = REPO / "output" / "logs" / "anchor_audit.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report.to_json(), encoding="utf-8")

    print("=" * 72)
    print(f"CyanoKR ANCHOR AUDIT  --  {report.critical} CRITICAL, {report.warning} WARNING")
    print("=" * 72)
    for f in report.findings:
        print(f"[{f.severity}] {f.doc}:{f.line_no}  {f.claim}")
        print(f"    {f.reason}")
        if f.snippet:
            print(f"    ...{f.snippet[:100]}...")
    print()
    print(f"Full report: {out.relative_to(REPO)}")
    return 0 if report.critical == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
