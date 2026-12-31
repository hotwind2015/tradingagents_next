"""统一的角色实例化、上下文注入、缓存和输出持久化。"""

from __future__ import annotations

import inspect
import threading
from typing import Any

from tradingagents.config.languages import language_prompt_word
from tradingagents.logging import mark_error_logged
from tradingagents.models.recipe import RoleSpec
from tradingagents.roles.base import RoleOutput
from tradingagents.run.analyst_context import AnalystContext
from tradingagents.run.context import RunContext
from tradingagents.run.language_check import warn_if_language_drift
from tradingagents.validation import run_validation_rules
from tradingagents.utils import get_i18n

_OUTPUT_LOCK = threading.RLock()
_BASE_ANALYST_ROLES = {
    "market_analyst",
    "sentiment_analyst",
    "news_analyst",
    "fundamentals_analyst",
}


def _blocked_upstream_roles(prior_outputs: dict[str, Any], role_id: str) -> list[str]:
    blocked: list[str] = []
    for upstream_id, output in prior_outputs.items():
        if upstream_id == role_id:
            continue
        fields = getattr(output, "fields", {}) or {}
        data_ref_validation = fields.get("data_ref_validation") or {}
        rule_validation = fields.get("rule_validation") or {}
        if (
            data_ref_validation.get("downstream_allowed") is False
            or rule_validation.get("downstream_allowed") is False
        ):
            blocked.append(upstream_id)
    return sorted(blocked)


class RoleRunner:
    """执行一个已配置角色，并维护其 run-local 输出缓存。"""
    def __init__(
        self,
        plugin_manager: Any,
        state_manager: Any,
        renderer: Any,
        persister: Any,
        llm_service: Any,
        output_language: str,
        ticker: str,
        i18n: Any,
        logger: Any,
    ):
        self.plugin_manager = plugin_manager
        self.state_manager = state_manager
        self.renderer = renderer
        self.persister = persister
        self.llm_service = llm_service
        self.output_language = output_language
        self.ticker = ticker
        self.i18n = i18n
        self.logger = logger
        self._role_instances: dict[str, Any] = {}
        self._lock = threading.RLock()

    def run(
        self,
        role_spec: RoleSpec,
        parent_ctx: AnalystContext,
        state: dict[str, Any] | None = None,
    ) -> RoleOutput:
        """运行角色；命中缓存时复用输出并更新父上下文。"""
        if role_spec.role_id not in _BASE_ANALYST_ROLES:
            blocked = _blocked_upstream_roles(
                parent_ctx.prior_outputs, role_spec.role_id
            )
            if blocked:
                message = self.i18n.t(
                    "run.data_refs_blocked",
                    roles=", ".join(blocked),
                )
                self.logger.error(message)
                raise mark_error_logged(RuntimeError(message))

        cached_output = self.state_manager.load_output(role_spec.role_id)
        if cached_output:
            self.logger.info(
                self.i18n.t(
                    "run.cached_role_output",
                    role_id=role_spec.role_id,
                )
            )
            validation = run_validation_rules(
                cached_output,
                parent_ctx.evidence,
                role_spec.role_id,
                logger_instance=self.logger,
            )
            if validation is not None:
                self.state_manager.save_output(role_spec.role_id, cached_output)
            warn_if_language_drift(
                cached_output,
                self.output_language,
                logger=self.logger,
                i18n=self.i18n,
            )
            self._record_output(role_spec.role_id, cached_output, parent_ctx, state)
            return cached_output

        role = self._get_role(role_spec)
        self.logger.info(
            self.i18n.t("run.analyst_started", role_id=role.role_id)
        )
        tier = role_spec.model_tier
        role_ctx = AnalystContext(
            run_id=parent_ctx.run_id,
            run_dir=parent_ctx.run_dir,
            ticker=parent_ctx.ticker,
            lang=parent_ctx.lang,
            recipe=parent_ctx.recipe,
            evidence=parent_ctx.evidence,
            prior_outputs=dict(parent_ctx.prior_outputs),
            shared_state=parent_ctx.shared_state,
            role_args=role_spec.args,
            model_tier=tier,
            model_config=self.llm_service.resolve(tier).to_runtime_dict(),
            consumes=role_spec.consumes,
        )

        if not getattr(role, "manages_own_prompt", False):
            self.persist_prompt(role, role_ctx)

        role_ctx.shared_state = {
            **parent_ctx.shared_state,
            "prompt_renderer": self.renderer,
            "llm_service": self.llm_service,
            "llm_client": self.llm_service.client(tier),
            "langchain_llm": self.llm_service.chat_model(tier),
        }
        output = role.analyze(role_ctx)
        run_validation_rules(
            output,
            parent_ctx.evidence,
            role_spec.role_id,
            logger_instance=self.logger,
        )
        warn_if_language_drift(
            output,
            self.output_language,
            logger=self.logger,
            i18n=self.i18n,
        )
        self.state_manager.save_output(role_spec.role_id, output)
        self._record_output(role_spec.role_id, output, parent_ctx, state)
        return output

    def persist_prompt(
        self,
        role: Any,
        role_ctx: AnalystContext,
        output_language: str | None = None,
    ) -> str:
        """Validate, render, and persist the prompt for a role."""
        prompt_ctx = self.prepare_context(role, role_ctx)
        prompt_ctx["output_language"] = language_prompt_word(
            output_language or self.output_language
        )
        prompt_ctx["ticker"] = self.ticker
        try:
            self.renderer.validate_variables(
                role.template,
                set(prompt_ctx.keys()),
            )
        except Exception as exc:
            self.logger.error(
                self.i18n.t(
                    "run.template_validation_failed",
                    role_id=role.role_id,
                    error=exc,
                )
            )
            mark_error_logged(exc)
            raise

        prompt_text = self.renderer.render(role.template, prompt_ctx)
        self.persister.save(
            role.role_id,
            1,
            prompt_text,
            {"template": role.template},
        )
        return prompt_text

    def _get_role(self, role_spec: RoleSpec) -> Any:
        with self._lock:
            role = self._role_instances.get(role_spec.role_id)
            if role is None:
                role_cls = self.plugin_manager.get("role", role_spec.role_id)
                role = role_cls()
                if hasattr(role, "configure"):
                    role.configure(role_spec.args)
                self._role_instances[role_spec.role_id] = role
            return role

    def prepare_context(
        self,
        role: Any,
        role_ctx: AnalystContext,
    ) -> dict[str, Any]:
        """兼容历史 prepare_context 参数形式。"""
        signature = inspect.signature(role.prepare_context)
        parameters = list(signature.parameters)
        if len(parameters) == 1 and parameters[0] in {"ctx", "context"}:
            return role.prepare_context(role_ctx)
        if len(parameters) == 2:
            return role.prepare_context(
                role_ctx.evidence,
                RunContext(
                    run_id=role_ctx.run_id,
                    run_dir=role_ctx.run_dir,
                    recipe=role_ctx.recipe,
                    lang=role_ctx.lang,
                ),
            )
        if len(parameters) == 3:
            return role.prepare_context(
                list(role_ctx.prior_outputs.values()),
                role_ctx.evidence,
                RunContext(
                    run_id=role_ctx.run_id,
                    run_dir=role_ctx.run_dir,
                    recipe=role_ctx.recipe,
                    lang=role_ctx.lang,
                ),
            )
        raise TypeError(
            get_i18n().t(
                "errors.unsupported_prepare_context_signature",
                signature=signature,
            )
        )

    @staticmethod
    def _record_output(
        role_id: str,
        output: RoleOutput,
        parent_ctx: AnalystContext,
        state: dict[str, Any] | None,
    ) -> None:
        lock = state.get("lock") if isinstance(state, dict) else None
        with (lock or _OUTPUT_LOCK):
            parent_ctx.prior_outputs[role_id] = output
            if state is not None:
                state.setdefault("role_outputs", []).append(output)
