from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

from rich.console import Console

from . import __version__
from .parser import load_trajectory
from .reporter import (
    compute_sections,
    csv_columns,
    csv_row,
    format_json,
    format_markdown,
    metric_definitions,
    print_table,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="trajlens",
        description="Trajectory quality analyser for mini-SWE-agent v2",
    )
    parser.add_argument(
        "path",
        nargs="?",
        help="Path to .traj.json file or directory of .traj.json files",
    )
    parser.add_argument(
        "--format",
        choices=["table", "json", "csv", "markdown"],
        default="table",
    )
    parser.add_argument(
        "--metrics",
        choices=["structural", "efficiency", "behavioral", "shape", "all"],
        default="all",
    )
    parser.add_argument(
        "--explain",
        action="store_true",
        help="Print metric definitions and exit",
    )
    parser.add_argument("--version", action="version", version=f"trajlens {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.explain:
        _print_explanations()
        return 0

    if not args.path:
        parser.error("path is required unless --explain is used")

    path = Path(args.path)
    console = Console()

    if path.is_dir():
        return _handle_batch(path, args, console)

    return _handle_single(path, args, console)


def _handle_single(path: Path, args, console: Console) -> int:
    try:
        traj = load_trajectory(str(path))
    except FileNotFoundError:
        print(f"Error: file not found: {path}", file=sys.stderr)
        return 1
    except json.JSONDecodeError as exc:
        print(f"Error: invalid JSON in {path}: {exc}", file=sys.stderr)
        return 1

    sections = compute_sections(
        traj,
        args.metrics,
        include_structural=args.format == "table",
    )

    if args.format == "table":
        print_table(console, traj, sections, args.metrics)
    elif args.format == "json":
        print(format_json(traj, sections))
    elif args.format == "csv":
        writer = csv.writer(sys.stdout)
        writer.writerow(csv_columns(args.metrics))
        writer.writerow(csv_row(traj, sections, args.metrics))
    elif args.format == "markdown":
        print(format_markdown(traj, sections))

    return 0


def _handle_batch(path: Path, args, console: Console) -> int:
    files = sorted(path.rglob("*.traj.json"))
    if not files:
        print(f"Warning: no .traj.json files found in {path}", file=sys.stderr)
        return 0

    error_count = 0
    success_count = 0
    status_counts = Counter()

    csv_writer = None
    json_started = False
    json_first = True

    if args.format == "csv":
        csv_writer = csv.writer(sys.stdout)
        csv_writer.writerow(csv_columns(args.metrics))

    if args.format == "json":
        sys.stdout.write("[")
        json_started = True

    for index, file_path in enumerate(files):
        try:
            traj = load_trajectory(str(file_path))
        except FileNotFoundError:
            print(f"Error: file not found: {file_path}", file=sys.stderr)
            error_count += 1
            continue
        except json.JSONDecodeError as exc:
            print(f"Error: invalid JSON in {file_path}: {exc}", file=sys.stderr)
            error_count += 1
            continue

        sections = compute_sections(
            traj,
            args.metrics,
            include_structural=args.format == "table",
        )

        if args.format == "table":
            if success_count > 0:
                console.print("-" * 60)
            print_table(console, traj, sections, args.metrics)
        elif args.format == "json":
            if not json_first:
                sys.stdout.write(",")
            sys.stdout.write(format_json(traj, sections))
            json_first = False
        elif args.format == "csv":
            if csv_writer:
                csv_writer.writerow(csv_row(traj, sections, args.metrics))
        elif args.format == "markdown":
            if success_count > 0:
                print("\n---\n")
            print(format_markdown(traj, sections), end="")

        success_count += 1
        status_counts[traj.exit_status] += 1

    if json_started:
        sys.stdout.write("]\n")

    _print_summary(len(files), status_counts)

    return 1 if error_count > 0 else 0


def _print_explanations() -> None:
    for metric in metric_definitions():
        print(f"{metric.name}: {metric.description}")


def _print_summary(total: int, status_counts: Counter) -> None:
    submitted = status_counts.get("Submitted", 0)
    limits = status_counts.get("LimitsExceeded", 0)
    format_error = status_counts.get("FormatError", 0)
    print(
        f"Processed {total} trajectories | {submitted} submitted | "
        f"{limits} limits exceeded | {format_error} format error",
        file=sys.stderr,
    )
