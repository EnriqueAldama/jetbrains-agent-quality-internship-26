from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass
class ParsedMessage:
    role: str
    raw_content: str
    command: Optional[str] = None
    returncode: Optional[int] = None
    output: str = ""
    cost: Optional[float] = None
    timestamp: Optional[float] = None


@dataclass
class TrajectoryData:
    file_path: str
    messages: list[ParsedMessage]
    exit_status: str = "Unknown"
    instance_cost: Optional[float] = None
    step_limit: int = 250
    model_name: str = "unknown"
    trajectory_format: str = "unknown"

    @property
    def system_messages(self) -> list[ParsedMessage]:
        return [m for m in self.messages if m.role == "system"]

    @property
    def user_messages(self) -> list[ParsedMessage]:
        return [m for m in self.messages if m.role == "user"]

    @property
    def assistant_messages(self) -> list[ParsedMessage]:
        return [m for m in self.messages if m.role == "assistant"]

    @property
    def tool_messages(self) -> list[ParsedMessage]:
        return [m for m in self.messages if m.returncode is not None]

    @property
    def turns(self) -> int:
        return len(self.assistant_messages)


def load_trajectory(file_path: str) -> TrajectoryData:
    path = Path(file_path)
    data = _read_json(path)

    info = {}
    trajectory_format = "unknown"

    if isinstance(data, list):
        messages_data = data
    elif isinstance(data, dict):
        messages_data = data.get("messages")
        if messages_data is None:
            print(f"Warning: missing 'messages' in {path}", file=sys.stderr)
            messages_data = []
        info = data.get("info") or {}
        trajectory_format = data.get("trajectory_format", "unknown")
    else:
        print(f"Warning: unexpected JSON shape in {path}", file=sys.stderr)
        messages_data = []

    if not isinstance(messages_data, list):
        print(f"Warning: 'messages' is not a list in {path}", file=sys.stderr)
        messages_data = []

    parsed_messages = _parse_messages(messages_data)

    model_stats = info.get("model_stats") or {}
    config = info.get("config") or {}
    agent = config.get("agent") or {}
    model = config.get("model") or {}

    exit_status = info.get("exit_status", "Unknown")
    instance_cost = model_stats.get("instance_cost")
    step_limit = agent.get("step_limit", 250)
    model_name = model.get("model_name", "unknown")

    return TrajectoryData(
        file_path=str(path),
        messages=parsed_messages,
        exit_status=exit_status,
        instance_cost=instance_cost,
        step_limit=step_limit,
        model_name=model_name,
        trajectory_format=trajectory_format,
    )


def _read_json(path: Path):
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        return json.load(handle)


def _parse_messages(messages_data: list[dict]) -> list[ParsedMessage]:
    parsed: list[ParsedMessage] = []
    for msg in messages_data or []:
        if not isinstance(msg, dict):
            continue
        role = msg.get("role", "unknown")
        content = msg.get("content")
        raw_content = content if isinstance(content, str) else ""
        extra = msg.get("extra") or {}
        timestamp = extra.get("timestamp")

        if role == "assistant":
            commands = _extract_commands(msg, raw_content)
            command_value = "\n".join(commands) if commands else None
            parsed.append(
                ParsedMessage(
                    role=role,
                    raw_content=raw_content,
                    command=command_value,
                    cost=extra.get("cost"),
                    timestamp=timestamp,
                )
            )
            continue

        if role == "tool":
            returncode = _extract_returncode(msg, raw_content, allow_unknown=True)
            output = _extract_output(raw_content)
            parsed.append(
                ParsedMessage(
                    role=role,
                    raw_content=raw_content,
                    returncode=returncode,
                    output=output,
                    timestamp=timestamp,
                )
            )
            continue

        if role == "user":
            returncode = _extract_returncode(msg, raw_content, allow_unknown=False)
            if returncode is not None:
                output = _extract_output(raw_content)
                parsed.append(
                    ParsedMessage(
                        role=role,
                        raw_content=raw_content,
                        returncode=returncode,
                        output=output,
                        timestamp=timestamp,
                    )
                )
            else:
                parsed.append(
                    ParsedMessage(
                        role=role,
                        raw_content=raw_content,
                        timestamp=timestamp,
                    )
                )
            continue

        parsed.append(
            ParsedMessage(
                role=role,
                raw_content=raw_content,
                timestamp=timestamp,
            )
        )

    return parsed


def _extract_commands(message: dict, raw_content: str) -> list[str]:
    extra = message.get("extra") or {}
    actions = extra.get("actions")
    if isinstance(actions, list):
        cmds = [a.get("command") for a in actions if isinstance(a, dict) and a.get("command")]
        if cmds:
            return cmds

    tool_calls = message.get("tool_calls")
    if isinstance(tool_calls, list) and tool_calls:
        parsed = []
        for call in tool_calls:
            if not isinstance(call, dict):
                continue
            function = call.get("function") or {}
            args = function.get("arguments")
            if not isinstance(args, str):
                continue
            try:
                payload = json.loads(args)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict) and payload.get("command"):
                parsed.append(payload["command"])
        if parsed:
            return parsed

    if raw_content:
        match = re.search(
            r"```mswea_bash_command\s*\n(.*?)\n```", raw_content, re.DOTALL
        )
        if match:
            return [match.group(1).strip()]

    return []


def _extract_returncode(message: dict, raw_content: str, allow_unknown: bool) -> Optional[int]:
    extra = message.get("extra") or {}
    if "returncode" in extra:
        try:
            return int(extra["returncode"])
        except (TypeError, ValueError):
            return -1 if allow_unknown else None

    if raw_content:
        match = re.search(r"<returncode>(\d+)</returncode>", raw_content)
        if match:
            return int(match.group(1))
        match = re.search(r"returncode:\s*(\d+)", raw_content)
        if match:
            return int(match.group(1))

    return -1 if allow_unknown else None


def _extract_output(raw_content: str) -> str:
    if not raw_content:
        return ""
    match = re.search(r"<output>\n?(.*?)</output>", raw_content, re.DOTALL)
    if match:
        return match.group(1).strip()
    return raw_content.strip()
