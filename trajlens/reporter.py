from __future__ import annotations

import json
from pathlib import Path

from rich.console import Console

from .classifier import CommandType, classify_command, split_commands
from .metrics import (
    AgenticEditChurn,
    ExplorationRatio,
    StepBudgetEfficiency,
    StructuralMetrics,
    ToolErrorRate,
)


def metric_definitions():
    return [
        StructuralMetrics(),
        ToolErrorRate(),
        AgenticEditChurn(),
        ExplorationRatio(),
        StepBudgetEfficiency(),
    ]


def compute_sections(traj, selection: str, include_structural: bool = False):
    sections: dict[str, dict] = {}

    if selection in ("structural", "all") or include_structural:
        sections["structural"] = StructuralMetrics().compute(traj)

    if selection in ("efficiency", "all"):
        sections["efficiency"] = ToolErrorRate().compute(traj)

    if selection in ("behavioral", "all"):
        data = {}
        data.update(AgenticEditChurn().compute(traj))
        data.update(ExplorationRatio().compute(traj))
        sections["behavioral"] = data

    if selection in ("shape", "all"):
        sections["shape"] = StepBudgetEfficiency().compute(traj)

    return sections


def print_table(console: Console, traj, sections: dict, selection: str) -> None:
    file_name = Path(traj.file_path).name
    console.print(f"TrajLens | {file_name}")
    console.print(f"Model: {traj.model_name} | Exit: {traj.exit_status}")
    console.print("")

    structural = sections.get("structural")
    if structural:
        _print_section_header(console, "Structural")
        _print_message_breakdown(console, structural, traj.step_limit)
        console.print("")

    if selection in ("efficiency", "all") and "efficiency" in sections:
        _print_section_header(console, "Efficiency")
        _print_efficiency(console, sections["efficiency"])
        console.print("")

    if selection in ("behavioral", "all") and "behavioral" in sections:
        _print_section_header(console, "Behavioral")
        _print_behavioral(console, sections["behavioral"])
        console.print("")

    if selection in ("shape", "all") and "shape" in sections:
        _print_section_header(console, "Shape")
        _print_shape(console, traj, sections["shape"])
        console.print("")


def format_json(traj, sections: dict) -> str:
    payload = {
        "file": Path(traj.file_path).name,
        "model": traj.model_name,
        "exit_status": traj.exit_status,
    }
    for key, values in sections.items():
        payload[key] = values
    return json.dumps(payload)


def format_markdown(traj, sections: dict) -> str:
    lines = [f"# TrajLens: {Path(traj.file_path).name}", ""]
    lines.append(f"Model: {traj.model_name} | Exit: {traj.exit_status}")
    lines.append("")

    for section, values in sections.items():
        title = section.capitalize()
        lines.append(f"## {title}")
        lines.append("| Metric | Value |")
        lines.append("| --- | --- |")
        for key, value in values.items():
            lines.append(f"| {key} | {value} |")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def csv_columns(selection: str) -> list[str]:
    columns = ["file", "model", "exit_status"]

    if selection in ("structural", "all"):
        columns.extend(
            [
                "n_system",
                "n_user",
                "n_assistant",
                "n_tool",
                "n_total",
                "n_turns",
                "ratio_at",
                "budget_pct",
            ]
        )

    if selection in ("efficiency", "all"):
        columns.extend(
            [
                "error_rate",
                "n_errors",
                "max_consec_errors",
                "spiral_detected",
            ]
        )

    if selection in ("behavioral", "all"):
        columns.extend(
            [
                "edit_churn",
                "file_edits_total",
                "unique_files",
                "explore_ratio",
                "n_read",
                "n_write",
                "n_test",
            ]
        )

    if selection in ("shape", "all"):
        columns.extend(["efficiency_score", "budget_used", "productive_ratio"])

    return columns


def csv_row(traj, sections: dict, selection: str) -> list:
    row = [Path(traj.file_path).name, traj.model_name, traj.exit_status]

    if selection in ("structural", "all"):
        structural = sections.get("structural", {})
        row.extend(
            [
                structural.get("n_system"),
                structural.get("n_user"),
                structural.get("n_assistant"),
                structural.get("n_tool"),
                structural.get("n_total"),
                structural.get("n_turns"),
                structural.get("ratio_at"),
                structural.get("budget_pct"),
            ]
        )

    if selection in ("efficiency", "all"):
        efficiency = sections.get("efficiency", {})
        row.extend(
            [
                efficiency.get("error_rate"),
                efficiency.get("n_errors"),
                efficiency.get("max_consec_errors"),
                efficiency.get("spiral_detected"),
            ]
        )

    if selection in ("behavioral", "all"):
        behavioral = sections.get("behavioral", {})
        row.extend(
            [
                behavioral.get("edit_churn"),
                behavioral.get("file_edits_total"),
                behavioral.get("unique_files"),
                behavioral.get("explore_ratio"),
                behavioral.get("n_read"),
                behavioral.get("n_write"),
                behavioral.get("n_test"),
            ]
        )

    if selection in ("shape", "all"):
        shape = sections.get("shape", {})
        row.extend(
            [
                shape.get("efficiency_score"),
                shape.get("budget_used"),
                shape.get("productive_ratio"),
            ]
        )

    return row


def _print_section_header(console: Console, title: str) -> None:
    console.print(title)
    console.print("-" * len(title))


def _print_message_breakdown(console: Console, structural: dict, step_limit: int) -> None:
    ratio_label = _label_ratio(structural.get("ratio_at", 0.0))

    console.print("Message Breakdown")
    console.print("-" * len("Message Breakdown"))
    console.print(f"System messages  : {structural.get('n_system', 0)}")
    console.print(f"User messages    : {structural.get('n_user', 0)}")
    console.print(f"Assistant msgs   : {structural.get('n_assistant', 0)}")
    console.print(f"Tool messages    : {structural.get('n_tool', 0)}")
    console.print(f"Total messages   : {structural.get('n_total', 0)}")

    n_turns = structural.get("n_turns", 0)
    budget_pct = structural.get("budget_pct", 0.0)
    console.print(f"Turns taken      : {n_turns} / {step_limit} ({budget_pct}% of budget)")
    console.print(f"A:T ratio        : {structural.get('ratio_at', 0.0):.2f} ({ratio_label})")


def _print_efficiency(console: Console, efficiency: dict) -> None:
    error_rate = efficiency.get("error_rate", 0.0)
    n_errors = efficiency.get("n_errors", 0)
    n_successes = efficiency.get("n_successes", 0)
    total = n_errors + n_successes
    max_errors = efficiency.get("max_consec_errors", 0)
    spiral = efficiency.get("spiral_detected", False)

    console.print(
        f"Tool error rate    : {error_rate * 100:.1f}% ({n_errors} / {total} calls failed)"
    )
    spiral_text = "spiral detected" if spiral else "no spiral detected"
    console.print(f"Max consec. errors : {max_errors} ({spiral_text})")


def _print_behavioral(console: Console, behavioral: dict) -> None:
    edit_churn = behavioral.get("edit_churn", 0.0)
    total_edits = behavioral.get("file_edits_total", 0)
    unique_files = behavioral.get("unique_files", 0)
    most_file = behavioral.get("most_edited_file", "none")
    most_count = behavioral.get("most_edited_count", 0)

    console.print(
        f"Edit churn       : {edit_churn:.2f} ({total_edits} total edits -> {unique_files} unique files)"
    )
    if most_file == "no_paths_extracted":
        console.print("Most edited file : no paths extracted")
    else:
        console.print(f"Most edited file : {most_file} (x{most_count})")

    explore_ratio = behavioral.get("explore_ratio", 0.0)
    label = _label_exploration(explore_ratio)
    console.print(f"Exploration ratio: {explore_ratio:.2f} ({label})")

    n_read = behavioral.get("n_read", 0)
    n_write = behavioral.get("n_write", 0)
    n_test = behavioral.get("n_test", 0)
    n_infra = behavioral.get("n_infra", 0)
    console.print(
        f"Command breakdown: {n_read} read | {n_write} write | {n_test} test | {n_infra} infra"
    )


def _print_shape(console: Console, traj, shape: dict) -> None:
    budget_used = shape.get("budget_used", 0.0)
    n_turns = shape.get("n_turns", 0)
    step_limit = shape.get("step_limit", traj.step_limit)
    efficiency_score = shape.get("efficiency_score", 0.0)

    counts = _command_counts(traj)
    productive = counts.get(CommandType.WRITE, 0) + counts.get(CommandType.TEST, 0)
    productive_ratio = shape.get("productive_ratio", 0.0)

    console.print(f"Budget used       : {budget_used * 100:.1f}% ({n_turns} / {step_limit} steps)")
    console.print(
        f"Productive steps  : {productive_ratio * 100:.1f}% ({productive} / {n_turns} steps write or test)"
    )
    console.print(f"Efficiency score  : {efficiency_score:.2f} ({_label_efficiency(efficiency_score)})")


def _command_counts(traj) -> dict:
    counts = {}
    for msg in traj.assistant_messages:
        if not msg.command:
            continue
        for cmd in split_commands(msg.command):
            ct = classify_command(cmd)
            counts[ct] = counts.get(ct, 0) + 1
    return counts


def _label_ratio(ratio: float) -> str:
    if ratio > 1.0:
        return "reasoning-heavy"
    if ratio < 1.0:
        return "tool-heavy"
    return "balanced"


def _label_exploration(ratio: float) -> str:
    if ratio < 0.4:
        return "under-exploration"
    if ratio > 0.7:
        return "over-exploration"
    return "balanced"


def _label_efficiency(score: float) -> str:
    if score > 1.5:
        return "very efficient"
    if score >= 0.8:
        return "good efficiency"
    if score >= 0.4:
        return "average"
    return "low efficiency"
