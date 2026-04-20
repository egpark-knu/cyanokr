"""Regenerate `manuscript/references.bib` from the verified entries in
`manuscript/references.md` v0.2.

This is a lightweight markdown -> BibTeX converter that picks up entries
tagged VERIFIED (or PARTIAL with a usable DOI). Entries tagged
HALLUCINATED_LIKELY or NOT_FOUND are skipped.

Usage:
    .venv/bin/python scripts/regenerate_bibtex.py
"""
from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
REFS_MD = REPO / "manuscript" / "references.md"
BIB_OUT = REPO / "manuscript" / "references.bib"


def _strip_strikethrough(text: str) -> str:
    """Remove ~~...~~ strikethrough blocks (removed / replaced entries)."""
    return re.sub(r"~~.*?~~", "", text, flags=re.DOTALL)


def _entries(text: str) -> list[str]:
    text = _strip_strikethrough(text)
    # Each bullet starting with "- **" is a candidate entry.
    lines = text.splitlines()
    out = []
    buf: list[str] = []
    for ln in lines:
        if ln.startswith("- **"):
            if buf:
                out.append("\n".join(buf).strip())
            buf = [ln]
        elif buf:
            if ln.startswith("- ") or ln.startswith("##") or ln.startswith("---"):
                out.append("\n".join(buf).strip())
                buf = []
                if ln.startswith("- "):
                    buf = [ln]
            else:
                buf.append(ln)
    if buf:
        out.append("\n".join(buf).strip())
    return [e for e in out if e]


def _is_verified(entry: str) -> bool:
    """Keep VERIFIED and PARTIAL entries that carry at least a DOI or URL."""
    if "HALLUCINATED_LIKELY" in entry:
        return False
    if "NOT_FOUND" in entry:
        return False
    if "VERIFIED" in entry:
        return True
    if "PARTIAL" in entry and ("doi.org" in entry or "eur-lex" in entry
                              or "arxiv" in entry or "WHO" in entry or "EPA" in entry):
        return True
    return False


def _extract_cite_key(entry: str) -> str:
    m = re.match(r"- \*\*([^*]+)\*\*", entry)
    if not m:
        return "unknown"
    head = m.group(1)
    # e.g. "Paerl, H. W. & Huisman, J. 2008"
    # Make a compact cite key: first surname + year + first word of title if present
    surname_m = re.search(r"([A-Z][a-zA-Z]+)", head)
    year_m = re.search(r"(\d{4})", head)
    surname = surname_m.group(1) if surname_m else "Anon"
    year = year_m.group(1) if year_m else "nd"
    return f"{surname}{year}"


def _extract_title(entry: str) -> str:
    m = re.search(r"\"([^\"]+)\"", entry)
    return m.group(1) if m else ""


def _extract_journal(entry: str) -> str:
    m = re.search(r"\*([^*]+)\*(?!\*)", entry.replace("**", ""))
    return m.group(1).strip() if m else ""


def _extract_doi(entry: str) -> str:
    m = re.search(r"DOI:\s*\[([^\]]+)\]", entry)
    if m:
        return m.group(1).strip()
    m = re.search(r"doi\.org/([\w./-]+)", entry)
    return m.group(1).strip() if m else ""


def _extract_authors(entry: str) -> str:
    m = re.match(r"- \*\*([^*]+)\*\*", entry)
    if not m:
        return ""
    head = m.group(1)
    # Remove trailing year if present
    head = re.sub(r"\s+\d{4}\s*$", "", head).strip().rstrip(",")
    # Normalize " & " -> " and "
    return head.replace(" & ", " and ")


def _extract_year(entry: str) -> str:
    m = re.search(r"\b(19|20)\d{2}\b", entry)
    return m.group(0) if m else ""


def _extract_url(entry: str) -> str:
    m = re.search(r"https?://[^\s)\]]+", entry)
    return m.group(0) if m else ""


def _format_bibtex(entry: str) -> str | None:
    if not _is_verified(entry):
        return None
    key = _extract_cite_key(entry)
    kind = "article"
    title = _extract_title(entry) or "[TITLE NOT EXTRACTED]"
    journal = _extract_journal(entry)
    doi = _extract_doi(entry)
    authors = _extract_authors(entry) or "Anonymous"
    year = _extract_year(entry) or "n.d."
    url = _extract_url(entry)
    if journal.lower().startswith("arxiv") or "arxiv" in entry.lower():
        kind = "misc"
    lines = [f"@{kind}{{{key},"]
    lines.append(f"  author  = {{{authors}}},")
    lines.append(f"  title   = {{{title}}},")
    if journal:
        lines.append(f"  journal = {{{journal}}},")
    lines.append(f"  year    = {{{year}}},")
    if doi:
        lines.append(f"  doi     = {{{doi}}},")
    if url:
        lines.append(f"  url     = {{{url}}},")
    lines.append("}")
    return "\n".join(lines)


def main() -> None:
    if not REFS_MD.exists():
        raise SystemExit(f"references.md not found at {REFS_MD}")
    text = REFS_MD.read_text(encoding="utf-8")
    entries = _entries(text)
    out: list[str] = [
        "% Generated from manuscript/references.md v0.2 by",
        "% scripts/regenerate_bibtex.py on 2026-04-14.",
        "% Ghost-citation entries flagged HALLUCINATED_LIKELY or NOT_FOUND are",
        "% intentionally excluded. Re-run with `make bibtex` after editing",
        "% references.md.",
        "",
    ]
    kept = 0
    for e in entries:
        bib = _format_bibtex(e)
        if bib:
            out.append(bib)
            out.append("")
            kept += 1
    BIB_OUT.write_text("\n".join(out), encoding="utf-8")
    print(f"Wrote {BIB_OUT} with {kept} verified / partial entries.")


if __name__ == "__main__":
    main()
