from __future__ import annotations

import re
from enum import Enum


class CommandType(Enum):
    READ = "read"
    WRITE = "write"
    TEST = "test"
    SUBMIT = "submit"
    INFRA = "infra"
    OTHER = "other"


TEST_PATTERNS = [
    r"\bpytest\b",
    r"\bpython\s+-m\s+pytest\b",
    r"\bpython\s+-m\s+unittest\b",
    r"\bmake\s+test\b",
    r"\bmake\s+check\b",
    r"\btox\b",
    r"\bnox\b",
    r"\bpython\s+test_\w+\.py\b",
    r"\bpython\s+-m\s+nose\b",
    r"\brunpy\b",
    r"\bpython\s+run_tests\b",
]

WRITE_PATTERNS = [
    r"\bsed\s+-i\b",
    r"cat\s+<<\s*[\'"]?EOF",
    r">\s*\S+\.(py|txt|json|yaml|yml|cfg|ini|toml|sh|md|rst|java|kt)",
    r">>\s*\S+\.(py|txt|json|yaml|yml|cfg|ini|toml|sh|md|rst|java|kt)",
    r"\bpatch\b.*-p\d*",
    r"\bgit\s+apply\b",
    r"\btouch\b\s+\S+\.\w+",
    r"\bcp\b.*\.(py|txt|yaml|yml)\b",
    r"\bmv\b.*\.(py|txt|yaml|yml)\b",
    r"\btruncate\b",
    r"\btee\b\s+\S+",
    r"\bpython\b.*-c.*open\(.*[\"\']w[\"\']",
]

READ_KEYWORDS = {
    "cat",
    "grep",
    "find",
    "ls",
    "head",
    "tail",
    "less",
    "more",
    "wc",
    "file",
    "stat",
    "diff",
    "git",
    "echo",
    "which",
    "type",
    "python",
    "python3",
}

INFRA_KEYWORDS = {
    "cd",
    "export",
    "pip",
    "pip3",
    "apt",
    "apt-get",
    "conda",
    "source",
    "alias",
    "unset",
    "set",
    "env",
    "printenv",
    "uname",
    "pwd",
    "whoami",
    "hostname",
}


def split_commands(command: str) -> list[str]:
    if not command:
        return []
    return [part.strip() for part in command.split("\n") if part.strip()]


def classify_command(command: str) -> CommandType:
    cmd = (command or "").strip()
    if not cmd:
        return CommandType.OTHER

    if "COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT" in cmd:
        return CommandType.SUBMIT

    leading = cmd.split()[0] if cmd.split() else ""

    for pattern in TEST_PATTERNS:
        if re.search(pattern, cmd):
            return CommandType.TEST

    for pattern in WRITE_PATTERNS:
        if re.search(pattern, cmd):
            return CommandType.WRITE

    first_word = leading.lstrip("./").split("/")[-1] if leading else ""

    if first_word in INFRA_KEYWORDS:
        return CommandType.INFRA

    if first_word in READ_KEYWORDS:
        if first_word in ("python", "python3"):
            return CommandType.READ
        return CommandType.READ

    return CommandType.OTHER


def extract_written_files(command: str) -> list[str]:
    paths: list[str] = []

    m = re.search(r"\bsed\s+-i\b(?:\s+\'\'|\s+\"\")?\s+\'[^\']+\'\s+(.+)", command)
    if m:
        paths.extend(m.group(1).split())

    for m in re.finditer(
        r">>?\s*([^\s|&;]+\.(?:py|txt|json|yaml|yml|cfg|ini|toml|sh|md|rst|java|kt))",
        command,
    ):
        paths.append(m.group(1))

    m = re.search(r"cat\s+<<[\'\"]?EOF[\'\"]?\s*>>?\s*(\S+)", command)
    if m:
        paths.append(m.group(1))

    m = re.search(r"\bpatch\b.*?(\S+\.(?:py|txt|java|kt))(?:\s|$)", command)
    if m:
        paths.append(m.group(1))

    m = re.search(r"\bgit\s+apply\s+(\S+)", command)
    if m:
        paths.append(m.group(1))

    return [p.lstrip("./") for p in paths if p and not p.startswith("-")]
