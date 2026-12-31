"""A tiny PM that runs the configured analysts and writes a Markdown report."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from tradingagents.roles.base import RoleBase, RoleOutput
from tradingagents.utils.json_parser import extract_json


class SimplePMRole(RoleBase):
    role_id = "simple_pm"
    plugin_type = "role"
    consumes = {"market_outlook", "news_outlook", "fundamental_score"}
    produces = {"final_report"}
    template = "simple_pm.j2"

    def prepare_context(self, ctx: Any) -> dict[str, Any]:
        analyst_outputs = {}
        for role_id in ctx.recipe.team.analysts:
            output = ctx.prior_outputs.get(role_id)
            if output is not None:
                analyst_outputs[role_id] = {
                    "narrative": output.narrative,
                    "fields": output.fields,
                }
        return {
            "ticker": ctx.ticker,
            "output_language": ctx.lang,
            "analyst_outputs": analyst_outputs,
        }

    def run_team(self, ctx: Any, cached_decision: Any = None) -> RoleOutput:
        role_runner = ctx.shared_state.get("role_runner")
        if role_runner is None:
            raise RuntimeError("role_runner is required by SimplePMRole.run_team")
        state = ctx.shared_state.get("role_execution_state")
        for role_id in ctx.recipe.team.analysts:
            role_runner.run(ctx.recipe.roles[role_id], ctx, state=state)
        output = self.analyze(ctx)
        ctx.prior_outputs[self.role_id] = output
        persister = ctx.shared_state.get("role_output_persister")
        if callable(persister):
            persister(self.role_id, output)
        return output

    def analyze(self, ctx: Any) -> RoleOutput:
        output = super().analyze(ctx)
        report_text = str(output.fields.get("final_report") or output.narrative)
        report_dir = Path(ctx.run_dir) / "report"
        report_dir.mkdir(parents=True, exist_ok=True)
        report_path = report_dir / "full_team_report.md"
        report_path.write_text(report_text, encoding="utf-8")
        output.fields["generated_files"] = [str(report_path)]
        output.fields["citations"] = []
        return output

    def parse_output(self, raw_response: str) -> RoleOutput:
        data = extract_json(raw_response)
        if not isinstance(data, dict):
            raise ValueError("simple_pm response must be a JSON object")
        final_report = str(data.get("final_report") or "").strip()
        narrative = str(data.get("narrative") or final_report).strip()
        if not final_report:
            raise ValueError("simple_pm response is missing final_report")
        return RoleOutput(
            role_id=self.role_id,
            fields={"final_report": final_report},
            narrative=narrative,
            cited_evidence=[
                str(item) for item in (data.get("cited_evidence") or []) if item
            ],
        )
