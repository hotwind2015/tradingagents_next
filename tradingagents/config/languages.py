"""全局语言注册表：语言码规范化与解析的单一事实源。

所有语言相关映射（canonical 码、可接受别名、i18n 显示 key、提示词语言词、
漂移检查语言类）集中在此定义。新增语言 = 注册表加一项 + i18n 加键。

禁止在 CLI、Orchestrator、角色、报告生成或漂移检查等模块中散落硬编码的
语言码 dict / 条件分支；一律通过 :func:`normalize_language` 与
:func:`resolve_language` 消费本注册表。未知语言显式报错，不静默回退。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LanguageSpec:
    """单个语言的完整声明。"""

    canonical: str
    aliases: frozenset[str]
    i18n_key: str
    prompt_word: str
    drift_class: str


def _normalize_key(value: object) -> str:
    """语言码归一：去空白、casefold、下划线转连字符。"""
    return str(value or "").strip().casefold().replace("_", "-")


_LANGUAGES: tuple[LanguageSpec, ...] = (
    LanguageSpec(
        canonical="zh-CN",
        aliases=frozenset(
            {
                "zh",
                "cn",
                "zh-hans",
                "zh-tw",
                "zh-hant",
                "中文",
                "汉语",
                "简体中文",
                "繁體中文",
                "chinese",
                "simplified chinese",
            }
        ),
        i18n_key="languages.zh_cn",
        prompt_word="简体中文",
        drift_class="zh",
    ),
    LanguageSpec(
        canonical="en-US",
        aliases=frozenset(
            {
                "en",
                "english",
                "英语",
                "英文",
                "american english",
            }
        ),
        i18n_key="languages.en_us",
        prompt_word="English",
        drift_class="en",
    ),
)

_BY_KEY: dict[str, LanguageSpec] = {}
for _spec in _LANGUAGES:
    _BY_KEY[_normalize_key(_spec.canonical)] = _spec
    _BY_KEY[_normalize_key(_spec.prompt_word)] = _spec
    for _alias in _spec.aliases:
        _BY_KEY[_normalize_key(_alias)] = _spec


def _find(value: object) -> LanguageSpec | None:
    return _BY_KEY.get(_normalize_key(value))


def _unknown_language_error(value: object) -> ValueError:
    supported = ", ".join(spec.canonical for spec in _LANGUAGES)
    try:
        from tradingagents.utils.i18n import get_i18n

        message = get_i18n().t(
            "errors.unknown_language", value=value, supported=supported
        )
    except Exception:
        message = f"Unsupported language {value!r}; supported codes: {supported}"
    return ValueError(message)


def resolve_language(value: object) -> LanguageSpec:
    """把任意受支持的语言表示解析为 :class:`LanguageSpec`。

    接受 canonical 码、别名、i18n 显示词和提示词语言词；未知值抛
    ``ValueError``，不静默回退。
    """
    spec = _find(value)
    if spec is None:
        raise _unknown_language_error(value)
    return spec


def normalize_language(value: object) -> str:
    """把语言码/别名归一为 canonical 码（``zh-CN`` / ``en-US``）。"""
    return resolve_language(value).canonical


def language_prompt_word(value: object) -> str:
    """返回用于提示词 ``output_language`` 变量的语言词。"""
    return resolve_language(value).prompt_word


def language_drift_class(value: object) -> str:
    """返回漂移检查使用的语言类（``zh`` / ``en``）。"""
    return resolve_language(value).drift_class
