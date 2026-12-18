from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from tradingagents.models.evidence import EvidenceItem, EvidenceManifest, sha256_payload
from tradingagents.utils import get_i18n

_TICKER_SUMMARY_PATTERN = re.compile(
    r"\bfor\s+([A-Za-z0-9][A-Za-z0-9._\-]*)\s*$"
)


class IntegrityError(Exception):
    pass


def read_manifest_ticker(run_dir: Path | str) -> str:
    """Return the ticker stored in a run manifest, including legacy runs."""
    manifest_path = Path(run_dir) / "evidence_manifest.json"
    if not manifest_path.exists():
        return ""
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    if not isinstance(payload, dict):
        return ""

    stored = str(payload.get("ticker") or "").strip()
    if stored:
        return stored

    # Legacy runs did not persist a ticker. Most provider summaries include it
    # as a trailing "for <ticker>" token.
    for item in payload.get("items") or []:
        if not isinstance(item, dict):
            continue
        match = _TICKER_SUMMARY_PATTERN.search(str(item.get("summary") or ""))
        if match:
            return match.group(1)
    return ""


class EvidenceStore:
    def __init__(
        self,
        run_dir: Path,
        run_id: str,
        recipe_id: str,
        recipe_version: str,
        ticker: str = "",
    ):
        self.run_dir = run_dir
        self.manifest_path = run_dir / "evidence_manifest.json"
        self.chain_path = run_dir / "integrity.chain"
        self.manifest = EvidenceManifest(
            run_id=run_id,
            recipe_id=recipe_id,
            recipe_version=recipe_version,
            ticker=ticker,
        )
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self._raw_dir = run_dir / "raw"
        self._raw_dir.mkdir(exist_ok=True)

    def set_ticker(self, ticker: str) -> None:
        """Persist the run ticker so resumes cannot silently switch symbols."""
        if self.manifest.ticker == ticker:
            return
        self.manifest.ticker = ticker
        self._flush_manifest()

    def append(self, item: EvidenceItem, raw_payload: dict[str, Any] | None = None) -> None:
        if item.self_hash:
            raise ValueError(get_i18n().t("evidence.store.sealed"))
        
        prev_hash = self.manifest.last_hash()
        item.seal(prev_hash)

        if raw_payload is not None:
            # _meta 直接用 EvidenceItem 的完整元数据（model_dump）
            # raw_payload 作为主载荷，_meta 作为完整证据元数据
            save_payload = {
                **(item.model_dump(mode="json", exclude={"self_hash", "prev_hash"})),
                "raw_payload":raw_payload,
            }
            
            raw_path = self._raw_dir / f"{item.evidence_id}.json"
            raw_path.write_text(
                json.dumps(
                    save_payload,
                    ensure_ascii=False,
                    indent=2,
                    default=str,
                ),
                encoding="utf-8",
            )
            # 将 raw 文件的哈希加入 integrity chain 的覆盖范围
            self._append_chain_record("raw_file", raw_path.name, sha256_payload(raw_payload))

        self.manifest.items.append(item)
        self._flush_manifest()
        self._append_chain_record("evidence", item.evidence_id, item.self_hash)

    def _flush_manifest(self) -> None:
        self.manifest_path.write_text(
            self.manifest.model_dump_json(indent=2), encoding="utf-8"
        )

    def _append_chain_record(self, kind: str, ref: str, self_hash: str) -> None:
        # 获取当前链尾
        prev_hash = ""
        if self.chain_path.exists():
            lines = self.chain_path.read_text(encoding="utf-8").strip().splitlines()
            # 从后向前找第一个有效的 JSON 行
            for line in reversed(lines):
                line = line.strip()
                if not line:
                    continue
                try:
                    prev_hash = json.loads(line)["self_hash"]
                    break
                except json.JSONDecodeError:
                    # 跳过损坏的行
                    continue

        record = {"kind": kind, "ref": ref, "prev_hash": prev_hash, "self_hash": self_hash}
        with self.chain_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    def verify_integrity(self) -> bool:
        if not self.chain_path.exists():
            return True
        lines = self.chain_path.read_text(encoding="utf-8").strip().splitlines()
        prev = ""
        for line_num, line in enumerate(lines, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError as e:
                raise IntegrityError(
                    get_i18n().t(
                        "evidence.store.invalid_json", line=line_num, error=e
                    )
                )
            if rec["prev_hash"] != prev:
                raise IntegrityError(
                    get_i18n().t(
                        "evidence.store.hash_chain_broken", ref=rec["ref"]
                    )
                )
            prev = rec["self_hash"]
        return True