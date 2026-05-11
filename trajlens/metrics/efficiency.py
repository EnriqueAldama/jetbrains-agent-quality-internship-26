from __future__ import annotations

from .base import BaseMetric


class ToolErrorRate(BaseMetric):
    name = "Tool Error Rate (M4)"
    description = "Fraction of tool executions that returned a non-zero exit code."

    def compute(self, traj):
        observations = traj.tool_messages
        if not observations:
            return {
                "error_rate": 0.0,
                "n_errors": 0,
                "n_successes": 0,
                "max_consec_errors": 0,
                "spiral_detected": False,
            }

        returncodes = [m.returncode for m in observations]
        n_errors = sum(1 for rc in returncodes if rc != 0)
        n_successes = len(returncodes) - n_errors
        error_rate = n_errors / len(returncodes)

        max_run = 0
        current_run = 0
        for rc in returncodes:
            if rc != 0:
                current_run += 1
                max_run = max(max_run, current_run)
            else:
                current_run = 0

        return {
            "error_rate": round(error_rate, 4),
            "n_errors": n_errors,
            "n_successes": n_successes,
            "max_consec_errors": max_run,
            "spiral_detected": max_run >= 5,
        }
