from trajlens.metrics.behavioral import AgenticEditChurn, ExplorationRatio
from trajlens.metrics.efficiency import ToolErrorRate
from trajlens.metrics.shape import StepBudgetEfficiency
from trajlens.parser import ParsedMessage, TrajectoryData


def _make_traj(commands=None, returncodes=None):
    commands = commands or []
    returncodes = returncodes or []

    messages = [
        ParsedMessage(role="assistant", raw_content="", command=cmd) for cmd in commands
    ]
    messages.extend(
        ParsedMessage(role="tool", raw_content="", returncode=rc) for rc in returncodes
    )
    return TrajectoryData(file_path="test", messages=messages)


def test_edit_churn_no_writes():
    traj = _make_traj(commands=["ls", "grep -r foo ."])
    result = AgenticEditChurn().compute(traj)
    assert result["edit_churn"] == 0.0
    assert result["file_edits_total"] == 0


def test_edit_churn_half():
    commands = [
        "cat << 'EOF' > a.py",
        "cat << 'EOF' > b.py",
        "cat << 'EOF' > a.py",
        "cat << 'EOF' > b.py",
    ]
    traj = _make_traj(commands=commands)
    result = AgenticEditChurn().compute(traj)
    assert result["edit_churn"] == 0.5
    assert result["file_edits_total"] == 4
    assert result["unique_files"] == 2


def test_error_rate_one_in_four():
    traj = _make_traj(returncodes=[0, 0, 1, 0])
    result = ToolErrorRate().compute(traj)
    assert result["error_rate"] == 0.25
    assert result["n_errors"] == 1


def test_spiral_detected():
    traj = _make_traj(returncodes=[1, 1, 1, 1, 1])
    result = ToolErrorRate().compute(traj)
    assert result["spiral_detected"] is True


def test_explore_ratio_all_read():
    traj = _make_traj(commands=["ls", "find . -name \"*.py\""])
    result = ExplorationRatio().compute(traj)
    assert result["explore_ratio"] == 1.0


def test_efficiency_score_all_read():
    traj = _make_traj(commands=["ls", "cat README.md"])
    result = StepBudgetEfficiency().compute(traj)
    assert result["efficiency_score"] == 0.0
