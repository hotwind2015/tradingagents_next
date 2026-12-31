"""Simple news provider for the custom-role example."""

from __future__ import annotations

from tradingagents.providers.base import DataProvider, DataRequest, RawEvidence


class StaticNewsProvider(DataProvider):
    provider_id = "static_news"
    provides = {"news_raw"}
    plugin_type = "provider"

    def fetch(self, req: DataRequest) -> list[RawEvidence]:
        if req.evidence_type != "news_raw":
            return []
        return [
            RawEvidence(
                evidence_type="news_raw",
                provider=self.provider_id,
                method="static_news",
                params={"ticker": req.ticker},
                summary=f"Static example news for {req.ticker}",
                raw_payload={
                    "schema_version": "1",
                    "symbol": req.ticker,
                    "articles": [
                        {
                            "title": f"{req.ticker} publishes a static update",
                            "summary": "Deterministic example news used by the custom-role example.",
                            "published_at": f"{req.as_of}T09:00:00",
                            "url": "",
                            "source": "example",
                        }
                    ],
                },
            )
        ]
