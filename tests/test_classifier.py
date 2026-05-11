from trajlens.classifier import CommandType, classify_command


def test_classify_write_sed():
    assert classify_command("sed -i 's/foo/bar/' file.py") == CommandType.WRITE


def test_classify_write_heredoc():
    assert classify_command("cat << 'EOF' > main.py") == CommandType.WRITE


def test_classify_read_grep():
    assert classify_command("grep -r \"import\" .") == CommandType.READ


def test_classify_test_pytest():
    assert classify_command("pytest tests/") == CommandType.TEST


def test_classify_test_python_pytest():
    assert classify_command("python -m pytest") == CommandType.TEST


def test_classify_infra_cd():
    assert classify_command("cd /testbed") == CommandType.INFRA


def test_classify_submit():
    assert (
        classify_command("echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT")
        == CommandType.SUBMIT
    )


def test_classify_read_find():
    assert classify_command("find . -name \"*.py\"") == CommandType.READ


def test_classify_write_redirect():
    assert classify_command("echo \"hello\" > output.txt") == CommandType.WRITE
