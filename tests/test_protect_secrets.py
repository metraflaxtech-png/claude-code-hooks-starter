import json

import pytest


def pre(path, tool="Edit", key="file_path"):
    return {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {key: path}}


BLOCKED = [".env", ".env.production", "config/.env.local", "/home/me/app/.env",
           "C:\\Users\\me\\app\\.env", "certs/server.pem", "keys/deploy.key", "id_rsa",
           "~/.ssh/config", ".aws/credentials", "gcp/service-account-prod.json",
           "secrets.yaml", ".npmrc"]
ALLOWED = ["src/app.py", ".env.example", ".env.sample", "docs/environment.md", "id_rsa.pub",
           "keys/deploy.key.pub", "README.md", "keyboard.py"]


@pytest.mark.parametrize("path", BLOCKED)
def test_blocks_secret_files(hook, tmp_path, path):
    p = hook("protect_secrets.py", pre(path), tmp_path)
    assert p.returncode == 0
    out = json.loads(p.stdout)
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert out["hookSpecificOutput"]["hookEventName"] == "PreToolUse"
    assert "protect_secrets" in out["hookSpecificOutput"]["permissionDecisionReason"]


@pytest.mark.parametrize("path", ALLOWED)
def test_allows_normal_files(hook, tmp_path, path):
    p = hook("protect_secrets.py", pre(path), tmp_path)
    assert p.returncode == 0
    assert p.stdout == ""


def test_notebook_path(hook, tmp_path):
    p = hook("protect_secrets.py", pre("n/.env", tool="NotebookEdit", key="notebook_path"), tmp_path)
    assert "deny" in p.stdout


def test_config_extra_and_allow_patterns(hook, tmp_path):
    d = tmp_path / ".claude" / "hooks"
    d.mkdir(parents=True)
    (d / "hooks-starter.json").write_text(json.dumps({
        "extra_secret_patterns": ["*.tfvars"], "allow_patterns": [".npmrc"]}))
    assert "deny" in hook("protect_secrets.py", pre("prod.tfvars"), tmp_path).stdout
    assert hook("protect_secrets.py", pre(".npmrc"), tmp_path).stdout == ""


def test_bad_input_never_blocks(hook, tmp_path):
    import subprocess, sys, os
    from conftest import HOOKS_DIR
    p = subprocess.run([sys.executable, os.path.join(HOOKS_DIR, "protect_secrets.py")],
                       input="not json", capture_output=True, text=True, cwd=tmp_path)
    assert p.returncode == 0 and p.stdout == ""
