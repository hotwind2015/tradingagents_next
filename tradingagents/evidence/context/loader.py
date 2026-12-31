"""Run Context Loader - 加载 run 目录下所有产物"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tradingagents.utils import get_i18n
from tradingagents.evidence.view import EvidenceView
from tradingagents.evidence.store import EvidenceStore, read_manifest_ticker
from tradingagents.models.evidence import EvidenceManifest
from tradingagents.evidence.indexer import EvidenceIndexer
from tradingagents.evidence.context.models import (
    EvidenceSummary,
    EvidenceDetail,
    AnalystOutput,
    PMDecision,
    RunMeta,
    RunContextData,
    AnalystSummary,
    EvidenceChain,
)


class RunContextLoader:
    """加载 run 目录下所有产物，构建统一上下文"""

    def __init__(self, run_dir: Path | str):
        self.run_dir = Path(run_dir)
        self.run_id = self.run_dir.name
        
    def load(self) -> "RunContextData":
        """加载完整上下文"""
        # 1. 加载证据（使用新的 EvidenceIndexer）
        manifest_path = self.run_dir / "evidence_manifest.json"
        
        if not manifest_path.exists():
            raise FileNotFoundError(
                get_i18n().t(
                    "errors.evidence_manifest_not_found", path=manifest_path
                )
            )
        
        manifest = EvidenceManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
        indexer = EvidenceIndexer(Path(self.run_dir) / "raw", manifest).scan()
        
        # 2. 加载分析师输出
        analyst_outputs = self._load_analyst_outputs()
        
        # 3. 加载 PM 决策
        pm_decision = self._load_pm_decision()
        
        # 4. 加载运行元信息
        run_meta = self._load_run_meta()
        
        return RunContextData(
            run_id=self.run_id,
            run_dir=self.run_dir,
            evidence_summaries=indexer.get_all(),
            evidence_details={},  # 惰性加载
            analyst_outputs=self._load_analyst_outputs(),
            pm_decision=self._load_pm_decision(),
            run_meta=self._load_run_meta(),
            indexer=indexer,  # 保存 indexer 供后续使用
        )
    
    def _load_analyst_outputs(self) -> dict:
        """加载所有分析师输出"""
        outputs_dir = self.run_dir / "outputs"
        outputs = {}
        
        if not outputs_dir.exists():
            return {}
        
        for json_file in outputs_dir.glob("*.json"):
            role_id = json_file.stem
            try:
                data = json.loads(json_file.read_text(encoding="utf-8"))
                outputs[role_id] = AnalystOutput(
                    role_id=data.get("role_id", role_id),
                    narrative=data.get("narrative", ""),
                    fields=data.get("fields", {}),
                    cited_evidence=data.get("cited_evidence", []),
                )
            except Exception as e:
                print(
                    get_i18n().t(
                        "evidence.tools.load_warning", path=json_file, error=e
                    )
                )
        
        return outputs
    
    def _load_pm_decision(self) -> dict | None:
        """加载 PM 决策"""
        pm_file = self.run_dir / "outputs" / "project_manager.json"
        if not pm_file.exists():
            return None
        
        try:
            data = json.loads(pm_file.read_text(encoding="utf-8"))
            return PMDecision(
                role_id=data.get("role_id", "project_manager"),
                narrative=data.get("narrative", ""),
                fields=data.get("fields", {}),
                cited_evidence=data.get("cited_evidence", []),
            )
        except Exception:
            return None
    
    def _load_run_meta(self) -> dict:
        """加载运行元信息"""
        run_meta = {"run_id": self.run_id}
        
        # 读取 effective_config.yaml
        config_file = self.run_dir / "effective_config.yaml"
        if config_file.exists():
            try:
                import yaml
                run_meta["config"] = yaml.safe_load(config_file.read_text(encoding="utf-8"))
            except Exception:
                pass
        
        # Prefer the ticker recorded in the evidence manifest. Output files may
        # reflect a later resume with the wrong --ticker value.
        ticker = read_manifest_ticker(self.run_dir) or None
        for json_file in (self.run_dir / "outputs").glob("*.json"):
            if ticker:
                break
            try:
                data = json.loads(json_file.read_text(encoding="utf-8"))
                if "ticker" in data:
                    ticker = data["ticker"]
                    break
            except Exception:
                pass
        
        # 也从 config 里尝试获取
        if not ticker and "config" in run_meta:
            ticker = run_meta["config"].get("ticker")
        
        if ticker:
            run_meta["ticker"] = ticker
        
        return run_meta
    
    # === 惰性加载方法 ===
    
    def get_evidence_detail(self, evidence_id: str) -> dict | None:
        """按需加载证据完整详情（含 raw_payload）"""
        raw_file = self.run_dir / "raw" / f"{evidence_id}.json"
        if not raw_file.exists():
            return None
        try:
            return json.loads(raw_file.read_text(encoding="utf-8"))
        except Exception:
            return None
    
    def get_evidence_chain(self, evidence_id: str) -> dict:
        """获取证据链信息"""
        return {
            "evidence_id": "",
            "evidence_type": "",
            "provider": "",
            "lineage": [],
            "descendants": [],
            "processing_chain": [],
            "quality_scores": {},
            "processing_level": "",
        }