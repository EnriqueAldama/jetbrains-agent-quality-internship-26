from __future__ import annotations

from ..classifier import CommandType, classify_command, split_commands
from .base import BaseMetric


class StepBudgetEfficiency(BaseMetric):
    name = "Step Budget Efficiency (M7)"
    description = "Fraction of step budget used vs productive steps taken."

    def compute(self, traj):
        n_turns = traj.turns
        step_limit = traj.step_limit

        n_write = 0
        n_test = 0
        for msg in traj.assistant_messages:
            if not msg.command:
                continue
            for cmd in split_commands(msg.command):
                ct = classify_command(cmd)
                if ct == CommandType.WRITE:
                    n_write += 1
                elif ct == CommandType.TEST:
                    n_test += 1

        budget_used = n_turns / step_limit if step_limit else 0.0
        productive_ratio = (n_write + n_test) / n_turns if n_turns else 0.0
        efficiency_score = productive_ratio / budget_used if budget_used else 0.0

        return {
            "budget_used": round(budget_used, 4),
            "productive_ratio": round(productive_ratio, 4),
            "efficiency_score": round(efficiency_score, 4),
            "n_turns": n_turns,
            "step_limit": step_limit,
            "exit_status": traj.exit_status,
        }
