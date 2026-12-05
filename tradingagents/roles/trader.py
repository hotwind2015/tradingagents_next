"""基于上游投资计划和市场证据执行有界 LangChain 交易规划的角色。"""

from __future__ import annotations

import logging
from typing import Any

from tradingagents.roles.base import AnalystRole, RoleBase, RoleOutput
from tradingagents.roles.langchain_base import LangChainAnalystMixin
from tradingagents.utils.json_parser import extract_json

logger = logging.getLogger(__name__)


class Trader(RoleBase, AnalystRole, LangChainAnalystMixin):
    role_id = "trader"
    consumes = {"investment_plan", "market_outlook"}
    produces = {"trader_plan"}
    template = "analysts/trader_spec.yaml"
    verbose = False

    # Use LangChainAnalystMixin's analyze and configure (MRO puts RoleBase first)
    analyze = LangChainAnalystMixin.analyze
    configure = LangChainAnalystMixin.configure

    def prepare_context(self, ctx) -> dict[str, Any]:
        """注入上游分析师输出供 system prompt 使用。"""
        base = LangChainAnalystMixin.prepare_context(self, ctx)
        upstream = {}
        for role_id in ("research_manager", "market_analyst"):
            output = ctx.prior_outputs.get(role_id)
            if output:
                upstream[role_id] = {
                    "narrative": output.narrative,
                    "fields": output.fields,
                    "cited_evidence": output.cited_evidence,
                }
        base["upstream_analyses"] = upstream
        return base

    def parse_output(self, raw_response: str) -> RoleOutput:
        data = extract_json(raw_response)
        if not isinstance(data, dict):
                logger.warning("{role_id.upper()}[PARSE] invalid JSON, returning defaults", extra={"role_id": self.role_id})
                data = {}

        trader_plan = data.get("trader_plan", "")
        if not isinstance(trader_plan, str):
            trader_plan = str(trader_plan)

        action = data.get("action", "Hold")
        if not isinstance(action, str) or action not in {"Buy", "Hold", "Sell"}:
            action = "Hold"

        entry_price = data.get("entry_price", 0.0)
        if not isinstance(entry_price, (int, float)):
            entry_price = 0.0

        stop_loss = data.get("stop_loss", 0.0)
        if not isinstance(stop_loss, (int, float)):
            stop_loss = 0.0

        target_price = data.get("target_price", 0.0)
        if not isinstance(target_price, (int, float)):
            target_price = 0.0

        position_sizing = data.get("position_sizing", {})
        if not isinstance(position_sizing, dict):
            position_sizing = {}

        entry_strategy = data.get("entry_strategy", {})
        if not isinstance(entry_strategy, dict):
            entry_strategy = {}

        exit_strategy = data.get("exit_strategy", {})
        if not isinstance(exit_strategy, dict):
            exit_strategy = {}

        risk_reward_ratio = data.get("risk_reward_ratio", 0.0)
        if not isinstance(risk_reward_ratio, (int, float)):
            risk_reward_ratio = 0.0

        trade_management = data.get("trade_management", {})
        if not isinstance(trade_management, dict):
            trade_management = {}

        action_table = data.get("action_table", [])
        if not isinstance(action_table, list):
            action_table = []

        key_levels = data.get("key_levels", {})
        if not isinstance(key_levels, dict):
            key_levels = {}

        narrative = data.get("narrative", "")
        if not isinstance(narrative, str):
            narrative = str(narrative)

        cited_evidence = data.get("cited_evidence", [])
        if not isinstance(cited_evidence, list):
            cited_evidence = []

        data_suggestions = data.get("data_suggestions", [])
        if not isinstance(data_suggestions, list):
            data_suggestions = []

        return RoleOutput(
            role_id=self.role_id,
            stance=action,
            fields={
                "trader_plan": trader_plan,
                "action": action,
                "entry_price": float(entry_price),
                "stop_loss": float(stop_loss),
                "target_price": float(target_price),
                "position_sizing": position_sizing,
                "entry_strategy": entry_strategy,
                "exit_strategy": exit_strategy,
                "risk_reward_ratio": float(risk_reward_ratio),
                "trade_management": trade_management,
                "action_table": action_table,
                "key_levels": key_levels,
                "data_suggestions": data_suggestions,
            },
            narrative=narrative,
            cited_evidence=cited_evidence,
        )


Trader = Trader