from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
import yaml
from omegaconf import OmegaConf

from tradingagents.config.loader import flatten, load_effective_config
from tradingagents.config.settings import explicit_env_overrides, get_env_settings
from tradingagents.config.snapshot import write_snapshot
from tradingagents.evidence.store import EvidenceStore
from tradingagents.evidence.view import EvidenceView
from tradingagents.llm import OpenAICompatibleClient
from tradingagents.llm.langchain_client import create_rate_limited_chat_openai
from tradingagents.logging import setup_logging
from tradingagents.models.config import EffectiveConfig, ProvenanceField
from tradingagents.models.evidence import Citation, EvidenceManifest
from tradingagents.models.recipe import Recipe, RoleSpec
from tradingagents.prompt.persistence import PromptPersister
from tradingagents.prompt.renderer import PromptRenderer

# Reporter execution is scheduled by the PM workflow.

# 引入重构后的组件
from tradingagents.run.analyst_context import AnalystContext
from tradingagents.run.context import RunContext
from tradingagents.run.data_router import DataFetchError, DataRouter
from tradingagents.run.plugin_manager import PluginManager
from tradingagents.run.role_runner import RoleRunner
from tradingagents.run.state_manager import StateManager
from tradingagents.utils import get_i18n, set_i18n

logger = logging.getLogger("tradingagents.orchestrator")


def _resolve_reporter_specs(recipe: Recipe, i18n) -> list[RoleSpec]:
    reporter_specs = []
    seen_reporters = set()
    for reporter_id in recipe.team.report_generator:
        if reporter_id in seen_reporters:
            raise ValueError(
                i18n.t("run.duplicate_reporter_role", role_id=reporter_id)
            )
        seen_reporters.add(reporter_id)
        reporter_spec = recipe.roles.get(reporter_id)
        if reporter_spec is None:
            raise ValueError(
                i18n.t("run.reporter_role_not_found", role_id=reporter_id)
            )
        reporter_specs.append(reporter_spec)
    if reporter_specs:
        return reporter_specs

    project_manager = recipe.roles.get(recipe.team.project_manager)
    if project_manager is None:
        return []
    reporter_configs = (
        project_manager.args.get("reporters")
        or project_manager.args.get("reporter")
        or []
    )
    if isinstance(reporter_configs, dict):
        reporter_configs = [reporter_configs]
    if not reporter_configs:
        return []
    if not isinstance(reporter_configs, list) or len(reporter_configs) != 1:
        raise ValueError(i18n.t("run.multiple_inline_reporters_unsupported"))

    reporter_config = reporter_configs[0]
    if not isinstance(reporter_config, dict):
        raise ValueError(i18n.t("run.inline_reporter_config_invalid"))

    reporter_id = reporter_config.get("role_id", "report_generator")
    reporter_spec = recipe.roles.get(reporter_id)
    reporter_args = {
        key: value
        for key, value in reporter_config.items()
        if key not in {"role_id", "model_tier"}
    }
    if reporter_spec is None:
        reporter_spec = RoleSpec(
            role_id=reporter_id,
            display_name_key="report.sections.report_generator",
            consumes=[],
            produces=["report_files"],
            template="report_generator.j2",
            model_tier=reporter_config.get("model_tier", "deep"),
            args=reporter_args,
        )
    else:
        reporter_spec = RoleSpec.model_validate(
            {
                **reporter_spec.model_dump(),
                "args": {**reporter_spec.args, **reporter_args},
                "model_tier": reporter_config.get(
                    "model_tier",
                    reporter_spec.model_tier,
                ),
            }
        )
    return [reporter_spec]


def _collect_citation_records(
    pm_output,
    reporter_outputs,
    valid_evidence_ids: set[str],
    logger,
    i18n,
) -> list[tuple[str, str]]:
    citations = []
    if pm_output and pm_output.cited_evidence:
        valid_citations = [
            evidence_id
            for evidence_id in pm_output.cited_evidence
            if evidence_id in valid_evidence_ids
        ]
        if len(valid_citations) < len(pm_output.cited_evidence):
            fake_ids = set(pm_output.cited_evidence) - set(valid_citations)
            logger.warning(
                i18n.t("run.hallucinated_citations", fake_ids=str(fake_ids))
            )
            pm_output.cited_evidence = valid_citations
        citations.extend((evidence_id, "conclusion") for evidence_id in valid_citations)

    for reporter_output in reporter_outputs:
        report_metadata = reporter_output.fields.get("report_metadata") or {}
        if not isinstance(report_metadata, dict):
            raise TypeError("Reporter report_metadata must be a mapping")
        validation = report_metadata.get("report_validation")
        if validation is None:
            continue
        if not isinstance(validation, dict):
            raise TypeError("Reporter report_validation must be a mapping")
        cited_ids = validation.get("cited_evidence_ids", [])
        if not isinstance(cited_ids, list) or not all(
            isinstance(evidence_id, str) for evidence_id in cited_ids
        ):
            raise TypeError("Reporter cited_evidence_ids must be a list of strings")

        valid_citations = [
            evidence_id
            for evidence_id in cited_ids
            if evidence_id in valid_evidence_ids
        ]
        if len(valid_citations) < len(cited_ids):
            fake_ids = set(cited_ids) - set(valid_citations)
            logger.warning(
                i18n.t("run.hallucinated_citations", fake_ids=str(fake_ids))
            )
        citations.extend(
            (evidence_id, reporter_output.role_id)
            for evidence_id in valid_citations
        )
    return citations


class Orchestrator:
    def __init__(
        self,
        ticker: str,
        cli_overrides: dict,
        config_path: Path | None = None,
        template_dir: Path = Path("templates"),
        resume_run_id: str | None = None,
        cli_plugin_dirs: list[str] | None = None,
    ):
        self.ticker = ticker
        self.cli_overrides = cli_overrides
        self.config_path = config_path
        self.template_dir = template_dir
        self.cli_plugin_dirs = cli_plugin_dirs or []

        env = get_env_settings()
        if resume_run_id:
            self.run_id = resume_run_id
        else:
            self.run_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_") + str(uuid.uuid4())[:6]
        self.run_dir = env.runs_dir / self.run_id

    def run(self) -> Path:
        # === 新增：OmegaConf 深度合并 ===
        def _read_yaml(path):
            if path and Path(path).exists():
                return yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
            return {}

        def unflatten(dictionary):
            result = dict()
            for key, value in dictionary.items():
                parts = key.split(".")
                d = result
                for part in parts[:-1]:
                    if part not in d:
                        d[part] = dict()
                    d = d[part]
                d[parts[-1]] = value
            return result

        default_dict = _read_yaml(get_env_settings().default_config)
        user_dict = _read_yaml(self.config_path)
        cli_dict = unflatten(self.cli_overrides)

        # 合并优先级：default < recipe < user < cli
        merged_dict = OmegaConf.to_container(
            OmegaConf.merge(default_dict, user_dict, cli_dict),
            resolve=True
        )
        self.recipe = Recipe.model_validate(merged_dict)

        # 生成带来源追踪的 EffectiveConfig
        merged_fields = {}
        for source_name, d in [("default", default_dict), ("user_config", user_dict), ("cli", cli_dict)]:
            flat_d = flatten(d)
            for k, v in flat_d.items():
                merged_fields[k] = ProvenanceField(value=v, source=source_name)
        
        effective_cfg = EffectiveConfig(
            fields=merged_fields,
            recipe_id=self.recipe.id,
            recipe_version=self.recipe.version,
            evidence_schema=self.recipe.evidence_schema
        )
        # ================================
        
        final_lang = effective_cfg.get("output.lang") or get_env_settings().lang
        set_i18n(final_lang)
        i18n = get_i18n()
        
        logger = setup_logging(self.run_dir, get_env_settings().log_level)
        logger.info(i18n.t("run.started", run_id=self.run_id, ticker=self.ticker))
        write_snapshot(effective_cfg, self.run_dir / "effective_config.yaml", recipe_data=self.recipe.model_dump())

        ctx = RunContext(run_id=self.run_id, run_dir=self.run_dir, recipe=self.recipe, lang=final_lang)
        renderer = PromptRenderer(self.template_dir)
        persister = PromptPersister(self.run_dir, strategy=self.recipe.prompt_persistence)
        store = EvidenceStore(self.run_dir, self.run_id, self.recipe.id, self.recipe.version)
        state_mgr = StateManager(self.run_dir)

        lang_name_map = {
            "zh-CN": i18n.t("languages.zh_cn"),
            "en-US": i18n.t("languages.en_us"),
        }
        output_language = lang_name_map.get(final_lang, i18n.t("languages.en_us"))

        # === 插件目录解析与统一加载 ===
        if self.cli_plugin_dirs:
            final_plugin_dirs = self.cli_plugin_dirs
        else:
            final_plugin_dirs = []  # <--- 默认空列表，白名单模式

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

        llm_provider_id = self.recipe.models.provider
        try:
            # 改用 plugin_manager.get
            llm_cls = plugin_manager.get("llm", llm_provider_id)
            # 透传 provider_args 给 LLM 客户端
            llm_provider_args = self.recipe.models.provider_args.get(llm_provider_id, {})
            llm = llm_cls(**llm_provider_args) if llm_provider_args else llm_cls()
            logger.info(
                i18n.t("run.llm_initialized", provider_id=llm_provider_id)
            )
        except KeyError:
            logger.error(
                i18n.t("run.llm_provider_not_found", provider_id=llm_provider_id)
            )
            raise

        # 创建共享的 LangChain ChatOpenAI（供 LangChain 分析师使用），复用全局限流器
        langchain_llm = create_rate_limited_chat_openai(
            model_config=self.recipe.models.deep,  # 使用 deep tier 作为默认配置
            default_max_tokens=self.recipe.models.deep.get("max_tokens", 8000),
            default_timeout=llm.request_timeout if hasattr(llm, "request_timeout") else 300,
        )
        logger.info("Shared RateLimitedChatOpenAI created for LangChain analysts")
        # =====================
        # === 解析 Team 实际配置 ===
        actual_analysts = []
        for role_id in self.recipe.team.analysts:
            if role_id not in self.recipe.roles:
                raise ValueError(i18n.t("run.analyst_role_not_found", role_id=role_id))
            actual_analysts.append(self.recipe.roles[role_id])
            
        pm_id = self.recipe.team.project_manager
        if pm_id not in self.recipe.roles:
            raise ValueError(i18n.t("run.manager_role_not_found", role_id=pm_id))
        actual_pm = self.recipe.roles[pm_id]
        
        # 解析 report_generator（可选）
        actual_reporters = _resolve_reporter_specs(self.recipe, i18n)
        
        # 校验合并后的配置
        from tradingagents.recipe.validator import validate_recipe
        val_res = validate_recipe(self.recipe)
        if not val_res.ok:
            error_message = i18n.t(
                "run.recipe_validation_failed", errors=val_res.errors
            )
            logger.error(error_message)
            raise ValueError(error_message)
        # 3. 数据层：判断是否断点续跑，还是新拉取数据
        if not store.manifest_path.exists():
            logger.info(i18n.t("run.fetching_evidence"))
            # 透传 provider_args 给 DataRouter
            router = DataRouter(plugin_manager, store, self.recipe.data.provider_args)
            
            # Collect all evidence types produced by roles in the team
            produced_by_roles = set()
            all_roles = actual_analysts + [actual_pm]
            for role in all_roles:
                produced_by_roles.update(role.produces)
            
            # Only fetch evidence types that are NOT produced by any role (i.e., provider evidence types)
            required_evidence = set()
            for role in actual_analysts:
                for t in role.consumes:
                    if t not in produced_by_roles:
                        required_evidence.add(t)
            
            # 读取处理层级配置（默认 RAW）
            processing_level = getattr(self.recipe.data, 'default_processing_level', 'raw')
            type_levels = getattr(self.recipe.data, 'processing_level', {})
            
            for ev_type in required_evidence:
                chain = self.recipe.data.provider_chain.get(ev_type, ["yfinance"])
                level = type_levels.get(ev_type, processing_level)
                try:
                    router.fetch_and_store(self.ticker, ev_type, chain, level)
                except DataFetchError as e:
                    logger.error(i18n.t("run.data_fetch_aborted", error=e))
                    logger.error(i18n.t("run.analysis_aborted"))
                    raise
        else:
            logger.info(i18n.t("run.evidence_manifest_loaded"))
            store.manifest = EvidenceManifest.model_validate_json(store.manifest_path.read_text(encoding="utf-8"))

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
            shared_state={"langchain_llm": langchain_llm},  # 共享 LangChain LLM 实例
        )

        role_runner = RoleRunner(
            plugin_manager=plugin_manager,
            state_manager=state_mgr,
            renderer=renderer,
            persister=persister,
            llm=llm,
            model_configs={
                "quick": self.recipe.models.quick,
                "deep": self.recipe.models.deep,
            },
            output_language=output_language,
            ticker=self.ticker,
            i18n=i18n,
            logger=logger,
        )

        reporter_specs = {reporter.role_id: reporter for reporter in actual_reporters}

        def run_pm_fn(s):
            pm_spec = actual_pm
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
                model_tier="deep",
                model_config=self.recipe.models.deep,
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
                "llm_client": llm,
                "role_runner": role_runner,
                "role_execution_state": s,
                "reporter_specs": actual_reporters,
                "role_output_persister": state_mgr.save_output,
            }
            run_team = getattr(role, "run_team", None)
            if callable(run_team):
                output = run_team(pm_ctx, cached_output)
                missing_reporters = [
                    spec.role_id
                    for spec in actual_reporters
                    if spec.role_id not in base_ctx.prior_outputs
                ]
                if missing_reporters:
                    raise RuntimeError(
                        f"Project manager did not run configured reporters: "
                        f"{missing_reporters}"
                    )
            elif actual_reporters:
                raise TypeError(
                    f"Project manager {pm_spec.role_id!r} cannot schedule "
                    "configured reporters"
                )
            elif cached_output:
                output = cached_output
            else:
                output = role_runner.run(pm_spec, base_ctx, state=s)

            base_ctx.prior_outputs[pm_spec.role_id] = output
            s["final_report"] = output
            return s

        # 5. 执行团队工作流
        final_state = run_pm_fn(state)

        # 6. 收尾层：校验并记录 PM 与报告中的证据引用
        report = final_state["final_report"]
        valid_ids = {item.evidence_id for item in store.manifest.items}
        reporter_outputs = [
            output
            for output in final_state["role_outputs"]
            if output.role_id in reporter_specs
        ]
        citation_candidates = _collect_citation_records(
            report,
            reporter_outputs,
            valid_ids,
            logger,
            i18n,
        )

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

        for index, reporter_output in enumerate(reporter_outputs, start=1):
            generated_files = reporter_output.fields.get("generated_files", [])
            formats = sorted(
                {
                    Path(file_path).suffix.lstrip(".")
                    for file_path in generated_files
                    if Path(file_path).suffix
                }
            )
            logger.info(
                i18n.t(
                    "run.report_generated",
                    index=index,
                    formats=", ".join(formats),
                    ticker=self.ticker,
                )
            )
        
        store.verify_integrity()
        logger.info(i18n.t("run.completed", run_id=self.run_id))
        
        return self.run_dir