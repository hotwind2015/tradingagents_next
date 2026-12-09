"""AKShare News Provider.

Provides:
- news_raw: Company-specific news from 东财/财新
- global_news_raw: Global/macro news from 东财/财联社/新浪/富途
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta
from typing import Any

import pandas as pd

from tradingagents.providers.akshare._common import (
    classify_akshare_error,
    get_provider_i18n_key,
    handle_akshare_error,
    normalize_symbol,
    to_akshare_date,
    t_provider,
)
from tradingagents.providers.base import DataProvider, DataRequest, RawEvidence
from tradingagents.utils import get_i18n

logger = logging.getLogger(__name__)

# =============================================================================
# Column Mapping
# =============================================================================

# 东财个股新闻
NEWS_EM_COL_MAP = {
    "代码": "symbol",
    "标题": "title",
    "内容": "content",
    "发布时间": "pub_time",
    "来源": "source",
    "链接": "url",
    "摘要": "summary",
}

# 财新新闻
NEWS_CX_COL_MAP = {
    "标题": "title",
    "内容": "content",
    "发布时间": "pub_time",
    "来源": "source",
    "链接": "url",
}

# 全球财经新闻 (东财)
GLOBAL_NEWS_EM_COL_MAP = {
    "标题": "title",
    "内容": "content",
    "发布时间": "pub_time",
    "来源": "source",
    "链接": "url",
}

# 财联社全球新闻
GLOBAL_NEWS_CLS_COL_MAP = {
    "标题": "title",
    "内容": "content",
    "发布时间": "pub_time",
    "链接": "url",
}

# 新浪全球新闻
GLOBAL_NEWS_SINA_COL_MAP = {
    "标题": "title",
    "内容": "content",
    "发布时间": "pub_time",
    "链接": "url",
}

# Eastmoney search API used directly for company news.  The akshare wrapper
# currently strips "(<em>" and "</em>)" as whole strings, which also removes
# the original parentheses from titles.  Calling the same endpoint with empty
# preTag/postTag keeps the source text intact.
_EASTMONEY_SEARCH_URL = "https://search-api-web.eastmoney.com/search/jsonp"
_EASTMONEY_CALLBACK = "jQuery35101792940631092459_1764599530165"
_EASTMONEY_HEADERS = {
    "accept": "*/*",
    "accept-encoding": "gzip, deflate, br, zstd",
    "accept-language": "en,zh-CN;q=0.9,zh;q=0.8",
    "cache-control": "no-cache",
    "connection": "keep-alive",
    "host": "search-api-web.eastmoney.com",
    "pragma": "no-cache",
    "sec-ch-ua": '"Chromium";v="142", "Google Chrome";v="142", "Not_A Brand";v="99"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
    "sec-fetch-dest": "script",
    "sec-fetch-mode": "no-cors",
    "sec-fetch-site": "same-site",
    "user-agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/142.0.0.0 Safari/537.36"
    ),
}


def _clean_news_text(value: Any) -> str:
    text = str(value or "")
    text = re.sub(r"<[^>]+>", "", text)
    return text.replace("\u3000", "").replace("\r\n", " ").strip()


def _repair_ticker_title(title: str, symbol: str) -> str:
    """Restore parentheses that akshare's fallback wrapper may have removed."""
    code = str(symbol or "").split(".")[0]
    if not code.isdigit():
        return title
    title = re.sub(
        rf"(?<!\d){re.escape(code)}((?:19|20)\d{{2}})(?=年)",
        rf"({code})\1",
        title,
    )
    return re.sub(
        rf"(?<!\d){re.escape(code)}(\d{{1,2}})(?=月)",
        rf"({code})\1",
        title,
    )


def _fetch_eastmoney_company_news(symbol: str, limit: int) -> list[dict[str, Any]]:
    """Fetch company news directly from Eastmoney with original punctuation."""
    try:
        from curl_cffi import requests as http_requests
    except ImportError:
        import requests as http_requests

    page_size = max(1, min(int(limit or 10), 100))
    inner_param = {
        "uid": "",
        "keyword": symbol,
        "type": ["cmsArticleWebOld"],
        "client": "web",
        "clientType": "web",
        "clientVersion": "curr",
        "param": {
            "cmsArticleWebOld": {
                "searchScope": "default",
                "sort": "default",
                "pageIndex": 1,
                "pageSize": page_size,
                "preTag": "",
                "postTag": "",
            }
        },
    }
    params = {
        "cb": _EASTMONEY_CALLBACK,
        "param": json.dumps(inner_param, ensure_ascii=False),
        "_": "1764599530176",
    }
    headers = {
        **_EASTMONEY_HEADERS,
        "referer": f"https://so.eastmoney.com/news/s?keyword={symbol}",
    }
    response = http_requests.get(
        _EASTMONEY_SEARCH_URL, params=params, headers=headers, timeout=20
    )
    response.raise_for_status()
    text = response.text.strip()
    match = re.search(r"^[^(]*\((.*)\)\s*;?\s*$", text, re.DOTALL)
    payload = json.loads(match.group(1) if match else text)
    cms = (payload.get("result") or {}).get("cmsArticleWebOld")
    if isinstance(cms, dict):
        items = cms.get("list") or []
    elif isinstance(cms, list):
        items = cms
    else:
        items = []

    articles: list[dict[str, Any]] = []
    for item in items[:page_size]:
        if not isinstance(item, dict):
            continue
        title = _clean_news_text(item.get("title"))
        content = _clean_news_text(item.get("content"))
        if not title and not content:
            continue
        url = item.get("url") or ""
        if not url and item.get("code"):
            url = f"http://finance.eastmoney.com/a/{item['code']}.html"
        articles.append(
            {
                "title": title,
                "content": content,
                "pub_time": str(item.get("date") or ""),
                "source": str(item.get("mediaName") or ""),
                "url": str(url),
            }
        )
    return articles


class AKShareNewsProvider:
    """AKShare News Provider.

    Provides:
    - news_raw: Company-specific news from 东财/财新
    - global_news_raw: Global/macro news from 东财/财联社/新浪/富途
    """

    provider_id = "akshare_news"
    provides = {"news_raw", "global_news_raw"}
    plugin_type = "provider"

    def __init__(self, **kwargs):
        self.article_limit = kwargs.get("article_limit", 20)
        self.global_lookback_days = kwargs.get("global_lookback_days", 7)
        self.global_article_limit = kwargs.get("global_article_limit", 20)
        self.global_topics = kwargs.get("global_topics", "financial_markets,economy_macro,economy_monetary")

    def fetch(self, req: DataRequest) -> list:
        results = []

        if req.evidence_type == "news_raw":
            results.extend(self._fetch_company_news(req))
        elif req.evidence_type == "global_news_raw":
            results.extend(self._fetch_global_news(req))

        return results

    def _serialize_articles(self, articles: list) -> list:
        """Convert datetime/date objects in articles to ISO format strings for JSON serialization."""
        serialized = []
        for article in articles:
            serialized_article = {}
            for key, value in article.items():
                if isinstance(value, (pd.Timestamp, datetime)):
                    serialized_article[key] = value.isoformat()
                elif hasattr(value, 'isoformat'):  # Handles date objects too
                    serialized_article[key] = value.isoformat()
                else:
                    serialized_article[key] = value
            serialized.append(serialized_article)
        return serialized

    # -------------------------------------------------------------------------
    # news_raw: Company-specific news
    # -------------------------------------------------------------------------
    def _fetch_company_news(self, req: DataRequest) -> list:
        symbol = normalize_symbol(req.ticker)
        start_date = req.params.get("start_date", (datetime.now().strftime("%Y-%m-%d")))
        end_date = req.params.get("end_date", datetime.now().strftime("%Y-%m-%d"))
        limit = req.params.get("limit", self.article_limit)
        i18n = get_i18n()

        # 1. 东财搜索 API 直连（保留原始标题标点，避免 akshare 包装层的括号 bug）
        try:
            articles = _fetch_eastmoney_company_news(symbol, limit)
            if articles:
                summary = i18n.t(
                    "providers.akshare.news.news_summary",
                    ticker=req.ticker,
                    count=len(articles),
                )
                return [RawEvidence(
                    evidence_type="news_raw",
                    provider=self.provider_id,
                    method="eastmoney_search",
                    params={"start_date": start_date, "end_date": end_date, "limit": limit},
                    summary=summary,
                    raw_payload={"articles": articles, "symbol": req.ticker},
                )]
        except Exception as e:
            logger.warning(f"东财新闻直连获取失败 {symbol}: {e}")

        # 2. akshare 东财新闻兜底
        try:
            import akshare as ak
            df = ak.stock_news_em(symbol=symbol)
            
            articles = []
            
            if not df.empty:
                df = df.rename(columns={
                    "代码": "symbol",
                    "新闻标题": "title",
                    "新闻内容": "content",
                    "发布时间": "pub_time",
                    "文章来源": "source",
                    "新闻链接": "url",
                    "摘要": "summary",
                })
                df = df.head(limit)

                articles = self._serialize_articles(df.to_dict(orient="records"))
                for article in articles:
                    if isinstance(article.get("title"), str):
                        article["title"] = _repair_ticker_title(
                            article["title"], req.ticker
                        )
            else:
                articles = []

            summary = i18n.t(
                "providers.akshare.news.news_summary",
                ticker=req.ticker,
                count=len(articles),
            )

            return [RawEvidence(
                evidence_type="news_raw",
                provider=self.provider_id,
                method="akshare_news_em",
                params={"start_date": start_date, "end_date": end_date, "limit": limit},
                summary=summary,
                raw_payload={"articles": articles, "symbol": req.ticker},
            )]
        except Exception as e:
            logger.warning(f"东财新闻获取失败 {symbol}: {e}")

        # 3. 财新新闻 (备选)
        try:
            import akshare as ak
            df = ak.stock_news_main_cx()
            if not df.empty:
                df = df.rename(columns={
                    "标题": "title",
                    "内容": "content",
                    "发布时间": "pub_time",
                    "来源": "source",
                    "链接": "url",
                })
                df = df.head(limit)

                articles = self._serialize_articles(df.to_dict(orient="records"))

                i18n = get_i18n()

                summary = i18n.t(
                    "providers.akshare.news.news_summary",
                    ticker=req.ticker,
                    count=len(articles),
                )

                return [RawEvidence(
                    evidence_type="news_raw",
                    provider=self.provider_id,
                    method="akshare_news_cx",
                    params={"limit": limit},
                    summary=summary,
                    raw_payload={"articles": articles, "symbol": req.ticker},
                )]
        except Exception as e:
            logger.warning(f"财新新闻获取失败 {symbol}: {e}")

        # If all failed, return empty evidence
        return [RawEvidence(
            evidence_type="news_raw",
            provider=self.provider_id,
            method="akshare_news_failed",
            params={"symbol": req.ticker},
            summary=f"No news data available for {req.ticker}",
            raw_payload={"articles": []},
        )]

    # -------------------------------------------------------------------------
    # global_news_raw: Global/macro news
    # -------------------------------------------------------------------------
    def _fetch_global_news(self, req: DataRequest) -> list:
        raw_as_of = req.params.get("as_of_date")
        if raw_as_of:
            as_of_date = str(raw_as_of).replace("-", "")
        else:
            as_of_date = req.as_of.strftime("%Y%m%d")
        look_back_days = req.params.get("look_back_days", self.global_lookback_days)
        limit = req.params.get("limit", self.global_article_limit)
        topics = req.params.get("topics", self.global_topics)

        from datetime import datetime, timedelta

        curr_dt = datetime.strptime(as_of_date, "%Y%m%d")
        start_dt = curr_dt - timedelta(days=look_back_days)
        start_date = start_dt.strftime("%Y%m%d")

        all_articles = []
        sources_tried = []

        # 1. 东财全球新闻
        try:
            import akshare as ak
            df = ak.stock_news_global_em()
            if not df.empty:
                df = df.rename(columns={
                    "标题": "title",
                    "内容": "content",
                    "发布时间": "pub_time",
                    "来源": "source",
                    "链接": "url",
                })
                df = df.head(limit)
                all_articles.extend(df.to_dict(orient="records"))
                sources_tried.append("东财")
        except Exception as e:
            logger.warning(f"东财全球新闻获取失败: {e}")

        # 2. 财联社
        try:
            import akshare as ak
            df = ak.stock_news_global_cls()
            if not df.empty:
                df = df.rename(columns={
                    "标题": "title",
                    "内容": "content",
                    "发布时间": "pub_time",
                    "来源": "source",
                    "链接": "url",
                })
                df = df.head(limit)
                all_articles.extend(df.to_dict(orient="records"))
                sources_tried.append("财联社")
        except Exception as e:
            logger.warning(f"财联社全球新闻获取失败: {e}")

        # 3. 新浪全球新闻
        try:
            import akshare as ak
            df = ak.stock_news_global_sina()
            if not df.empty:
                df = df.rename(columns={
                    "发布时间": "pub_time",
                    "链接": "url",
                })
                df = df.head(limit)
                all_articles.extend(df.to_dict(orient="records"))
                sources_tried.append("新浪")
        except Exception as e:
            logger.warning(f"新浪全球新闻获取失败: {e}")

        # 4. 富途 (如果可用)
        try:
            import akshare as ak
            df = ak.stock_news_global_futu()
            if not df.empty:
                df = df.rename(columns={
                    "标题": "title",
                    "内容": "content",
                    "发布时间": "pub_time",
                    "链接": "url",
                })
                df = df.head(limit)
                all_articles.extend(df.to_dict(orient="records"))
                sources_tried.append("富途")
        except Exception as e:
            logger.warning(f"富途全球新闻获取失败: {e}")

        # Filter by date range if possible
        if all_articles:
            filtered = []
            for a in all_articles:
                pub_time = a.get("pub_time") or a.get("发布时间")
                if pub_time:
                    try:
                        pub_dt = pd.to_datetime(pub_time)
                        if start_dt.date() <= pub_dt.date() <= curr_dt.date():
                            filtered.append(a)
                    except (ValueError, TypeError, OverflowError):
                        filtered.append(a)  # Keep if date parsing fails
                else:
                    filtered.append(a)
            all_articles = filtered[:limit]

        # Convert datetime objects to strings for JSON serialization
        all_articles = self._serialize_articles(all_articles)

        if not all_articles:
            return [RawEvidence(
                evidence_type="global_news_raw",
                provider=self.provider_id,
                method="akshare_global_news_failed",
                params={"as_of_date": as_of_date, "topics": topics},
                summary=f"No global news found between {start_date} and {as_of_date}",
                raw_payload={"articles": [], "sources_tried": sources_tried},
            )]

        i18n = get_i18n()
        summary = i18n.t(
            "providers.akshare.news.global_news_summary",
            start_date=start_date.replace("-", "") if "-" in start_date else start_date,
            end_date=as_of_date.replace("-", "") if "-" in as_of_date else as_of_date,
            count=len(all_articles),
        )

        return [RawEvidence(
            evidence_type="global_news_raw",
            provider=self.provider_id,
            method="akshare_global_news",
            params={"as_of_date": as_of_date, "look_back_days": look_back_days, "limit": limit, "topics": topics},
            summary=summary,
            raw_payload={
                "articles": all_articles,
                "sources": sources_tried,
            },
        )]


AKShareNewsProvider = AKShareNewsProvider