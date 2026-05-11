import json
from pathlib import Path

from trajlens.parser import load_trajectory


FIXTURE = Path(__file__).parent / "fixtures" / "sample.traj.json"


def test_parse_tool_calling_fixture():
    traj = load_trajectory(str(FIXTURE))
    assert traj.exit_status == "Submitted"
    assert traj.turns == 6
    assert len(traj.tool_messages) == 6
    assert traj.model_name == "anthropic/claude-opus-4-6"


def test_parse_text_based_format(tmp_path):
    payload = {
        "messages": [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "task"},
            {
                "role": "assistant",
                "content": "```mswea_bash_command\nls\n```",
            },
            {
                "role": "user",
                "content": "<returncode>0</returncode>\n<output>\nok\n</output>",
                "extra": {"returncode": 0},
            },
        ]
    }
    path = tmp_path / "text.traj.json"
    path.write_text(json.dumps(payload))

    traj = load_trajectory(str(path))
    assert traj.turns == 1
    assert len(traj.tool_messages) == 1
    assert len([m for m in traj.user_messages if m.returncode is None]) == 1


def test_missing_info_block(tmp_path):
    payload = {
        "messages": [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "task"},
        ]
    }
    path = tmp_path / "missing_info.traj.json"
    path.write_text(json.dumps(payload))

    traj = load_trajectory(str(path))
    assert traj.exit_status == "Unknown"
    assert traj.step_limit == 250


def test_top_level_array(tmp_path):
    payload = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "task"},
    ]
    path = tmp_path / "array.traj.json"
    path.write_text(json.dumps(payload))

    traj = load_trajectory(str(path))
    assert len(traj.messages) == 2
