# TrajLens — Copilot Implementation Context

> **Purpose of this document:** This is a complete specification for building TrajLens, a
> Python CLI tool that analyses mini-SWE-agent v2 trajectory files and computes quality metrics.
> Read every section before writing any code. All implementation decisions are made here.

---

## 1. Project Overview

### What this is

TrajLens is a command-line trajectory analyser for the JetBrains research internship on
*agentic trajectory quality metrics*. It takes mini-SWE-agent v2 trajectory JSON files as
input and outputs structured quality metrics to the terminal.

### Research context (important — shapes every design decision)

The internship investigates whether binary pass/fail metrics (SWE-bench resolve rate) are
sufficient to evaluate coding agents, or whether the **trajectory itself** — the sequence of
bash commands, tool calls, errors, and file edits — reveals additional signal about agent
quality. TrajLens implements a first set of trajectory-quality metrics grounded in recent
literature (TRAJEVAL arXiv 2603.24631; SlopCodeBench arXiv 2603.24755; Wink arXiv
2602.17037; AgentDiet FSE 2026).

### Language and stack

- **Python 3.11+**
- Standard library only for core logic: `json`, `re`, `argparse`, `pathlib`, `dataclasses`,
  `collections`, `math`, `sys`
- `rich` for terminal formatting (tables, colours) — single allowed third-party dependency
- No pandas, no numpy — keep it lightweight and easy to install

### Repository layout to produce

```
trajlens/
├── README.md
├── pyproject.toml            ← pip install -e . entry point
├── trajlens/
│   ├── __init__.py
│   ├── cli.py                ← argparse entry point, main()
│   ├── parser.py             ← JSON loading → TrajectoryData dataclass
│   ├── classifier.py         ← bash command → CommandType enum
│   ├── metrics/
│   │   ├── __init__.py
│   │   ├── base.py           ← abstract BaseMetric class
│   │   ├── structural.py     ← M1–M3 (message counts)
│   │   ├── efficiency.py     ← M4 (Tool Error Rate)
│   │   ├── behavioral.py     ← M5 (Edit Churn), M6 (Exploration Ratio)
│   │   └── shape.py          ← M7 (Step Budget Efficiency)
│   └── reporter.py           ← format results as table / json / csv
├── tests/
│   ├── fixtures/
│   │   └── sample.traj.json  ← minimal real-looking trajectory for tests
│   ├── test_parser.py
│   ├── test_classifier.py
│   └── test_metrics.py
└── data/
    └── .gitkeep              ← user puts downloaded .traj.json files here
```

---

## 2. Data Source

### Where trajectories come from

All trajectories are downloaded from **[swebench.com](https://swebench.com)** leaderboard.
Each leaderboard entry for `mini-SWE-agent-v2` links to individual trajectory files. The
user downloads them as `.traj.json` files manually and passes the file path (or a directory
of files) to TrajLens.

**The tool does NOT download anything from the internet.** It only reads local files.

### File naming convention

SWE-bench trajectory files are named after the instance ID, e.g.:
```
django__django-11099.traj.json
sympy__sympy-15599.traj.json
```

---

## 3. Trajectory JSON Format (mini-SWE-agent v2 — exact spec)

### Top-level structure

Every `.traj.json` file is a JSON object with three top-level keys:

```json
{
  "info": { ... },
  "messages": [ ... ],
  "trajectory_format": "mini-swe-agent-1.1"
}
```

The parser must handle the case where `trajectory_format` is absent (older files) and
where the top-level object IS the messages array (some swebench.com exports omit `info`).

### `info` object (may be absent — handle gracefully)

```json
{
  "info": {
    "model_stats": {
      "instance_cost": 0.05,
      "api_calls": 12
    },
    "exit_status": "Submitted",
    "submission": "diff --git a/file.py ...",
    "config": {
      "agent": { "step_limit": 250, "cost_limit": 3.0 },
      "model": { "model_name": "anthropic/claude-opus-4-6" }
    },
    "mini_version": "2.0.0"
  }
}
```

Key fields to extract from `info`:
- `info.exit_status` — `"Submitted"` | `"LimitsExceeded"` | `"FormatError"` | other string
- `info.model_stats.instance_cost` — float, total API cost in USD (may be absent)
- `info.config.agent.step_limit` — int, default 250 if absent

### `messages` array — the trajectory

The messages array is a flat linear sequence of OpenAI-format chat messages. mini-SWE-agent v2
uses **tool-calling format by default**, which means:

| Role | Meaning | Frequency |
|------|---------|-----------|
| `system` | Agent system prompt | 1 per trajectory |
| `user` | Task description (GitHub issue) | 1 per trajectory (first user msg) |
| `assistant` | Model response + tool invocation | 1 per turn |
| `tool` | Bash execution result (returncode + output) | 1 per turn |

**Tool-calling assistant message:**
```json
{
  "role": "assistant",
  "content": "Let me check the repository structure.",
  "tool_calls": [
    {
      "id": "toolu_01XYZ",
      "type": "function",
      "function": {
        "name": "bash",
        "arguments": "{\"command\": \"find . -name '*.py' | head -20\"}"
      }
    }
  ],
  "extra": {
    "actions": [{"command": "find . -name '*.py' | head -20"}],
    "cost": 0.0031,
    "timestamp": 1706000010.0
  }
}
```

**Tool result message:**
```json
{
  "role": "tool",
  "content": "<returncode>0</returncode>\n<output>\n./django/db/models.py\n./django/utils/text.py\n</output>",
  "tool_call_id": "toolu_01XYZ",
  "extra": {
    "returncode": 0,
    "timestamp": 1706000011.0
  }
}
```

**Text-based fallback format** (some older trajectories or non-Anthropic models):

In this variant there are NO `role: "tool"` messages. Instead, observations come back as
`role: "user"` messages:
```json
{
  "role": "user",
  "content": "<returncode>0</returncode>\n<output>\n./django/db/models.py\n</output>",
  "extra": { "returncode": 0 }
}
```

And assistant messages have the command in content (no `tool_calls`):
```json
{
  "role": "assistant",
  "content": "```mswea_bash_command\nfind . -name '*.py' | head -20\n```",
  "extra": { "actions": [{"command": "find . -name '*.py' | head -20"}] }
}
```

### How to detect which format variant

```python
has_tool_messages = any(m["role"] == "tool" for m in messages)
# True  → tool-calling format (default v2)
# False → text-based format (legacy or non-Anthropic model)
```

### Parsing the bash command from a message

**Priority order** (try in this order, fall through on absence/error):

1. `message["extra"]["actions"][0]["command"]`  ← most reliable, always a clean string
2. `message["tool_calls"][0]["function"]["arguments"]` → `json.loads(...)["command"]`
3. Regex on `message["content"]`:
   `re.search(r'```mswea_bash_command\s*\n(.*?)\n```', content, re.DOTALL)`

### Parsing the returncode from an observation message

**Priority order:**

1. `message["extra"]["returncode"]`  ← integer, always present when `extra` exists
2. Regex on `message["content"]`: `re.search(r'<returncode>(\d+)</returncode>', content)`
3. Regex fallback: `re.search(r'returncode:\s*(\d+)', content)`

If none match, treat as `returncode = -1` (unknown).

### Submission detection

The agent submits by running:
```bash
echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT
```
Detect this in the bash command string with:
```python
"COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT" in command
```
Or use `info.exit_status == "Submitted"` from the info block.

---

## 4. Core Data Model (dataclasses)

```python
from dataclasses import dataclass, field
from typing import Optional

@dataclass
class ParsedMessage:
    role: str                        # "system" | "user" | "assistant" | "tool"
    raw_content: str                 # raw content string (may be empty for tool-call msgs)
    command: Optional[str] = None    # bash command (assistant messages only)
    returncode: Optional[int] = None # exit code (tool/observation messages only)
    output: str = ""                 # tool output text
    cost: Optional[float] = None     # API cost for this call (assistant only)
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

    # Derived convenience properties (compute once after parsing)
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
        # In text-based format, observations are "user" messages with returncode
        # Tool messages are always the ones that have a returncode set
        return [m for m in self.messages if m.returncode is not None]

    @property
    def turns(self) -> int:
        """Number of (assistant + observation) pairs = agent steps taken."""
        return len(self.assistant_messages)
```

---

## 5. Command Classifier

The command classifier maps each bash command string to a `CommandType` enum. This is the
foundation of metrics M5, M6, and M7.

```python
from enum import Enum

class CommandType(Enum):
    READ   = "read"    # explores codebase, reads files
    WRITE  = "write"   # modifies files on disk
    TEST   = "test"    # runs tests or linters
    SUBMIT = "submit"  # final submission command
    INFRA  = "infra"   # environment setup (cd, export, pip, etc.)
    OTHER  = "other"   # unclassified
```

### Classification rules — implement as ordered checks

Apply rules **in order**. First match wins.

```python
def classify_command(command: str) -> CommandType:
    cmd = command.strip()

    # 1. SUBMIT — check first, it's a special keyword
    if "COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT" in cmd:
        return CommandType.SUBMIT

    # 2. TEST — check before WRITE because pytest may be invoked with python
    leading = cmd.split()[0] if cmd.split() else ""
    TEST_PATTERNS = [
        r'\bpytest\b', r'\bpython\s+-m\s+pytest\b', r'\bpython\s+-m\s+unittest\b',
        r'\bmake\s+test\b', r'\bmake\s+check\b', r'\btox\b', r'\bnox\b',
        r'\bpython\s+test_\w+\.py\b', r'\bpython\s+-m\s+nose\b',
        r'\brunpy\b', r'\bpython\s+run_tests\b'
    ]
    for pattern in TEST_PATTERNS:
        if re.search(pattern, cmd):
            return CommandType.TEST

    # 3. WRITE — any command that mutates files
    WRITE_PATTERNS = [
        r'\bsed\s+-i\b',                    # in-place sed edit
        r'cat\s+<<\s*[\'"]?EOF',            # heredoc redirect
        r'>\s*\S+\.(py|txt|json|yaml|yml|cfg|ini|toml|sh|md|rst|java|kt)',  # redirect to file
        r'>>\s*\S+\.(py|txt|json|yaml|yml|cfg|ini|toml|sh|md|rst|java|kt)', # append to file
        r'\bpatch\b.*-p\d*',               # apply patch
        r'\bgit\s+apply\b',                # git apply patch
        r'\btouch\b\s+\S+\.\w+',           # create file
        r'\bcp\b.*\.(py|txt|yaml|yml)\b',  # copy file
        r'\bmv\b.*\.(py|txt|yaml|yml)\b',  # move/rename file
        r'\btruncate\b',
        r'\btee\b\s+\S+',                  # tee to file
        r'\bpython\b.*-c.*open\(.*["\']w["\']',  # python -c "open('f','w')..."
    ]
    for pattern in WRITE_PATTERNS:
        if re.search(pattern, cmd):
            return CommandType.WRITE

    # 4. READ — exploration and inspection
    READ_KEYWORDS = {
        'cat', 'grep', 'find', 'ls', 'head', 'tail', 'less', 'more',
        'wc', 'file', 'stat', 'diff', 'git', 'echo', 'which', 'type',
        'python', 'python3',  # when reading/printing, not writing
    }
    INFRA_KEYWORDS = {'cd', 'export', 'pip', 'pip3', 'apt', 'apt-get',
                      'conda', 'source', 'alias', 'unset', 'set', 'env',
                      'printenv', 'uname', 'pwd', 'whoami', 'hostname'}
    
    first_word = leading.lstrip('./').split('/')[-1]  # strip path prefix

    if first_word in INFRA_KEYWORDS:
        return CommandType.INFRA

    if first_word in READ_KEYWORDS:
        # Distinguish read-only python from write python
        if first_word in ('python', 'python3'):
            # If it opens a file for writing, it's WRITE (caught above already)
            # Here it's read-only: importing, printing, checking
            return CommandType.READ
        return CommandType.READ

    # 5. Default
    return CommandType.OTHER
```

### File path extraction (for Edit Churn metric)

Extract target file paths from WRITE-classified commands:

```python
def extract_written_files(command: str) -> list[str]:
    """
    Returns list of file paths targeted for writing in this command.
    Returns empty list if no file paths detected.
    """
    paths = []

    # sed -i 's/old/new/' filepath  or  sed -i '' 's/old/new/' filepath
    m = re.search(r'\bsed\s+-i\b(?:\s+\'\'|\s+"")?\s+\'[^\']+\'\s+(.+)', command)
    if m:
        paths.extend(m.group(1).split())

    # Redirect: > file.py  or  >> file.py
    for m in re.finditer(r'>>?\s*([^\s|&;]+\.(?:py|txt|json|yaml|yml|cfg|ini|toml|sh|md|rst|java|kt))', command):
        paths.append(m.group(1))

    # cat << EOF > file
    m = re.search(r'cat\s+<<[\'"]?EOF[\'"]?\s*>>?\s*(\S+)', command)
    if m:
        paths.append(m.group(1))

    # patch -p0 filepath  or  patch filepath
    m = re.search(r'\bpatch\b.*?(\S+\.(?:py|txt|java|kt))(?:\s|$)', command)
    if m:
        paths.append(m.group(1))

    # git apply patch_file
    m = re.search(r'\bgit\s+apply\s+(\S+)', command)
    if m:
        paths.append(m.group(1))

    # Normalise: strip leading ./
    return [p.lstrip('./') for p in paths if p and not p.startswith('-')]
```

---

## 6. Metrics Specification

### Abstract base (all metrics must implement)

```python
from abc import ABC, abstractmethod

class BaseMetric(ABC):
    name: str          # human-readable name, used as table row label
    description: str   # one-line explanation (shown with --explain flag)

    @abstractmethod
    def compute(self, trajectory: TrajectoryData) -> dict[str, float | int | str]:
        """
        Returns a dict of {metric_key: value}.
        One metric class can return multiple related values.
        """
        ...
```

---

### M1–M3 · Structural Metrics (required by task spec)

**Class:** `StructuralMetrics` in `metrics/structural.py`

These are the five counts required by the task. Implement as a single class returning
all counts together.

```
Returns:
  n_system      int   number of role="system" messages
  n_user        int   number of role="user" messages (excl. observation messages)
  n_assistant   int   number of role="assistant" messages
  n_tool        int   number of observation/tool messages (returncode present)
  n_total       int   total messages in the array
  n_turns       int   agent steps = len(assistant_messages) = len(tool_messages)
  ratio_at      float assistant/tool ratio (>1 = reasoning-heavy, <1 = tool-heavy)
  budget_pct    float n_turns / step_limit * 100  (% of 250-step budget consumed)
```

**Important distinction:** In text-based format trajectories, user messages include BOTH the
initial task description AND observation messages (the tool results). The `n_user` count
for the required output should count ONLY the initial task message(s), not observations.
Use the `returncode is not None` field to distinguish observations.

**Required output format** (print this to stdout regardless of --format flag):

```
════════════════════════════════
  Message Breakdown
════════════════════════════════
  System messages  :     1
  User messages    :     1
  Assistant msgs   :    32
  Tool messages    :    32
  ────────────────────────────
  Total messages   :    66
════════════════════════════════
  Turns taken      :    32  /  250  (12.8% of budget)
  A:T ratio        :  1.00  (balanced)
════════════════════════════════
```

---

### M4 · Tool Error Rate

**Class:** `ToolErrorRate` in `metrics/efficiency.py`  
**Research basis:** Wink (arXiv 2602.17037); "Beyond Final Code" (arXiv 2503.12374)

**Definition:** Fraction of tool executions that returned a non-zero exit code.

```
Returns:
  error_rate          float  [0.0, 1.0]  non-zero returncodes / total tool calls
  n_errors            int    count of failed commands
  n_successes         int    count of successful commands (returncode == 0)
  max_consec_errors   int    longest consecutive run of non-zero returncodes
  spiral_detected     bool   True if max_consec_errors >= 5
```

**Algorithm:**

```python
def compute(self, traj: TrajectoryData) -> dict:
    observations = traj.tool_messages  # messages with returncode set
    if not observations:
        return {"error_rate": 0.0, "n_errors": 0, ...}

    returncodes = [m.returncode for m in observations]
    n_errors = sum(1 for rc in returncodes if rc != 0)
    n_successes = len(returncodes) - n_errors
    error_rate = n_errors / len(returncodes)

    # Compute longest consecutive error run
    max_run = current_run = 0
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
```

**Interpretation thresholds:**

| error_rate | interpretation |
|-----------|----------------|
| 0.00–0.10 | Low — precise commands |
| 0.10–0.25 | Normal — some trial and error |
| 0.25–0.40 | Elevated — struggling with environment |
| 0.40+     | High — significant confusion |
| spiral_detected = True | Agent lost direction mid-trajectory |

---

### M5 · Agentic Edit Churn

**Class:** `AgenticEditChurn` in `metrics/behavioral.py`  
**Research basis:** Named explicitly in the JetBrains internship description; operationalises
"verbosity" from SlopCodeBench (arXiv 2603.24755) and "edit precision" from TRAJEVAL
(arXiv 2603.24631) at the process level (no reference patch required).

**Definition:** The fraction of total write operations that target a file already written
to earlier in the same trajectory. A churn of 0 means every file was edited exactly once
(surgical). A churn of 1 means the agent never edits a new file — pure thrashing.

```
Formula:
  file_edits_total   = total WRITE-classified commands with extractable file path
  unique_files       = |{distinct file paths across all write commands}|
  edit_churn         = (file_edits_total - unique_files) / file_edits_total
                       (0.0 if file_edits_total == 0)

Returns:
  edit_churn          float  [0.0, 1.0]
  file_edits_total    int    total write operations with a detectable file path
  unique_files        int    distinct files written to
  most_edited_file    str    file path with the most write operations (or "none")
  most_edited_count   int    how many times that file was written to
```

**Algorithm:**

```python
from collections import Counter

def compute(self, traj: TrajectoryData) -> dict:
    write_commands = [
        m.command for m in traj.assistant_messages
        if m.command and classify_command(m.command) == CommandType.WRITE
    ]

    all_paths = []
    for cmd in write_commands:
        paths = extract_written_files(cmd)
        all_paths.extend(paths)

    if not all_paths:
        return {
            "edit_churn": 0.0,
            "file_edits_total": 0,
            "unique_files": 0,
            "most_edited_file": "none",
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
```

**Interpretation thresholds:**

| edit_churn | interpretation |
|-----------|----------------|
| 0.00–0.10 | Surgical — agent commits correct edits first time |
| 0.10–0.35 | Normal — expected refinement |
| 0.35–0.60 | Elevated — notable re-editing, possible uncertainty |
| 0.60+     | Thrashing — agent rewrites same files repeatedly |

**Fallback for empty path extraction:** If no file paths can be extracted from write
commands (e.g., all writes use variables or complex pipelines), return `edit_churn = 0.0`
with a note in the `most_edited_file` field: `"no_paths_extracted"`.

---

### M6 · Exploration Ratio

**Class:** `ExplorationRatio` in `metrics/behavioral.py`  
**Research basis:** TRAJEVAL (arXiv 2603.24631) — "all agents examine 22× more functions
than necessary"; "read stage precision around 4–5%". This metric provides the same
explore/exploit signal without needing a reference patch.

**Definition:** Fraction of substantive commands (READ + WRITE + TEST) that are READ-class.
INFRA and OTHER commands are excluded from the denominator as they do not represent
strategic choices.

```
Formula:
  substantive = n_read + n_write + n_test
  explore_ratio = n_read / substantive  (0.0 if substantive == 0)

Returns:
  explore_ratio   float  [0.0, 1.0]
  n_read          int    read/exploration commands
  n_write         int    write/edit commands
  n_test          int    test-execution commands
  n_infra         int    infrastructure commands (excluded from ratio)
  n_other         int    unclassified (excluded from ratio)
  n_submit        int    submission commands
```

**Algorithm:**

```python
def compute(self, traj: TrajectoryData) -> dict:
    counts = Counter()
    for msg in traj.assistant_messages:
        if msg.command:
            ct = classify_command(msg.command)
            counts[ct] += 1

    n_read  = counts[CommandType.READ]
    n_write = counts[CommandType.WRITE]
    n_test  = counts[CommandType.TEST]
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
```

**Interpretation thresholds:**

| explore_ratio | interpretation |
|--------------|----------------|
| < 0.40 | Under-exploration — agent acts before understanding |
| 0.40–0.70 | Balanced — healthy explore/exploit trade-off |
| > 0.70 | Over-exploration — agent reads excessively before committing |

Hypothesis: reasoning-flagged models (high-reasoning in the leaderboard) will show
explore_ratio > 0.55, while standard models show explore_ratio < 0.50.

---

### M7 · Step Budget Efficiency

**Class:** `StepBudgetEfficiency` in `metrics/shape.py`  
**Research basis:** AgentDiet (FSE 2026); Wink (arXiv 2602.17037) — "Tokens per Session"
as primary A/B metric; "Optimizing Agentic Workflows" (arXiv 2601.22037) — "length of
execution trajectories" as a key cost proxy.

**Definition:** Two sub-metrics combined.

1. `budget_used` — what fraction of the 250-step limit was consumed.
2. `productive_ratio` — of the steps taken, what fraction were productive (WRITE or TEST),
   not mere exploration or retries.

```
Formula:
  budget_used      = n_turns / step_limit          (0.0–1.0, can exceed 1.0 if limit increased)
  productive_ratio = (n_write + n_test) / n_turns  (0.0 if n_turns == 0)
  efficiency_score = productive_ratio / budget_used (higher is better; 0.0 if budget_used == 0)

Returns:
  budget_used       float  fraction of step limit consumed
  productive_ratio  float  fraction of steps that are write or test
  efficiency_score  float  combined efficiency (productive_ratio / budget_used)
  n_turns           int    agent steps taken
  step_limit        int    configured step limit (default 250)
  exit_status       str    Submitted | LimitsExceeded | other
```

**Interpretation:**

A high-quality agent resolves the task early (low `budget_used`) with a high fraction of
productive steps (`productive_ratio` > 0.3). An inefficient agent exhausts the budget with
mostly exploratory reads.

| efficiency_score | interpretation |
|-----------------|----------------|
| > 1.5 | Very efficient — resolves quickly, acts decisively |
| 0.8–1.5 | Good efficiency |
| 0.4–0.8 | Average |
| < 0.4 | Low efficiency — mostly reading or retrying |

---

## 7. CLI Interface

### Entry point

`pyproject.toml` must register the console script:
```toml
[project.scripts]
trajlens = "trajlens.cli:main"
```

### Command signatures

```bash
# Single trajectory file (primary use case)
trajlens path/to/trajectory.traj.json

# Directory of trajectory files (batch mode)
trajlens path/to/trajectories/

# Output format flags
trajlens trajectory.traj.json --format table    # default, rich terminal table
trajlens trajectory.traj.json --format json     # machine-readable JSON
trajlens trajectory.traj.json --format csv      # one-row CSV for aggregation
trajlens trajectory.traj.json --format markdown # markdown table

# Metric tier selection (all computed by default)
trajlens trajectory.traj.json --metrics structural         # M1-M3 only
trajlens trajectory.traj.json --metrics efficiency         # M4 only
trajlens trajectory.traj.json --metrics behavioral         # M5-M6 only
trajlens trajectory.traj.json --metrics shape              # M7 only
trajlens trajectory.traj.json --metrics all                # default

# Batch with CSV export (for Task 2 analysis)
trajlens ./data/ --format csv > results.csv

# Explain what each metric means
trajlens --explain

# Show version
trajlens --version
```

### Argument parsing skeleton

```python
import argparse

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="trajlens",
        description="Trajectory quality analyser for mini-SWE-agent v2",
    )
    parser.add_argument("path", help="Path to .traj.json file or directory of .traj.json files")
    parser.add_argument(
        "--format", choices=["table", "json", "csv", "markdown"], default="table"
    )
    parser.add_argument(
        "--metrics", choices=["structural", "efficiency", "behavioral", "shape", "all"],
        default="all"
    )
    parser.add_argument("--explain", action="store_true", help="Print metric definitions and exit")
    parser.add_argument("--version", action="version", version="trajlens 1.0.0")
    return parser
```

---

## 8. Output Formats

### `--format table` (default, uses `rich`)

Full terminal output with sections. Required message breakdown must always appear first.

```
┌─────────────────────────────────────────────────────────────────┐
│  TrajLens · django__django-11099.traj.json                      │
│  Model: anthropic/claude-opus-4-6  │  Exit: Submitted           │
└─────────────────────────────────────────────────────────────────┘

━━━  Structural  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  System messages    :     1
  User messages      :     1
  Assistant messages :    32
  Tool messages      :    32
  ──────────────────────────
  Total messages     :    66
  Turns taken        :    32  /  250  (12.8% of budget)
  A:T ratio          :  1.00

━━━  Efficiency  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Tool error rate    :  9.4%   (3 / 32 calls failed)
  Max consec. errors :  2      (no spiral detected)

━━━  Behavioral  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Edit churn         :  0.21   (5 total edits → 4 unique files)
  Most edited file   :  django/db/models/fields/__init__.py  (×2)

  Exploration ratio  :  0.61   (balanced)
  Command breakdown  :  19 read  ·  8 write  ·  4 test  ·  1 infra

━━━  Shape  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Budget used        :  12.8%  (32 / 250 steps)
  Productive steps   :  37.5%  (12 / 32 steps write or test)
  Efficiency score   :  2.93   ★ very efficient
```

### `--format json`

```json
{
  "file": "django__django-11099.traj.json",
  "model": "anthropic/claude-opus-4-6",
  "exit_status": "Submitted",
  "structural": {
    "n_system": 1, "n_user": 1, "n_assistant": 32,
    "n_tool": 32, "n_total": 66, "n_turns": 32,
    "ratio_at": 1.0, "budget_pct": 12.8
  },
  "efficiency": {
    "error_rate": 0.094, "n_errors": 3, "n_successes": 29,
    "max_consec_errors": 2, "spiral_detected": false
  },
  "behavioral": {
    "edit_churn": 0.21, "file_edits_total": 5, "unique_files": 4,
    "most_edited_file": "django/db/models/fields/__init__.py", "most_edited_count": 2,
    "explore_ratio": 0.61, "n_read": 19, "n_write": 8, "n_test": 4,
    "n_infra": 1, "n_other": 0, "n_submit": 1
  },
  "shape": {
    "budget_used": 0.128, "productive_ratio": 0.375,
    "efficiency_score": 2.93, "n_turns": 32, "step_limit": 250,
    "exit_status": "Submitted"
  }
}
```

### `--format csv`

Single header row + one data row per trajectory. Print header only for the first file in
batch mode.

```
file,model,exit_status,n_system,n_user,n_assistant,n_tool,n_total,n_turns,ratio_at,budget_pct,error_rate,n_errors,max_consec_errors,spiral_detected,edit_churn,file_edits_total,unique_files,explore_ratio,n_read,n_write,n_test,efficiency_score,budget_used,productive_ratio
```

### Batch mode (directory input)

When a directory is provided:
- Glob `*.traj.json` recursively
- Process each file
- In `--format table`: print each file's output separated by a horizontal rule
- In `--format csv`: one header row + one data row per file (ideal for piping to Excel or pandas)
- In `--format json`: output a JSON array of objects

Print a summary line at the end of batch mode:

```
Processed 23 trajectories · 20 submitted · 2 limits exceeded · 1 format error
```

---

## 9. Error Handling

| Situation | Behaviour |
|-----------|-----------|
| File not found | Print error to stderr, exit code 1 |
| Invalid JSON | Print error to stderr with filename, skip file (batch) or exit 1 (single) |
| Missing `messages` key | Print warning, attempt to treat top-level array as messages |
| No assistant messages | Compute what's possible, print `N/A` for metrics requiring commands |
| No write commands found | `edit_churn = 0.0`, note in output |
| `extra` field absent | Fall through to content-parsing for returncode and command |
| Directory with no .traj.json files | Print warning and exit 0 |

All errors to stderr. stdout is reserved for metric output only (important for CSV piping).

---

## 10. `pyproject.toml`

```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.backends.legacy:build"

[project]
name = "trajlens"
version = "1.0.0"
description = "Trajectory quality analyser for mini-SWE-agent v2 coding agents"
requires-python = ">=3.11"
dependencies = ["rich>=13.0"]

[project.scripts]
trajlens = "trajlens.cli:main"

[project.optional-dependencies]
dev = ["pytest>=8.0", "pytest-cov"]
```

Install with: `pip install -e .`  
Run tests with: `pytest tests/ -v --cov=trajlens`

---

## 11. Tests

Write tests for:

1. **`test_parser.py`**
   - Parse a minimal tool-calling trajectory (include fixture file)
   - Parse a text-based trajectory (role "user" for observations)
   - Handle missing `info` block
   - Handle top-level array format
   - Return correct `n_turns` count

2. **`test_classifier.py`**
   - `sed -i 's/foo/bar/' file.py` → `CommandType.WRITE`
   - `cat << 'EOF' > main.py` → `CommandType.WRITE`
   - `grep -r "import" .` → `CommandType.READ`
   - `pytest tests/` → `CommandType.TEST`
   - `python -m pytest` → `CommandType.TEST`
   - `cd /testbed` → `CommandType.INFRA`
   - `echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT` → `CommandType.SUBMIT`
   - `find . -name "*.py"` → `CommandType.READ`
   - `echo "hello" > output.txt` → `CommandType.WRITE`

3. **`test_metrics.py`**
   - `edit_churn` = 0.0 for a trajectory with no write commands
   - `edit_churn` = 0.5 for 4 writes to 2 files (2 revisits)
   - `error_rate` = 1/4 for trajectory with 1 error in 4 commands
   - `spiral_detected` = True when 5+ consecutive errors
   - `explore_ratio` = 1.0 for all-READ trajectory
   - `efficiency_score` = 0.0 for all-READ trajectory (productive_ratio = 0)

### Fixture file (`tests/fixtures/sample.traj.json`)

Include a minimal but realistic trajectory with:
- 1 system message
- 1 user message  
- 6 assistant messages (2 READ, 2 WRITE to 2 files, 1 TEST, 1 SUBMIT)
- 6 tool messages (5 returncode=0, 1 returncode=1 on first write attempt)
- Exit status: "Submitted"

This gives known ground-truth values:
- `n_total = 14`, `n_turns = 6`, `edit_churn = 0.0` (2 writes, 2 unique files),
  `error_rate = 1/6 ≈ 0.167`, `explore_ratio = 2/5 = 0.4`

---

## 12. README Instructions for the Repo

The README must include these sections:

### Installation
```bash
git clone https://github.com/<user>/trajlens
cd trajlens
pip install -e .
```

### Quick start
```bash
trajlens path/to/trajectory.traj.json
```

### Getting trajectory files
```
1. Go to https://swebench.com
2. Find mini-SWE-agent-v2 on the leaderboard
3. Click any model to see individual task trajectories
4. Download .traj.json files to data/
```

### Metrics table
Include a table with: Metric ID, Name, Formula, Range, Research Reference.

### Example output
Include an ASCII copy of the `--format table` output for the sample trajectory.

---

## 13. Important Implementation Notes

1. **Do not try to detect whether a task was "resolved"** — this information is not in the
   trajectory file itself (it requires running the test suite against the patch). Only
   `exit_status` (Submitted/LimitsExceeded) is available.

2. **The step_limit default is 250.** Always read it from `info.config.agent.step_limit`
   first; fall back to 250 if absent.

3. **The `extra` field is the most reliable source of truth** for both commands and
   returncodes. The content field is a fallback for trajectories that lack `extra`.

4. **Multi-command tool calls:** Some assistant messages invoke multiple bash commands in one
   step (rare but possible). If `extra.actions` is a list with more than one entry, classify
   and count each command independently.

5. **Encoding:** Some trajectory files contain unicode characters or null bytes. Open files
   with `encoding="utf-8", errors="replace"`.

6. **Performance:** Some trajectory directories contain 500+ files. The batch mode should
   process files one at a time without loading all into memory simultaneously.

7. **The tool should exit with code 0 on success, 1 on any error.** This enables use in
   shell scripts: `trajlens data/ --format csv > results.csv || echo "Error"`.