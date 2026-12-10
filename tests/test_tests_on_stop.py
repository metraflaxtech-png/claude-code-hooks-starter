import json


def stop(active=False, cwd=None):
    e = {"hook_event_name": "Stop", "stop_hook_active": active}
    if cwd:
        e["cwd"] = str(cwd)
    return e


def pytest_project(root, body):
    (root / "tests").mkdir()
    (root / "tests" / "test_sample.py").write_text(body)


def test_failing_tests_block_stop(hook, tmp_path):
    pytest_project(tmp_path, "def test_div():\n    assert 6 / 3 == 3\n")
    p = hook("tests_on_stop.py", stop(), tmp_path)
    assert p.returncode == 0
    out = json.loads(p.stdout)
    assert out["decision"] == "block"
    assert "Tests are failing (pytest" in out["reason"]
    assert "test_div" in out["reason"]


def test_passing_tests_allow_stop(hook, tmp_path):
    pytest_project(tmp_path, "def test_ok():\n    assert True\n")
    p = hook("tests_on_stop.py", stop(), tmp_path)
    assert p.returncode == 0 and p.stdout == ""


def test_stop_hook_active_never_blocks_again(hook, tmp_path):
    pytest_project(tmp_path, "def test_bad():\n    assert False\n")
    p = hook("tests_on_stop.py", stop(active=True), tmp_path)
    assert p.returncode == 0 and p.stdout == ""


def test_no_test_runner_does_nothing(hook, tmp_path):
    (tmp_path / "README.md").write_text("hi")
    p = hook("tests_on_stop.py", stop(), tmp_path)
    assert p.returncode == 0 and p.stdout == ""


def test_pytest_no_tests_collected_does_not_block(hook, tmp_path):
    (tmp_path / "pytest.ini").write_text("[pytest]\n")
    p = hook("tests_on_stop.py", stop(), tmp_path)
    assert p.returncode == 0 and p.stdout == ""


def test_custom_test_command(hook, tmp_path):
    import sys
    d = tmp_path / ".claude" / "hooks"
    d.mkdir(parents=True)
    (d / "hooks-starter.json").write_text(json.dumps({
        "test_command": [sys.executable, "-c", "import sys; print('custom failure'); sys.exit(3)"]}))
    out = json.loads(hook("tests_on_stop.py", stop(), tmp_path).stdout)
    assert out["decision"] == "block"
    assert "(custom, exit code 3" in out["reason"]
    assert "custom failure" in out["reason"]


def test_timeout_blocks_with_message(hook, tmp_path):
    import sys
    d = tmp_path / ".claude" / "hooks"
    d.mkdir(parents=True)
    (d / "hooks-starter.json").write_text(json.dumps({
        "test_command": [sys.executable, "-c", "import time; time.sleep(30)"],
        "test_timeout_seconds": 1}))
    out = json.loads(hook("tests_on_stop.py", stop(), tmp_path).stdout)
    assert "did not finish within 1 seconds" in out["reason"]
