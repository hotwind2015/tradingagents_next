"""Static market/news/fundamentals provider for the full-team example."""

from __future__ import annotations

from tradingagents.providers.base import DataProvider, DataRequest, RawEvidence


class StaticTeamProvider(DataProvider):
    provider_id = "static_team"
    provides = {"market_raw_kline", "news_raw", "fundamentals_raw"}
    plugin_type = "provider"

    def fetch(self, req: DataRequest) -> list[RawEvidence]:
        if req.evidence_type == "market_raw_kline":
            return [
                RawEvidence(
                    evidence_type="market_raw_kline",
                    provider=self.provider_id,
                    method="static_market",
                    params={"ticker": req.ticker},
                    summary=f"Static market series for {req.ticker}",
                    raw_payload={
                        "schema_version": "1",
                        "symbol": req.ticker,
                        "data": [
                            {
                                "date": "2026-12-10",
                                "open": 100.0,
                                "high": 101.5,
                                "low": 99.0,
                                "close": 100.8,
                                "volume": 1200000.0,
                            }
                        ],
                    },
                )
            ]
        if req.evidence_type == "news_raw":
            return [
                RawEvidence(
                    evidence_type="news_raw",
                    provider=self.provider_id,
                    method="static_news",
                    params={"ticker": req.ticker},
                    summary=f"Static news for {req.ticker}",
                    raw_payload={
                        "schema_version": "1",
                        "symbol": req.ticker,
                        "articles": [
                            {
                                "title": f"{req.ticker} static company update",
                                "summary": "Deterministic example news for the full-team example.",
                                "published_at": f"{req.as_of}T09:00:00",
                                "url": "",
                                "source": "example",
                            }
                        ],
                    },
                )
            ]
        if req.evidence_type == "fundamentals_raw":
            return [
                RawEvidence(
                    evidence_type="fundamentals_raw",
                    provider=self.provider_id,
                    method="static_fundamentals",
                    params={"ticker": req.ticker},
                    summary=f"Static fundamentals for {req.ticker}",
                    raw_payload={
                        "symbol": req.ticker,
                        "pe": 12.5,
                        "pb": 1.4,
                        "roe": 0.15,
                        "industry": "Example Industry",
                    },
                )
            ]
        return []
