"""基于上游投资计划和市场证据执行有界 LangChain 交易规划的角色。"""

from __future__ import annotations

from typing import Any

from tradingagents.roles.base import AnalystRole, RoleBase, RoleOutput
from tradingagents.roles.langchain_base import LangChainAnalystMixin
from tradingagents.utils.json_parser import extract_json


class Trader(RoleBase, AnalystRole, LangChainAnalystMixin):
    role_id = "trader"
    consumes = {"investment_plan", "market_outlook"}
    produces = {"trader_plan"}
    template = "analysts/trader_spec.yaml"
    verbose = False

    def prepare_context(self, ctx) -> dict[str, Any]:
        """注入上游分析师输出供 system prompt 使用。"""
        base = super().prepare_context(ctx)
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
            raise ValueError("Trader response did not contain a valid JSON object")

        trader_plan = data.get("trader_plan")
        if not isinstance(trader_plan, str) or not trader_plan.strip():
            raise ValueError("Trader response is missing a non-empty trader_plan")

        action = data.get("action")
        if not isinstance(action, str) or action not in {"Buy", "Hold", "Sell"}:
            raise ValueError("Trader action must be Buy, Hold, or Sell")

        entry_price = data.get("entry_price")
        if not isinstance(entry_price, (int, float)):
            raise ValueError("Trader entry_price must be a number")

        stop_loss = data.get("stop_loss")
        if not isinstance(stop_loss, (int, float)):
            raise ValueError("Trader stop_loss must be a number")

        target_price = data.get("target_price")
        if not isinstance(target_price, (int, float)):
            raise ValueError("Trader target_price must be a number")

        position_sizing = data.get("position_sizing")
        if not isinstance(position_sizing, dict):
            raise ValueError("Trader position_sizing must be a JSON object")

        entry_strategy = data.get("entry_strategy")
        if not isinstance(entry_strategy, dict):
            raise ValueError("Trader entry_strategy must be a JSON object")

        exit_strategy = data.get("exit_strategy")
        if not isinstance(exit_strategy, dict):
            raise ValueError("Trader exit_strategy must be a JSON object")

        risk_reward_ratio = data.get("risk_reward_ratio")
        if not isinstance(risk_reward_ratio, (int, float)):
            raise ValueError("Trader risk_reward_ratio must be a number")

        trade_management = data.get("trade_management")
        if not isinstance(trade_management, dict):
            raise ValueError("Trader trade_management must be a JSON object")

        action_table = data.get("action_table")
        if not isinstance(action_table, list):
            raise ValueError("Trader action_table must be a list")

        key_levels = data.get("key_levels")
        if not isinstance(key_levels, dict):
            raise ValueError("Trader key_levels must be a JSON object")

        narrative = data.get("narrative")
        if not isinstance(narrative, str) or not narrative.strip():
            raise ValueError("Trader response is missing a non-empty narrative")

        cited_evidence = data.get("cited_evidence")
        if not isinstance(cited_evidence, list) or not all(
            isinstance(evidence_id, str) for evidence_id in cited_evidence
        ):
            raise ValueError("Trader cited_evidence must be a list of IDs")

        data_suggestions = data.get("data_suggestions")
        if not isinstance(data_suggestions, list):
            raise ValueError("Trader data_suggestions must be a list")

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
