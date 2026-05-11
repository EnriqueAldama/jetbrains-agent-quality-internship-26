from __future__ import annotations

from collections import Counter

from ..classifier import CommandType, classify_command, extract_written_files, split_commands
from .base import BaseMetric


class AgenticEditChurn(BaseMetric):
    name = "Agentic Edit Churn (M5)"
    description = "Fraction of writes targeting files already edited earlier in the trajectory."

    def compute(self, traj):
        write_commands = []
        for msg in traj.assistant_messages:
            if not msg.command:
                continue
            for cmd in split_commands(msg.command):
                if classify_command(cmd) == CommandType.WRITE:
                    write_commands.append(cmd)

        all_paths: list[str] = []
        for cmd in write_commands:
            paths = extract_written_files(cmd)
            all_paths.extend(paths)

        if not all_paths:
            most_file = "no_paths_extracted" if write_commands else "none"
            return {
                "edit_churn": 0.0,
                "file_edits_total": 0,
                "unique_files": 0,
                "most_edited_file": most_file,
                "most_edited_count": 0,
            }

        path_counts = Counter(all_paths)
        unique_files = len(path_counts)
        total = len(all_paths)
        churn = (total - unique_files) / total

        most_edited = path_counts.most_common(1)[0]
        return {
            "edit_churn": round(churn, 4),
            "file_edits_total": total,
            "unique_files": unique_files,
            "most_edited_file": most_edited[0],
            "most_edited_count": most_edited[1],
        }


class ExplorationRatio(BaseMetric):
    name = "Exploration Ratio (M6)"
    description = "Fraction of substantive commands that are read-only exploration."

    def compute(self, traj):
        counts = Counter()
        for msg in traj.assistant_messages:
            if not msg.command:
                continue
            for cmd in split_commands(msg.command):
                ct = classify_command(cmd)
                counts[ct] += 1

        n_read = counts[CommandType.READ]
        n_write = counts[CommandType.WRITE]
        n_test = counts[CommandType.TEST]
        substantive = n_read + n_write + n_test

        return {
            "explore_ratio": round(n_read / substantive, 4) if substantive else 0.0,
            "n_read": n_read,
            "n_write": n_write,
            "n_test": n_test,
            "n_infra": counts[CommandType.INFRA],
            "n_other": counts[CommandType.OTHER],
            "n_submit": counts[CommandType.SUBMIT],
        }
