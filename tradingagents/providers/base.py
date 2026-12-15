from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, Field


class DataRequest(BaseModel):
    evidence_type: str
    ticker: str
    as_of: date
    params: dict[str, Any] = Field(default_factory=dict)


class RawEvidence(BaseModel):
    evidence_type: str
    provider: str
    method: str
    params: dict[str, Any] = Field(default_factory=dict)
    summary: str
    raw_payload: dict[str, Any] = Field(default_factory=dict)


def is_unavailable_payload(payload: Any) -> bool:
    """Return True when a provider payload carries no usable evidence.

    Providers should return an empty list instead of a placeholder
    ``RawEvidence`` when a source is unavailable or has no records. This helper
    is the DataRouter safety net for empty payloads and legacy error/withheld
    markers, which must never be persisted as evidence JSON or manifest items.
    """
    if not isinstance(payload, Mapping) or not payload:
        return True
    if payload.get("error") or payload.get("withheld"):
        return True
    return False


@runtime_checkable
class DataProvider(Protocol):
    plugin_type: str = "provider"  
    provider_id: str
    provides: set[str]

    def fetch(self, req: DataRequest) -> list[RawEvidence]: ...