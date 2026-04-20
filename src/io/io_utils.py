"""I/O utilities — shared encoding-safe file reading.

All user-data file reading should use these functions
to handle UTF-16, GB18030, cp949 etc. transparently.
"""
from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

from tools.common.contracts import normalize_contract_statuses as _normalize_contract_statuses

logger = logging.getLogger(__name__)

ENCODINGS_CHINA = ["utf-8", "utf-8-sig", "gb18030", "gbk", "gb2312", "utf-16"]
ENCODINGS_KOREA = ["utf-8", "utf-8-sig", "cp949", "euc-kr", "utf-16"]
ENCODINGS_ALL = ENCODINGS_KOREA + [enc for enc in ENCODINGS_CHINA if enc not in ENCODINGS_KOREA]
DEFAULT_ENCODINGS = ENCODINGS_KOREA + [enc for enc in ENCODINGS_CHINA if enc not in ENCODINGS_KOREA]
PREFERRED_SCRIPT = "korea"


def _detect_bom_encoding(path: str | Path) -> str | None:
    raw = Path(path).read_bytes()[:4]
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return "utf-16"
    if raw[:3] == b"\xef\xbb\xbf":
        return "utf-8-sig"
    return None


def _script_counts(text: str) -> dict[str, int]:
    counts = {"ascii": 0, "hangul": 0, "cjk": 0, "odd": 0, "replacement": 0}
    for ch in text:
        code = ord(ch)
        if ch == "�":
            counts["replacement"] += 1
        elif code < 128:
            counts["ascii"] += 1
        elif 0xAC00 <= code <= 0xD7A3 or 0x1100 <= code <= 0x11FF or 0x3130 <= code <= 0x318F:
            counts["hangul"] += 1
        elif 0x4E00 <= code <= 0x9FFF:
            counts["cjk"] += 1
        elif ch.isprintable():
            counts["odd"] += 1
    return counts


def _utf8_preview_is_plausible(path: str | Path) -> bool:
    sample = Path(path).read_bytes()[:8192]
    try:
        text = sample.decode("utf-8")
    except UnicodeDecodeError:
        return False

    counts = _script_counts(text)
    non_ascii = counts["hangul"] + counts["cjk"] + counts["odd"] + counts["replacement"]
    if counts["replacement"] > 0:
        return False
    if non_ascii == 0:
        return True
    if PREFERRED_SCRIPT == "korea":
        return counts["hangul"] > 0 and counts["odd"] <= counts["hangul"]
    return counts["cjk"] > 0 and counts["odd"] <= counts["cjk"]


def _build_encoding_candidates(path: str | Path, encodings: list[str] | None = None) -> list[str]:
    if encodings is not None:
        seen = set()
        ordered = []
        for enc in encodings:
            if enc not in seen:
                seen.add(enc)
                ordered.append(enc)
        return ordered

    bom = _detect_bom_encoding(path)
    if bom:
        return [bom] + [enc for enc in DEFAULT_ENCODINGS if enc != bom]

    if _utf8_preview_is_plausible(path):
        return list(DEFAULT_ENCODINGS)

    non_utf = [enc for enc in DEFAULT_ENCODINGS if enc not in ("utf-8", "utf-8-sig")]
    utf = [enc for enc in DEFAULT_ENCODINGS if enc in ("utf-8", "utf-8-sig")]
    return non_utf + utf


def safe_read_csv(
    path: str | Path,
    encodings: list[str] | None = None,
    **kwargs,
) -> pd.DataFrame:
    """Read CSV/TXT with automatic encoding detection.

    BOM is honored first. Without BOM, project-preferred encodings are tried in
    an order that avoids common mojibake cases for cp949/gb18030 text.
    """
    path = str(path)
    last_error = None

    for enc in _build_encoding_candidates(path, encodings):
        try:
            return pd.read_csv(path, encoding=enc, **kwargs)
        except (UnicodeDecodeError, UnicodeError):
            last_error = enc
            continue
        except Exception:
            raise

    logger.warning("All encodings failed for %s (last=%s), using utf-8 with errors='ignore'", path, last_error)
    return pd.read_csv(path, encoding="utf-8", encoding_errors="ignore", **kwargs)


def safe_read_text(
    path: str | Path,
    encodings: list[str] | None = None,
) -> str:
    """Read text file with automatic encoding detection."""
    path = str(path)
    for enc in _build_encoding_candidates(path, encodings):
        try:
            with open(path, "r", encoding=enc) as f:
                return f.read()
        except (UnicodeDecodeError, UnicodeError):
            continue

    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def normalize_contract_statuses(obj):
    """Normalize public response payloads to the shared status contract."""
    return _normalize_contract_statuses(obj)
