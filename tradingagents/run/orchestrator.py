from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import yaml
from omegaconf import OmegaConf

from tradingagents.config.languages import normalize_language
from tradingagents.config.loader import flatten
from tradingagents.config.settings import get_env_settings
from tradingagents.config.snapshot import write_snapshot
from tradingagents.config.validation import validate_config
from tradingagents.evidence.store import EvidenceStore, read_manifest_ticker
from tradingagents.evidence.view import EvidenceView
from tradingagents.llm.service import LLMService
from tradingagents.logging import mark_error_logged, setup_logging
from tradingagents.models.config import EffectiveConfig, ProvenanceField
from tradingagents.models.evidence import Citation, EvidenceManifest
from tradingagents.models.recipe import Recipe
from tradingagents.prompt.persistence import PromptPersister
from tradingagents.prompt.renderer import PromptRenderer

# Reporter 由 PM workflow 调度；Orchestrator 只负责运行环境与结果持久化。

# 引入重构后的组件
from tradingagents.run.analyst_context import AnalystContext
from tradingagents.run.adjustments import _downstream_roles
from tradingagents.run.data_router import DataFetchError, DataRouter
from tradingagents.run.plugin_manager import PluginManager
from tradingagents.run.role_contracts import fill_role_contracts
from tradingagents.run.role_runner import RoleRunner
from tradingagents.run.run_lock import (
    RunLock,
    RunLockedError,
    append_run_log,
)
from tradingagents.run.state_manager import StateManager
from tradingagents.utils import get_i18n, set_i18n


def _read_yaml(path: str | Path | None) -> dict[str, Any]:
    if path and Path(path).exists():
        return yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return {}


def _unflatten(dictionary: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in dictionary.items():
        parts = key.split(".")
        current = result
        for part in parts[:-1]:
            current = current.setdefault(part, {})
        current[parts[-1]] = value
    return result


def load_config_sources(
    config_path: str | Path | None = None,
    cli_overrides: dict[str, Any] | None = None,
) -> tuple[Recipe, dict[str, Any], dict[str, Any], dict[str, Any]]:
    """读取 default / user / cli 三层配置并返回合并配置及原始来源。"""
    default_dict = _read_yaml(get_env_settings().default_config)
    user_dict = _read_yaml(config_path)
    cli_dict = _unflatten(cli_overrides or {})
    merged_dict = OmegaConf.to_container(
        OmegaConf.merge(default_dict, user_dict, cli_dict),
        resolve=True,
    )
    return (
        Recipe.model_validate(merged_dict),
        default_dict,
        user_dict,
        cli_dict,
    )


def load_config(
    config_path: str | Path | None = None,
    cli_overrides: dict[str, Any] | None = None,
) -> Recipe:
    """按 default < user < cli 的优先级加载并校验配置。"""
    return load_config_sources(config_path, cli_overrides)[0]


def _required_provider_evidence_types(recipe: Recipe) -> set[str]:
    """Evidence types consumed by analysts but not produced by any team role."""
    analysts = [recipe.roles[role_id] for role_id in recipe.team.analysts]
    project_manager = recipe.roles[recipe.team.project_manager]

    produced_by_roles = set()
    for role in analysts + [project_manager]:
        produced_by_roles.update(role.produces)

    required = set()
    for role in analysts:
        for evidence_type in role.consumes:
            if evidence_type not in produced_by_roles:
                required.add(evidence_type)
    return required


def _invalidate_roles_for_new_evidence(
    run_dir: Path,
    recipe: Recipe,
    new_evidence_types: set[str],
) -> list[str]:
    """resume 补齐新证据类型时，失效 consumes 含该类型的角色及下游缓存。

    V-018 / V-026: 首次 run 因 provider 失败/空结果跳过的证据类型，在 resume
    时可能成功采集并写入 manifest。若仍复用首次 run 缓存的角色输出，这些角色
    会写"无记录/单源"并支撑过期结论。这里按依赖图级联失效，避免无关角色被无
    差别清空。返回被删除缓存的角色 ID（排序）。
    """
    if not new_evidence_types:
        return []
    affected: list[str] = []
    for role_id, role_spec in recipe.roles.items():
        consumes = set(getattr(role_spec, "consumes", None) or [])
        if consumes & new_evidence_types:
            affected.append(role_id)
    removed: set[str] = set()
    for role_id in affected:
        own = run_dir / "outputs" / f"{role_id}.json"
        if own.exists():
            own.unlink()
            removed.add(role_id)
        for downstream in _downstream_roles(run_dir, role_id):
            if downstream == role_id:
                continue
            path = run_dir / "outputs" / f"{downstream}.json"
            if path.exists():
                path.unlink()
                removed.add(downstream)
    return sorted(removed)


class Orchestrator:
    def __init__(
        self,
        ticker: str | None,
        cli_overrides: dict,
        config_path: Path | None = None,
        template_dir: Path = Path("templates"),
        resume_run_id: str | None = None,
        cli_plugin_dirs: list[str] | None = None,
    ):
        self.ticker = (ticker or "").strip()
        self.cli_overrides = cli_overrides
        self.config_path = config_path
        self.template_dir = template_dir
        self.resume_run_id = resume_run_id
        self.cli_plugin_dirs = cli_plugin_dirs or []

        env = get_env_settings()
        if resume_run_id:
            self.run_id = resume_run_id
        else:
            self.run_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_") + str(uuid.uuid4())[:6]
        self.run_dir = env.runs_dir / self.run_id
        self._lock: RunLock | None = None

    def _append_run_log(self, message: str) -> None:
        """在日志系统初始化前把并发错误写入 run.log。"""
        append_run_log(self.run_dir, message, create=True)

    def release_lock(self) -> None:
        """释放 run 目录进程锁；未获取时安全无操作。"""
        if self._lock is not None:
            self._lock.release()

    def _manifest_ticker(self) -> str:
        """Return the ticker recorded in an existing run, if available."""
        return read_manifest_ticker(self.run_dir)

    def _resolve_ticker(self, i18n) -> str:
        """Resolve the ticker, forbidding silent changes on resume."""
        if not self.resume_run_id:
            if not self.ticker:
                raise ValueError(i18n.t("run.ticker_required"))
            return self.ticker

        if not self.run_dir.exists():
            raise ValueError(
                i18n.t("run.resume_run_missing", run_id=self.run_id)
            )

        recorded = self._manifest_ticker()
        if self.ticker and recorded and self.ticker.upper() != recorded.upper():
            raise ValueError(
                i18n.t(
                    "run.resume_ticker_mismatch",
                    ticker=self.ticker,
                    expected=recorded,
                )
            )
        resolved = recorded or self.ticker
        if not resolved:
            raise ValueError(
                i18n.t("run.resume_ticker_unknown", run_id=self.run_id)
            )
        return resolved

    def run(self) -> Path:
        (
            self.recipe,
            default_dict,
            user_dict,
            cli_dict,
        ) = load_config_sources(self.config_path, self.cli_overrides)

        # 生成带来源追踪的 EffectiveConfig
        merged_fields = {}
        for source_name, d in [
            ("default", default_dict),
            ("user_config", user_dict),
            ("cli", cli_dict),
        ]:
            flat_d = flatten(d)
            for k, v in flat_d.items():
                merged_fields[k] = ProvenanceField(value=v, source=source_name)

        effective_cfg = EffectiveConfig(
            fields=merged_fields,
            recipe_id=self.recipe.id,
            recipe_version=self.recipe.version,
            evidence_schema=self.recipe.evidence_schema,
        )

        # canonical 码贯穿下游：output.lang / 提示词 / 文件名均使用同一规范码。
        final_lang = normalize_language(
            effective_cfg.get("output.lang") or get_env_settings().lang
        )
        # 持久化快照也使用 canonical 码，避免 en_US 出现在 effective_config.yaml。
        lang_field = effective_cfg.fields.get("output.lang")
        if lang_field is not None:
            lang_field.value = final_lang
        set_i18n(final_lang)
        i18n = get_i18n()

        self.ticker = self._resolve_ticker(i18n)

        # 同一 run 目录只允许一个活动进程；锁由操作系统在进程退出时自动释放。
        self._lock = RunLock(self.run_dir, create=True)
        try:
            self._lock.acquire()
        except RunLockedError as exc:
            message = i18n.t(
                "run.locked",
                run_id=self.run_id,
                holder=exc.describe_holder() or "-",
            )
            self._append_run_log(message)
            raise RuntimeError(message) from exc

        logger = setup_logging(self.run_dir, get_env_settings().log_level)
        if self.resume_run_id:
            logger.info(
                i18n.t(
                    "run.resume_ticker_resolved",
                    run_id=self.run_id,
                    ticker=self.ticker,
                )
            )
        logger.info(i18n.t("run.started", run_id=self.run_id, ticker=self.ticker))
        write_snapshot(effective_cfg, self.run_dir / "effective_config.yaml", recipe_data=self.recipe.model_dump())

        persister = PromptPersister(self.run_dir, strategy=self.recipe.prompt_persistence)
        store = EvidenceStore(
            self.run_dir,
            self.run_id,
            self.recipe.id,
            self.recipe.version,
            ticker=self.ticker,
        )
        state_mgr = StateManager(self.run_dir)

        # 插件目录解析与加载
        if self.cli_plugin_dirs:
            final_plugin_dirs = self.cli_plugin_dirs
        else:
            final_plugin_dirs = []  # 默认仅加载内置插件

        # 2. 收集模板搜索路径 - 插件模板优先（与 report renderer 保持一致）
        template_search_paths = []
        
        # 先添加插件模板目录（优先级高）
        for p_dir in final_plugin_dirs:
            custom_tpl_dir = Path(p_dir) / "templates"
            if custom_tpl_dir.exists():
                logger.info(
                    i18n.t("run.plugin_template_added", template_dir=custom_tpl_dir)
                )
                template_search_paths.append(custom_tpl_dir)
        
        # 最后添加主框架模板目录（兜底）
        template_search_paths.append(self.template_dir)

        # 3. 实例化渲染器
        renderer = PromptRenderer(template_search_paths)
            
        logger.info(
            i18n.t("run.plugin_dirs_resolved", plugin_dirs=final_plugin_dirs)
        )
        
        plugin_manager = PluginManager()
        if final_plugin_dirs:
            plugin_manager.discover_all([Path(d) for d in final_plugin_dirs])
        else:
            logger.info(i18n.t("run.no_custom_plugins"))
            plugin_manager.discover_all([]) # 内部只加载官方内置

        fill_role_contracts(self.recipe, plugin_manager)

        # 统一按 quick/deep 解析并初始化 LLM。Key 从环境变量/.env 读取，
        # 端点与运行参数来自配置文件。
        llm_service = LLMService.from_recipe(
            self.recipe.models,
            plugin_manager=plugin_manager,
        )
        for tier in ("quick", "deep"):
            tier_config = llm_service.resolve(tier)
            logger.info(
                i18n.t(
                    "run.llm_tier_initialized",
                    tier=tier,
                    provider=tier_config.provider,
                    model=tier_config.model,
                )
            )
        # 解析 Team 实际配置
        actual_analysts = []
        for role_id in self.recipe.team.analysts:
            if role_id not in self.recipe.roles:
                raise ValueError(i18n.t("run.analyst_role_not_found", role_id=role_id))
            actual_analysts.append(self.recipe.roles[role_id])
            
        pm_id = self.recipe.team.project_manager
        if pm_id not in self.recipe.roles:
            raise ValueError(i18n.t("run.manager_role_not_found", role_id=pm_id))
        actual_pm = self.recipe.roles[pm_id]

        # 校验合并后的配置
        val_res = validate_config(self.recipe)
        if not val_res.ok:
            error_message = i18n.t(
                "run.recipe_validation_failed", errors=val_res.errors
            )
            logger.error(error_message)
            raise mark_error_logged(ValueError(error_message))
        # 3. 数据层：加载已有 manifest，并补齐缺失的证据类型。
        evidence_types_before: set[str] = set()
        if store.manifest_path.exists():
            logger.info(i18n.t("run.evidence_manifest_loaded"))
            store.manifest = EvidenceManifest.model_validate_json(
                store.manifest_path.read_text(encoding="utf-8")
            )
            # Backfill legacy manifests so later resumes keep the original symbol.
            store.set_ticker(self.ticker)
            evidence_types_before = {
                item.evidence_type for item in store.manifest.items
            }
        else:
            logger.info(i18n.t("run.fetching_evidence"))

        # Only fetch evidence types that are NOT produced by any role
        # (i.e., provider evidence types).
        required_evidence = _required_provider_evidence_types(self.recipe)

        fetched_types = {item.evidence_type for item in store.manifest.items}
        missing_evidence = required_evidence - fetched_types

        if missing_evidence:
            # 透传 provider_args 给 DataRouter
            router = DataRouter(
                plugin_manager, store, self.recipe.data.provider_args
            )

            # 读取处理层级配置（默认 RAW）
            processing_level = getattr(
                self.recipe.data, "default_processing_level", "raw"
            )
            type_levels = getattr(self.recipe.data, "processing_level", {})

            for evidence_type in sorted(missing_evidence):
                chain = self.recipe.data.provider_chain.get(
                    evidence_type, ["yfinance"]
                )
                level = type_levels.get(evidence_type, processing_level)
                try:
                    router.fetch_and_store(
                        self.ticker, evidence_type, chain, level
                    )
                except DataFetchError as e:
                    logger.error(i18n.t("run.data_fetch_aborted", error=e))
                    logger.error(i18n.t("run.analysis_aborted"))
                    mark_error_logged(e)
                    raise

        # V-018 / V-026: resume 补齐了首次 run 缺失的证据类型时，
        # consumes 含该类型的角色缓存已过期（可能写"无记录/单源"结论），
        # 需按依赖图级联失效，避免用过期结论写报告。
        if self.resume_run_id:
            evidence_types_after = {
                item.evidence_type for item in store.manifest.items
            }
            new_evidence_types = evidence_types_after - evidence_types_before
            removed = _invalidate_roles_for_new_evidence(
                self.run_dir, self.recipe, new_evidence_types
            )
            if removed:
                logger.info(
                    i18n.t(
                        "run.resume_evidence_cache_invalidated",
                        types=", ".join(sorted(new_evidence_types)),
                        roles=", ".join(removed),
                    )
                )

        # 传递 raw_dir 给 EvidenceView 以支持 get_raw()
        evidence_view = EvidenceView(store.manifest.items, store._raw_dir)

        # 4. 执行层：PM 负责团队内部的角色编排。
        state = {"role_outputs": [], "final_report": None}

        # 创建基础上下文（共享 prior_outputs 引用）
        base_ctx = AnalystContext(
            run_id=self.run_id,
            run_dir=self.run_dir,
            ticker=self.ticker,
            lang=final_lang,
            recipe=self.recipe,
            evidence=evidence_view,
            shared_state={
                "llm_service": llm_service,
                "llm_clients": llm_service.raw_clients,
            },
        )

        role_runner = RoleRunner(
            plugin_manager=plugin_manager,
            state_manager=state_mgr,
            renderer=renderer,
            persister=persister,
            llm_service=llm_service,
            output_language=final_lang,
            ticker=self.ticker,
            i18n=i18n,
            logger=logger,
        )

        def run_pm_fn(s):
            pm_spec = actual_pm
            pm_tier = pm_spec.model_tier
            role_cls = plugin_manager.get("role", pm_spec.role_id)
            role = role_cls()
            if hasattr(role, "configure"):
                role.configure(pm_spec.args)

            pm_ctx = AnalystContext(
                run_id=base_ctx.run_id,
                run_dir=base_ctx.run_dir,
                ticker=base_ctx.ticker,
                lang=base_ctx.lang,
                recipe=base_ctx.recipe,
                evidence=base_ctx.evidence,
                prior_outputs=base_ctx.prior_outputs,
                shared_state=base_ctx.shared_state,
                role_args=pm_spec.args,
                model_tier=pm_tier,
                model_config=llm_service.resolve(pm_tier).to_runtime_dict(),
            )

            cached_output = state_mgr.load_output(pm_spec.role_id)
            if cached_output:
                logger.info(
                    i18n.t(
                        "run.cached_manager_output",
                        role_id=pm_spec.role_id,
                    )
                )
                output = cached_output
            else:
                logger.info(i18n.t("run.manager_started"))

            pm_ctx.shared_state = {
                **base_ctx.shared_state,
                "prompt_renderer": renderer,
                "llm_client": llm_service.client(pm_tier),
                "langchain_llm": llm_service.chat_model(pm_tier),
                "role_runner": role_runner,
                "role_execution_state": s,
                "role_output_persister": state_mgr.save_output,
                "prompt_persister": persister,
            }
            run_team = getattr(role, "run_team", None)
            if callable(run_team):
                output = run_team(pm_ctx, cached_output)
            elif cached_output:
                output = cached_output
            else:
                output = role_runner.run(pm_spec, base_ctx, state=s)

            base_ctx.prior_outputs[pm_spec.role_id] = output
            s["final_report"] = output
            return s

        # 5. 执行团队工作流
        final_state = run_pm_fn(state)

        # 6. 收尾层：持久化 PM 已校验的证据引用
        report = final_state["final_report"]
        citation_candidates = report.fields.get("citations", [])
        if not isinstance(citation_candidates, list):
            raise TypeError(get_i18n().t("errors.pm_citations_not_list"))

        existing_citations = {
            (citation.evidence_id, citation.section)
            for citation in store.manifest.citations
        }
        added_citations = False
        for ev_id, section in citation_candidates:
            if (ev_id, section) in existing_citations:
                continue
            store.manifest.citations.append(
                Citation(evidence_id=ev_id, section=section)
            )
            existing_citations.add((ev_id, section))
            added_citations = True
        if added_citations:
            store._flush_manifest()

        final_files = report.fields.get("generated_files", [])
        if final_files:
            formats = sorted(
                {
                    Path(file_path).suffix.lstrip(".")
                    for file_path in final_files
                    if Path(file_path).suffix
                }
            )
            logger.info(
                i18n.t(
                    "run.report_generated",
                    index=1,
                    formats=", ".join(formats),
                    ticker=self.ticker,
                )
            )
        
        store.verify_integrity()
        logger.info(i18n.t("run.completed", run_id=self.run_id))
        
        return self.run_dir