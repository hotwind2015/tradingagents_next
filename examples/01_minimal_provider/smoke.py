"""Offline smoke test for the minimal provider example."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from providers.static_news import StaticNewsProvider  # noqa: E402
from tradingagents.providers.base import DataRequest  # noqa: E402


def main() -> None:
    provider = StaticNewsProvider()
    request = DataRequest(
        evidence_type="news_raw",
        ticker="DEMO",
        as_of=date(2026, 12, 11),
        params={},
    )
    evidence = provider.fetch(request)
    assert len(evidence) == 1
    payload = evidence[0].raw_payload
    assert payload["schema_version"] == "1"
    assert payload["articles"][0]["source"] == "example"
    print("ok: static_news provider returned 1 canonical news record")
    print(f"provider_id={provider.provider_id} provides={sorted(provider.provides)}")


if __name__ == "__main__":
    main()
