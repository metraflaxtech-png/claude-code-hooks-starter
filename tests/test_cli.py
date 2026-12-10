import json
import os

from claude_code_hooks_starter.cli import main


def settings(root):
    return json.loads((root / ".claude" / "settings.json").read_text())


def test_init_installs_scripts_and_settings(tmp_path, capsys):
    assert main(["init", "--dir", str(tmp_path)]) == 0
    for s in ("protect_secrets.py", "auto_format.py", "tests_on_stop.py"):
        assert (tmp_path / ".claude" / "hooks" / s).exists()
    hooks = settings(tmp_path)["hooks"]
    assert set(hooks) == {"PreToolUse", "PostToolUse", "Stop"}
    assert hooks["PreToolUse"][0]["matcher"] == "Edit|Write|MultiEdit|NotebookEdit"
    cmd = hooks["Stop"][0]["hooks"][0]["command"]
    assert cmd.endswith('"${CLAUDE_PROJECT_DIR}/.claude/hooks/tests_on_stop.py"')


def test_init_is_idempotent(tmp_path):
    main(["init", "--dir", str(tmp_path)])
    first = (tmp_path / ".claude" / "settings.json").read_text()
    main(["init", "--dir", str(tmp_path)])
    assert (tmp_path / ".claude" / "settings.json").read_text() == first


def test_init_keeps_existing_settings_and_hooks(tmp_path):
    d = tmp_path / ".claude"
    d.mkdir()
    existing = {"permissions": {"allow": ["Bash(npm test)"]},
                "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [
                    {"type": "command", "command": "./my-hook.sh"}]}]}}
    (d / "settings.json").write_text(json.dumps(existing))
    main(["init", "--dir", str(tmp_path), "--hooks", "protect-secrets"])
    s = settings(tmp_path)
    assert s["permissions"] == existing["permissions"]
    assert s["hooks"]["PreToolUse"][0] == existing["hooks"]["PreToolUse"][0]
    assert len(s["hooks"]["PreToolUse"]) == 2
    assert "PostToolUse" not in s["hooks"]


def test_invalid_settings_json_is_not_overwritten(tmp_path, capsys):
    d = tmp_path / ".claude"
    d.mkdir()
    (d / "settings.json").write_text("{ broken")
    assert main(["init", "--dir", str(tmp_path)]) == 2
    assert (d / "settings.json").read_text() == "{ broken"
    assert not (d / "hooks").exists()
    assert "not valid JSON" in capsys.readouterr().err


def test_dry_run_writes_nothing(tmp_path, capsys):
    assert main(["init", "--dir", str(tmp_path), "--dry-run"]) == 0
    assert not (tmp_path / ".claude").exists()
    assert "would be" in capsys.readouterr().out


def test_python_override(tmp_path):
    main(["init", "--dir", str(tmp_path), "--python", "py"])
    assert settings(tmp_path)["hooks"]["Stop"][0]["hooks"][0]["command"].startswith("py ")


def test_uninstall_removes_only_our_entries(tmp_path):
    d = tmp_path / ".claude"
    d.mkdir()
    (d / "settings.json").write_text(json.dumps({"hooks": {"Stop": [{"hooks": [
        {"type": "command", "command": "./mine.sh"}]}]}}))
    main(["init", "--dir", str(tmp_path)])
    assert main(["uninstall", "--dir", str(tmp_path)]) == 0
    s = settings(tmp_path)
    assert s["hooks"]["Stop"] == [{"hooks": [{"type": "command", "command": "./mine.sh"}]}]
    assert not (d / "hooks" / "tests_on_stop.py").exists()


def test_unknown_hook_rejected(tmp_path):
    try:
        main(["init", "--dir", str(tmp_path), "--hooks", "nope"])
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError("expected argparse error")


def test_list_and_show(capsys):
    assert main(["list"]) == 0
    assert "protect-secrets" in capsys.readouterr().out
    assert main(["show", "--hooks", "auto-format", "--python", "python3"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert list(data["hooks"]) == ["PostToolUse"]
