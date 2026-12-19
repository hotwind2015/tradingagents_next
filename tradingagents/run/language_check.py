"""输出语言漂移的只读诊断。

模型偶尔会忽略 ``output_language``，直接沿用证据或上游分析的语言。
这里只做告警，不改变角色输出，也不阻断流程。

语言类的判定统一走 :mod:`tradingagents.config.languages` 全局注册表，
不再在本模块散落硬编码语言码集合。
"""

from __future__ import annotations

import logging
import re
from typing import Any

from tradingagents.config.languages import language_drift_class

_CJK_PATTERN = re.compile(r"[\u4e00-\u9fff]")
_LATIN_PATTERN = re.compile(r"[A-Za-z]")

# 角色正文所在的字段：report_generator 的正文在 fields.draft_report，
# narrative 只是「报告草稿已生成」之类的短摘要（通常 <80 字符）。
_REPORT_BODY_FIELD = "draft_report"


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
    """把目标语言解析为漂移检查语言类（``zh`` / ``en``）。

    空值沿用历史默认（``en``）；其余值经全局注册表解析，未知语言显式报错。
    """
    raw = str(output_language or "").strip()
    if not raw:
        return language_drift_class("en-US")
    return language_drift_class(raw)


def _role_text(output: Any) -> tuple[str, str]:
    """返回 (文本, 字段名)：report_generator 取草稿正文，其他角色取 narrative。"""
    role_id = str(getattr(output, "role_id", "") or "")
    if role_id == "report_generator":
        fields = getattr(output, "fields", None)
        if isinstance(fields, dict):
            draft = fields.get(_REPORT_BODY_FIELD)
            if isinstance(draft, str) and draft.strip():
                return draft, _REPORT_BODY_FIELD
    narrative = getattr(output, "narrative", "") or ""
    return (narrative if isinstance(narrative, str) else ""), "narrative"


def warn_if_language_drift(
    output: Any,
    output_language: str | None,
    *,
    logger: logging.Logger,
    i18n: Any,
) -> bool:
    """当角色正文明显使用了另一种语言时记录 warning（不阻断、不改输出）。"""
    text, field = _role_text(output)
    if not text:
        return False
    expected = expected_language(output_language)
    detected = detect_language(text)
    if detected is None or detected in (expected, "mixed"):
        return False
    role_id = getattr(output, "role_id", "role")
    if field == _REPORT_BODY_FIELD:
        message = i18n.t(
            "run.report_draft_language_drift",
            role_id=role_id,
            field=field,
            expected=expected,
            detected=detected,
        )
    else:
        message = i18n.t(
            "run.output_language_drift",
            role_id=role_id,
            expected=expected,
            detected=detected,
        )
    logger.warning(message)
    return True
