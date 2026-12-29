"""东财公司新闻 provider 辅助函数测试。"""

from __future__ import annotations

import json

from tradingagents.providers.akshare import _em_client
from tradingagents.providers.akshare.news import (
    _fetch_eastmoney_company_news,
    _repair_ticker_title,
)


class _FakeResponse:
    def __init__(self, payload: dict):
        callback = "jQuery35101792940631092459_1764599530165"
        self.status_code = 200
        self.content = f"{callback}({json.dumps(payload, ensure_ascii=False)})".encode(
            "utf-8"
        )


def test_fetch_eastmoney_company_news_preserves_title(monkeypatch):
    payload = {
        "result": {
            "cmsArticleWebOld": [
                {
                    "title": "机构风向标 | 科顺股份(300737)2026年三季度已披露持仓机构仅6家",
                    "content": "2026年10月30日，科顺股份(300737.SZ)发布2026年第三季报。",
                    "date": "2026-10-30 09:57:59",
                    "mediaName": "界面新闻",
                    "url": "https://finance.eastmoney.com/a/1.html",
                }
            ]
        }
    }

    monkeypatch.setattr(
        _em_client,
        "_http_get",
        lambda *args, **kwargs: _FakeResponse(payload),
    )

    articles = _fetch_eastmoney_company_news("300737", 5, delay=0)

    assert len(articles) == 1
    assert articles[0]["title"] == (
        "机构风向标 | 科顺股份(300737)2026年三季度已披露持仓机构仅6家"
    )
    assert articles[0]["pub_time"] == "2026-10-30 09:57:59"
    assert articles[0]["source"] == "界面新闻"


def test_repair_ticker_title_restores_parentheses():
    assert (
        _repair_ticker_title("科顺股份3007372026年三季度", "300737")
        == "科顺股份(300737)2026年三季度"
    )
    assert (
        _repair_ticker_title("科顺股份30073711月24日公告", "300737")
        == "科顺股份(300737)11月24日公告"
    )
    assert (
        _repair_ticker_title("其它公司6005192026年报告", "300737")
        == "其它公司6005192026年报告"
    )
