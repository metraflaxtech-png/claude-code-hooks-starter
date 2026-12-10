"""The hooks this project ships, and how they are wired into Claude Code settings."""

HOOKS = {
    "protect-secrets": {
        "script": "protect_secrets.py",
        "event": "PreToolUse",
        "matcher": "Edit|Write|MultiEdit|NotebookEdit",
        "timeout": 10,
        "summary": "Deny Write/Edit calls that target secret files (.env, private keys, credentials)",
    },
    "auto-format": {
        "script": "auto_format.py",
        "event": "PostToolUse",
        "matcher": "Edit|Write|MultiEdit",
        "timeout": 60,
        "summary": "Format the edited file with ruff, black, prettier, gofmt, rustfmt, or terraform fmt",
    },
    "tests-on-stop": {
        "script": "tests_on_stop.py",
        "event": "Stop",
        "matcher": None,
        "timeout": 300,
        "summary": "Run the project's tests when Claude finishes; send failures back so it keeps fixing",
    },
}

PYTHON_PLACEHOLDER = "{python}"


def hook_command(name, python=PYTHON_PLACEHOLDER):
    return '%s "${CLAUDE_PROJECT_DIR}/.claude/hooks/%s"' % (python, HOOKS[name]["script"])


def hook_entry(name, python=PYTHON_PLACEHOLDER):
    spec = HOOKS[name]
    group = {"hooks": [{"type": "command", "command": hook_command(name, python),
                        "timeout": spec["timeout"]}]}
    if spec["matcher"]:
        group = {"matcher": spec["matcher"], "hooks": group["hooks"]}
    return group
