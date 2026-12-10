"""输出语言漂移的只读诊断。

模型偶尔会忽略 ``output_language``，直接沿用证据或上游分析的语言。
这里只做告警，不改变角色输出，也不阻断流程。
"""

from __future__ import annotations

import logging
import re
from typing import Any

_CJK_PATTERN = re.compile(r"[\u4e00-\u9fff]")
_LATIN_PATTERN = re.compile(r"[A-Za-z]")
_CJK_LANGUAGES = {
    "zh",
    "zh-cn",
    "zh-tw",
    "zh-hans",
    "zh-hant",
    "cn",
    "chinese",
    "中文",
    "汉语",
    "简体中文",
    "繁體中文",
}


def _counts(text: str) -> tuple[int, int]:
    return len(_CJK_PATTERN.findall(text)), len(_LATIN_PATTERN.findall(text))


def detect_language(text: str) -> str | None:
    """Return ``zh``/``en``/``mixed`` for long enough text, else ``None``."""
    cjk, latin = _counts(text or "")
    total = cjk + latin
    if total < 80:
        return None
    ratio = cjk / total
    if ratio >= 0.6:
        return "zh"
    if ratio <= 0.15:
        return "en"
    return "mixed"


def expected_language(output_language: str | None) -> str:
    normalized = str(output_language or "").strip().casefold()
    if (
        normalized in _CJK_LANGUAGES
        or normalized.startswith("zh")
        or "中文" in normalized
        or normalized.startswith("chinese")
    ):
        return "zh"
    return "en"


def warn_if_language_drift(
    output: Any,
    output_language: str | None,
    *,
    logger: logging.Logger,
    i18n: Any,
) -> bool:
    """Log a warning when the narrative clearly uses the other language."""
    narrative = getattr(output, "narrative", "") or ""
    if not isinstance(narrative, str) or not narrative:
        return False
    expected = expected_language(output_language)
    detected = detect_language(narrative)
    if detected is None or detected in (expected, "mixed"):
        return False
    logger.warning(
        i18n.t(
            "run.output_language_drift",
            role_id=getattr(output, "role_id", "role"),
            expected=expected,
            detected=detected,
        )
    )
    return True
