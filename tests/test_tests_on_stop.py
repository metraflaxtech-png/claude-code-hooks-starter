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


def _init_git_repo(repo):
    import subprocess
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True, capture_output=True)


def _commit_all(repo, msg="init"):
    import subprocess
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", msg], cwd=repo, check=True, capture_output=True)


def _temp_env(tmp_path):
    t = tmp_path / "sys_tmp"
    t.mkdir(exist_ok=True)
    return {"TMPDIR": str(t), "TEMP": str(t), "TMP": str(t)}, t


def _configure_counter_command(repo, counter_file, exit_code=0, message="ran"):
    import sys
    d = repo / ".claude" / "hooks"
    d.mkdir(parents=True, exist_ok=True)
    script = (
        "import pathlib, sys; "
        f"p = pathlib.Path({str(counter_file)!r}); "
        "p.write_text(str(int(p.read_text()) + 1 if p.exists() else 1)); "
        f"print({message!r}); sys.exit({exit_code})"
    )
    (d / "hooks-starter.json").write_text(json.dumps({
        "test_command": [sys.executable, "-c", script],
    }))


def test_git_repo_skips_rerun_when_unchanged_and_caches_outside_repo(hook, tmp_path):
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    (repo / "app.py").write_text("x = 1\n")
    _commit_all(repo)

    counter = tmp_path / "count.txt"
    _configure_counter_command(repo, counter, exit_code=0)
    _commit_all(repo, "add hook config")

    env_extra, sys_tmp = _temp_env(tmp_path)
    before_entries = set(p.name for p in repo.iterdir())

    p1 = hook("tests_on_stop.py", stop(), repo, env_extra=env_extra)
    assert p1.returncode == 0 and p1.stdout == ""
    assert counter.read_text() == "1"

    p2 = hook("tests_on_stop.py", stop(), repo, env_extra=env_extra)
    assert p2.returncode == 0 and p2.stdout == ""
    assert counter.read_text() == "1"

    # Cache file lives in system temp dir, never inside the repo.
    assert set(p.name for p in repo.iterdir()) == before_entries
    assert any(p.name.startswith("claude-code-hooks-starter-stop-") for p in sys_tmp.iterdir())

    # Modifying a tracked file invalidates fingerprint and re-runs tests.
    (repo / "app.py").write_text("x = 2\n")
    p3 = hook("tests_on_stop.py", stop(), repo, env_extra=env_extra)
    assert p3.returncode == 0 and p3.stdout == ""
    assert counter.read_text() == "2"

    # Editing an already-modified file again still changes content hash.
    (repo / "app.py").write_text("x = 3\n")
    p4 = hook("tests_on_stop.py", stop(), repo, env_extra=env_extra)
    assert p4.returncode == 0 and p4.stdout == ""
    assert counter.read_text() == "3"


def test_git_repo_failed_run_blocks_with_saved_output_until_changed(hook, tmp_path):
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    (repo / "app.py").write_text("bad = True\n")
    counter = tmp_path / "count.txt"
    _configure_counter_command(repo, counter, exit_code=2, message="boom failed")
    _commit_all(repo)

    env_extra, _ = _temp_env(tmp_path)

    p1 = hook("tests_on_stop.py", stop(), repo, env_extra=env_extra)
    out1 = json.loads(p1.stdout)
    assert out1["decision"] == "block"
    assert "boom failed" in out1["reason"]
    assert counter.read_text() == "1"

    # Unchanged: does not re-run, keeps blocking with saved output.
    p2 = hook("tests_on_stop.py", stop(), repo, env_extra=env_extra)
    out2 = json.loads(p2.stdout)
    assert out2 == out1
    assert counter.read_text() == "1"

    # stop_hook_active=True still never blocks again.
    p3 = hook("tests_on_stop.py", stop(active=True), repo, env_extra=env_extra)
    assert p3.returncode == 0 and p3.stdout == ""
    assert counter.read_text() == "1"

    # Fixing the repo invalidates the fingerprint and re-runs.
    _configure_counter_command(repo, counter, exit_code=0, message="fixed")
    p4 = hook("tests_on_stop.py", stop(), repo, env_extra=env_extra)
    assert p4.returncode == 0 and p4.stdout == ""
    assert counter.read_text() == "2"


def test_non_git_repo_always_reruns_tests(hook, tmp_path):
    project = tmp_path / "nongit"
    project.mkdir()
    counter = tmp_path / "count.txt"
    _configure_counter_command(project, counter, exit_code=0)
    env_extra, _ = _temp_env(tmp_path)

    p1 = hook("tests_on_stop.py", stop(), project, env_extra=env_extra)
    p2 = hook("tests_on_stop.py", stop(), project, env_extra=env_extra)
    assert p1.returncode == 0 and p1.stdout == ""
    assert p2.returncode == 0 and p2.stdout == ""
    assert counter.read_text() == "2"


def test_git_repo_untracked_file_and_commit_invalidate_cache(hook, tmp_path):
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    counter = tmp_path / "count.txt"
    _configure_counter_command(repo, counter, exit_code=0)
    _commit_all(repo)
    env_extra, _ = _temp_env(tmp_path)

    assert hook("tests_on_stop.py", stop(), repo, env_extra=env_extra).stdout == ""
    assert counter.read_text() == "1"

    # New untracked file invalidates fingerprint.
    (repo / "new_file.py").write_text("a = 1\n")
    assert hook("tests_on_stop.py", stop(), repo, env_extra=env_extra).stdout == ""
    assert counter.read_text() == "2"

    # Committing returns to clean status, but HEAD changed so it invalidates cache.
    _commit_all(repo, "add new_file")
    assert hook("tests_on_stop.py", stop(), repo, env_extra=env_extra).stdout == ""
    assert counter.read_text() == "3"

    # Now clean & unchanged again: skips.
    assert hook("tests_on_stop.py", stop(), repo, env_extra=env_extra).stdout == ""
    assert counter.read_text() == "3"
