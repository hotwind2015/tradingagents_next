"""Round 13 第二批程序修复回归：直接引用单位/计数/宏观序列。

覆盖 BUG-R13-013（货币前缀不被 price 名词覆盖）、BUG-R13-014（宏观
`Index ...=100` 单位标签 fallback）、BUG-R13-015（英文计数名词与数字间
修饰词）、BUG-R13-016（coverage records 数组长度核验）、BUG-R13-017
（英文数词 + 连字符时长单位）、BUG-R13-018（全角罗马数字 + 字面单位）、
BUG-R13-020（英文数词 + 未注册计数名词）。每个用例都同时覆盖正例与反例。
"""

from __future__ import annotations

import json
from pathlib import Path

from tradingagents.evidence.data_refs import (
    _array_length_count_match,
    _english_number_word_count_noun_match,
    _english_number_word_unit_match,
    _is_unregistered_count_noun,
    _scan_value_with_unit,
    normalize_data_refs,
    validate_data_refs,
)
from tradingagents.evidence.view import EvidenceView
from tradingagents.models.evidence import EvidenceItem, EvidenceManifest


def _view(tmp_path: Path, payloads: dict[str, dict]) -> EvidenceView:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    items = []
    for evidence_id, payload in payloads.items():
        (raw_dir / f"{evidence_id}.json").write_text(
            json.dumps({"raw_payload": payload}, ensure_ascii=False),
            encoding="utf-8",
        )
        items.append(
            EvidenceItem(
                evidence_id=evidence_id,
                evidence_type="test_raw",
                provider="test",
                method="test",
                summary="test sample",
                raw_ref=f"raw/{evidence_id}.json",
                fetched_at="2026-12-30T00:00:00Z",
            )
        )
    manifest = EvidenceManifest(
        run_id="test-run",
        recipe_id="test",
        recipe_version="1",
        items=items,
    )
    return EvidenceView(manifest.items, raw_dir)


def _ref(**overrides) -> dict:
    ref = {
        "ref_id": "r1",
        "metric": "test metric",
        "value": 1.0,
        "unit": "USD",
        "period": "2026-11-01",
        "basis": "test",
        "evidence_ids": ["ev-0001"],
        "quote": "",
    }
    ref.update(overrides)
    return ref


def _validate(view: EvidenceView, **overrides) -> dict:
    return validate_data_refs(normalize_data_refs([_ref(**overrides)]), view)


# ---------------------------------------------------------------------------
# BUG-R13-013: 货币前缀不被 price 维度名词覆盖
# ---------------------------------------------------------------------------


def test_currency_prefix_not_overridden_by_price_noun():
    """`$147 price target` 对 USD 匹配（正例），错币种仍拒（反例）。"""
    assert _scan_value_with_unit(147.0, "USD", "kept its $147 price target") is True
    assert _scan_value_with_unit(147.0, "USD", "kept its $147 target") is True
    assert _scan_value_with_unit(147.0, "USD", "kept its $147") is True

    # 反例：不同币种符号 / 币种 ref 对不上
    assert _scan_value_with_unit(147.0, "USD", "kept its €147 price target") is False
    assert _scan_value_with_unit(147.0, "EUR", "kept its $147 price target") is False
    # 既有 price 行为不回退
    assert _scan_value_with_unit(147.0, "price", "kept its $147 price target") is True
    # 带量级后缀仍按金额处理，不是价格
    assert _scan_value_with_unit(147.0, "USD", "kept its $147 million price target") is False
    # per-share 不误配裸价格目标
    assert _scan_value_with_unit(147.0, "$/share", "kept its $147 price target") is False
    assert _scan_value_with_unit(147.0, "USD/share", "kept its $147 price target") is False
    assert _scan_value_with_unit(262.0, "$/share", "$262 target") is True


# ---------------------------------------------------------------------------
# BUG-R13-014: 宏观序列单位标签在证据文本中可定位
# ---------------------------------------------------------------------------


def test_macro_index_unit_label_fallback(tmp_path):
    """`Index 1982-1984=100` 在证据文本中可定位且值逐字匹配 → verified。"""
    view = _view(
        tmp_path,
        {
            "ev-0001": {
                "report": (
                    "- Units: Index 1982-1984=100\n"
                    "**Latest:** 337.196 (2026-11-01) | "
                    "**Change:** +11.17 (+3.42%), from 326.031"
                )
            }
        },
    )
    quote = "**Latest:** 337.196 (2026-11-01) | **Change:** +11.17 (+3.42%), from 326.031"
    ok = _validate(
        view,
        value=337.196,
        unit="Index 1982-1984=100",
        period="2026-11-01",
        quote=quote,
    )
    assert ok["status"] == "verified", ok

    # 反例：伪造单位（证据无此标签）仍拒
    fake_unit = _validate(
        view,
        value=337.196,
        unit="Index 1990=100",
        period="2026-11-01",
        quote=quote,
    )
    assert fake_unit["status"] == "rejected", fake_unit
    assert fake_unit["rejected"][0]["failure_kind"] == "value_not_found"

    # 反例：错值仍拒
    wrong_value = _validate(
        view,
        value=337.476,
        unit="Index 1982-1984=100",
        period="2026-11-01",
        quote=quote,
    )
    assert wrong_value["status"] == "rejected", wrong_value

    # 反例：错期间仍拒
    wrong_period = _validate(
        view,
        value=337.196,
        unit="Index 1982-1984=100",
        period="2026-10-01",
        quote=quote,
    )
    assert wrong_period["status"] == "rejected", wrong_period

    # 反例：337 不得在 337.196 中误命中
    prefix_value = _validate(
        view,
        value=337.0,
        unit="Index 1982-1984=100",
        period="2026-11-01",
        quote=quote,
    )
    assert prefix_value["status"] == "rejected", prefix_value


# ---------------------------------------------------------------------------
# BUG-R13-015: 未注册计数名词与数字间修饰词
# ---------------------------------------------------------------------------


def test_modifier_separated_unregistered_count_noun():
    """`64 Straight Dividend Raises` / `3,600 U.S. restaurants` 匹配（正例）。"""
    assert _scan_value_with_unit(64.0, "raises", "Has 64 Straight Dividend Raises") is True
    assert (
        _scan_value_with_unit(3600.0, "restaurants", "roughly 3,600 U.S. restaurants")
        is True
    )
    assert _scan_value_with_unit(64.0, "raises", "Has 64 Raises") is True
    assert _is_unregistered_count_noun("raises") is True
    assert _is_unregistered_count_noun("restaurants") is True
    assert _is_unregistered_count_noun("shares") is False

    # 反例：错值 / 错数 / 已注册单位不进修饰词路径
    assert (
        _scan_value_with_unit(3500.0, "restaurants", "roughly 3,600 U.S. restaurants")
        is False
    )
    assert _scan_value_with_unit(64.0, "raises", "Has 65 Straight Dividend Raises") is False
    # 错单位（未注册名词不互相匹配）
    assert _scan_value_with_unit(64.0, "restaurants", "Has 64 Raises") is False
    assert _scan_value_with_unit(64.0, "raises", "Has 64 Shares") is False

    # BUG-R13-010 回归：report days 复合计数仍匹配，错值/错单位仍拒
    quote = "It fell on 3 of its last 4 report days."
    assert _scan_value_with_unit(3.0, "report days", quote) is True
    assert _scan_value_with_unit(4.0, "report days", quote) is True
    assert _scan_value_with_unit(5.0, "report days", quote) is False
    assert _scan_value_with_unit(3.0, "report shares", quote) is False


# ---------------------------------------------------------------------------
# BUG-R13-016: coverage records 计数与数组长度/日期一致性核验
# ---------------------------------------------------------------------------


def _insider_payload() -> dict:
    rows = []
    for index in range(104):
        if index == 0:
            day = "2026-11-27T00:00:00"
        elif index == 103:
            day = "2025-02-20T00:00:00"
        else:
            month = 11 - (index % 9)
            year = 2026 if month >= 2 else 2025
            day = f"{year}-{month:02d}-{(index % 27) + 1:02d}T00:00:00"
        rows.append({"Insider": "Person", "Start Date": day, "Shares": 1})
    return {"insider_transactions": rows}


def test_coverage_records_count_matches_array_length(tmp_path):
    """records 104 与 insider_transactions 长度/日期跨度一致 → partial（正例）。"""
    view = _view(
        tmp_path,
        {
            "ev-0001": _insider_payload(),
            "ev-0002": {"summary": "no record list here"},
        },
    )
    quote = (
        '"coverage": {"start_date": "2025-02-20T00:00:00", '
        '"end_date": "2026-11-27T00:00:00", "records": 104}'
    )
    base = {
        "metric": "Insider transaction record count",
        "value": 104.0,
        "unit": "transactions",
        "period": "2025-02-20 to 2026-11-27",
        "basis": "transaction",
        "evidence_ids": ["ev-0001"],
        "quote": quote,
    }
    result = _validate(view, **base)
    assert result["status"] == "partial", result
    assert result["partial"] == ["r1"]
    assert result.get("warnings"), result

    # 直接核验 helper：正例与反例
    assert (
        _array_length_count_match(
            _ref(**base), view, ["ev-0001"], 104.0
        )
        is True
    )
    # 反例：伪造计数 105 仍拒
    assert _array_length_count_match(_ref(**base), view, ["ev-0001"], 105.0) is None
    forged = _validate(view, **dict(base, value=105.0))
    assert forged["status"] == "rejected", forged

    # 反例：日期跨度不符仍拒
    bad_dates = _validate(
        view,
        **dict(
            base,
            quote=quote.replace("2026-11-27", "2026-11-28"),
        ),
    )
    assert bad_dates["status"] == "rejected", bad_dates

    # 反例：无记录列表的证据不接受 records 计数
    no_array = _validate(view, **dict(base, evidence_ids=["ev-0002"]))
    assert no_array["status"] == "rejected", no_array

    # 反例：缺少 records 标签的 quote 不走数组计数路径
    no_label = _validate(
        view,
        **dict(base, quote='"coverage": {"start_date": "2025-02-20T00:00:00"}'),
    )
    assert no_label["status"] == "rejected", no_label


# ---------------------------------------------------------------------------
# BUG-R13-017: 英文数词 + 连字符/空格时长单位
# ---------------------------------------------------------------------------


def test_english_number_word_duration_unit():
    """`ten-year high` 等价于 10 years（正例），错值/错单位仍拒（反例）。"""
    assert _english_number_word_unit_match(
        10.0, "years", "its profit margin is at a ten-year high"
    ) is True
    assert _english_number_word_unit_match(
        10.0, "year", "its profit margin is at a ten-year high"
    ) is True
    assert _english_number_word_unit_match(10.0, "years", "a ten year high") is True
    assert _english_number_word_unit_match(20.0, "years", "twenty-year high") is True

    # 反例：错值 / 错单位 / 非整数 / 单词边界
    assert _english_number_word_unit_match(
        5.0, "years", "its profit margin is at a ten-year high"
    ) is False
    assert _english_number_word_unit_match(10.0, "years", "five-year high") is False
    assert _english_number_word_unit_match(10.0, "days", "ten-year high") is False
    assert _english_number_word_unit_match(10.0, "years", "ten-month high") is False
    assert _english_number_word_unit_match(10.0, "years", "tenth-year high") is False
    assert _english_number_word_unit_match(10.5, "years", "ten-year high") is False
    assert _english_number_word_unit_match(10.0, "years", "five-year high") is False
    # 数字写法既有行为不变
    assert _scan_value_with_unit(10.0, "years", "10 years") is True
    assert _scan_value_with_unit(10.0, "years", "ten-year high") is True
    assert _scan_value_with_unit(5.0, "years", "ten-year high") is False


# ---------------------------------------------------------------------------
# BUG-R13-018: 全角罗马数字 + 字面单位（Ⅱ期 = 2期）
# ---------------------------------------------------------------------------


def test_roman_numeral_literal_unit(tmp_path):
    """`Ⅱ期` 对 value 2 unit 期 verified；错值/错单位/ASCII I 仍拒。"""
    quote = "同意开展非囊性纤维化支气管扩张症和慢性阻塞性肺疾病的Ⅱ期临床试验。"
    view = _view(tmp_path, {"ev-0001": {"articles": [{"summary": quote}]}})
    base = {
        "metric": "临床试验阶段",
        "unit": "期",
        "period": "2026-12-30",
        "basis": "news",
        "evidence_ids": ["ev-0001"],
        "quote": quote,
    }
    ok = _validate(view, value=2.0, **base)
    assert ok["status"] == "verified", ok

    # 反例：错误值
    wrong_value = _validate(view, value=3.0, **base)
    assert wrong_value["status"] == "rejected", wrong_value
    # 反例：错误单位
    wrong_unit = _validate(view, value=2.0, **dict(base, unit="周"))
    assert wrong_unit["status"] == "rejected", wrong_unit
    # 反例：ASCII 罗马字母不参与匹配
    ascii_quote = "同意开展Ⅱ期临床试验".replace("Ⅱ", "II")
    ascii_view = _view(
        tmp_path / "ascii", {"ev-0001": {"articles": [{"summary": ascii_quote}]}}
    )
    ascii_result = _validate(
        ascii_view, value=2.0, **dict(base, quote=ascii_quote)
    )
    assert ascii_result["status"] == "rejected", ascii_result

    # 原有阿拉伯数字路径不变
    arabic_quote = "同意开展2期临床试验。"
    arabic_view = _view(
        tmp_path / "arabic", {"ev-0001": {"articles": [{"summary": arabic_quote}]}}
    )
    arabic_result = _validate(
        arabic_view, value=2.0, **dict(base, quote=arabic_quote)
    )
    assert arabic_result["status"] == "verified", arabic_result


# ---------------------------------------------------------------------------
# BUG-R13-020: 英文数词 + 未注册计数名词
# ---------------------------------------------------------------------------


def test_english_number_word_unregistered_count_noun(tmp_path):
    """`among six oil and fuel companies` 对 value 6 unit companies verified（正例）。"""
    quote = (
        "ExxonMobil stock has slipped since its late-October high, yet among "
        "six oil and fuel companies it still costs the most for its earnings."
    )
    view = _view(tmp_path, {"ev-0001": {"articles": [{"summary": quote}]}})
    base = {
        "metric": "Number of oil and fuel companies in peer comparison",
        "unit": "companies",
        "period": "2026-12-23",
        "basis": "verbatim article count of peer group",
        "evidence_ids": ["ev-0001"],
        "quote": quote,
    }
    ok = _validate(view, value=6.0, **base)
    assert ok["status"] == "verified", ok

    # 直接助手正例：0-3 个修饰词；连字符分词也算
    assert _english_number_word_count_noun_match(
        6.0, "companies", quote
    ) is True
    assert _english_number_word_count_noun_match(
        3.0, "restaurants", "roughly three U.S. restaurants"
    ) is True
    assert _english_number_word_count_noun_match(
        6.0, "companies", "among six companies"
    ) is True

    # 反例：错数词 / 错名词 / 非整数 / 词边界（sixth）
    wrong_word = _validate(view, value=7.0, **base)
    assert wrong_word["status"] == "rejected", wrong_word
    assert _english_number_word_count_noun_match(
        7.0, "companies", quote
    ) is False
    wrong_noun = _validate(view, value=6.0, **dict(base, unit="firms"))
    assert wrong_noun["status"] == "rejected", wrong_noun
    assert _english_number_word_count_noun_match(
        6.0, "companies", "among six oil and fuel firms"
    ) is False
    assert _english_number_word_count_noun_match(
        6.5, "companies", quote
    ) is False
    assert _english_number_word_count_noun_match(
        6.0, "companies", "the sixth oil and fuel companies"
    ) is False
    # 已注册单位不参与此路径（如 count / 条）
    assert _english_number_word_count_noun_match(
        6.0, "count", quote
    ) is False
    # 中间夹数字不误配（数词与名词间不允许数字）
    assert _english_number_word_count_noun_match(
        6.0, "companies", "six 2 oil and fuel companies"
    ) is False
    # 数字写法既有行为不变
    assert _scan_value_with_unit(
        6.0, "companies", "among 6 oil and fuel companies"
    ) is True
