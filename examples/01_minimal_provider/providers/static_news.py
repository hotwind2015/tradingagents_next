"""Minimal static news provider used by the examples."""

from __future__ import annotations

from tradingagents.providers.base import DataProvider, DataRequest, RawEvidence


class StaticNewsProvider(DataProvider):
    """Return one deterministic news article for any ticker.

    This provider is intentionally small: it shows the minimum contract a
    provider must satisfy (provider_id, provides, fetch) without calling the
    network.
    """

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
                params={"ticker": req.ticker, "as_of": str(req.as_of)},
                summary=f"Static example news for {req.ticker}",
                raw_payload={
                    "schema_version": "1",
                    "symbol": req.ticker,
                    "articles": [
                        {
                            "title": f"{req.ticker} publishes a static example update",
                            "summary": (
                                "This is deterministic example data. "
                                "Replace it with a real provider in production."
                            ),
                            "published_at": f"{req.as_of}T09:00:00",
                            "url": "",
                            "source": "example",
                        }
                    ],
                },
            )
        ]
