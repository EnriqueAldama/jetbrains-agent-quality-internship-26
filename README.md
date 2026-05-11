# TrajLens

Trajectory quality analyser for mini-SWE-agent v2 coding agents.

## Installation

```bash
git clone https://github.com/EnriqueAldama/jetbrains-agent-quality-internship-26.git
cd jetbrains-agent-quality-internship-26
pip install -e .
```

## Quick start

```bash
trajlens path/to/trajectory.traj.json
```

## Getting trajectory files

1. Go to https://swebench.com
2. Find mini-SWE-agent-v2 on the leaderboard
3. Click any model to see individual task trajectories
4. Download .traj.json files to data/

## Metrics table

| Metric ID | Name | Formula | Range | Research Reference |
| --- | --- | --- | --- | --- |
| M1-M3 | Structural Metrics | Message counts, A:T ratio, budget percent | Counts, ratio, percent | TRAJEVAL, SlopCodeBench |
| M4 | Tool Error Rate | errors / tool_calls | 0.0-1.0 | Wink; Beyond Final Code |
| M5 | Agentic Edit Churn | (edits - unique_files) / edits | 0.0-1.0 | SlopCodeBench; TRAJEVAL |
| M6 | Exploration Ratio | reads / (reads + writes + tests) | 0.0-1.0 | TRAJEVAL |
| M7 | Step Budget Efficiency | productive_ratio / budget_used | 0.0+ | AgentDiet; Wink |

## Example output

```
TrajLens | django__django-11099.traj.json
Model: anthropic/claude-opus-4-6 | Exit: Submitted

Structural
----------
Message Breakdown
-----------------
System messages  : 1
User messages    : 1
Assistant msgs   : 32
Tool messages    : 32
Total messages   : 66
Turns taken      : 32 / 250 (12.8% of budget)
A:T ratio        : 1.00 (balanced)

Efficiency
----------
Tool error rate    : 9.4% (3 / 32 calls failed)
Max consec. errors : 2 (no spiral detected)

Behavioral
----------
Edit churn       : 0.21 (5 total edits -> 4 unique files)
Most edited file : django/db/models/fields/__init__.py (x2)
Exploration ratio: 0.61 (balanced)
Command breakdown: 19 read | 8 write | 4 test | 1 infra

Shape
-----
Budget used       : 12.8% (32 / 250 steps)
Productive steps  : 37.5% (12 / 32 steps write or test)
Efficiency score  : 2.93 (very efficient)
```
