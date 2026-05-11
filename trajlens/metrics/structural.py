from __future__ import annotations

from .base import BaseMetric


class StructuralMetrics(BaseMetric):
    name = "Structural Metrics (M1-M3)"
    description = "Counts of system/user/assistant/tool messages plus A:T ratio and budget usage."

    def compute(self, trajectory):
        n_system = len(trajectory.system_messages)
        n_user = len([m for m in trajectory.user_messages if m.returncode is None])
        n_assistant = len(trajectory.assistant_messages)
        n_tool = len(trajectory.tool_messages)
        n_total = len(trajectory.messages)
        n_turns = trajectory.turns

        ratio_at = round(n_assistant / n_tool, 2) if n_tool else 0.0
        budget_pct = round((n_turns / trajectory.step_limit) * 100, 1) if trajectory.step_limit else 0.0

        return {
            "n_system": n_system,
            "n_user": n_user,
            "n_assistant": n_assistant,
            "n_tool": n_tool,
            "n_total": n_total,
            "n_turns": n_turns,
            "ratio_at": ratio_at,
            "budget_pct": budget_pct,
        }
