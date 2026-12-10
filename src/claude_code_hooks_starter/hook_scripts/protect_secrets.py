#!/usr/bin/env python3
"""PreToolUse hook: stop Claude Code from editing secret files (.env, private keys, credentials).

Reads the hook event JSON on stdin. If the file a Write/Edit/MultiEdit/NotebookEdit call is
about to change looks like a secret file, it prints a deny decision. Otherwise it exits 0
and changes nothing. Any internal error also exits 0, so a broken hook never blocks work.

Only Python's standard library is used (Python 3.9+).
"""
import fnmatch
import json
import os
import sys

# File names (lower-cased) that hold secrets. Templates such as .env.example are allowed.
SECRET_NAMES = [
    ".env", ".env.*",
    "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519",
    ".netrc", "_netrc", ".pgpass", ".npmrc", ".pypirc", ".git-credentials", ".dockercfg",
    "credentials", "credentials.json", "service-account*.json", "serviceaccount*.json",
    "secrets.json", "secrets.yaml", "secrets.yml", "secrets.toml",
]
SECRET_SUFFIXES = [".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".ppk", ".kdbx", ".gpg"]
ALLOWED_NAMES = [".env.example", ".env.sample", ".env.template", ".env.defaults", ".env.dist", "*.pub"]
SECRET_DIRS = [".ssh", ".gnupg", ".aws", ".kube"]


def _config(project_dir):
    """Optional .claude/hooks/hooks-starter.json: extra_secret_patterns, allow_patterns."""
    path = os.path.join(project_dir, ".claude", "hooks", "hooks-starter.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def target_paths(tool_input):
    paths = []
    for key in ("file_path", "notebook_path"):
        value = tool_input.get(key)
        if isinstance(value, str) and value:
            paths.append(value)
    edits = tool_input.get("edits")
    if isinstance(edits, list):
        for edit in edits:
            if isinstance(edit, dict) and isinstance(edit.get("file_path"), str):
                paths.append(edit["file_path"])
    return paths


def secret_reason(path, project_dir="", extra=(), allow=()):
    """Return why `path` is a secret file, or None."""
    norm = path.replace("\\", "/")
    parts = [p for p in norm.split("/") if p]
    if not parts:
        return None
    name = parts[-1].lower()
    dirs = [p.lower() for p in parts[:-1]]
    if any(fnmatch.fnmatchcase(name, pat.lower()) for pat in list(ALLOWED_NAMES) + list(allow)):
        return None
    for pat in extra:
        if fnmatch.fnmatchcase(name, str(pat).lower()):
            return "matches extra_secret_patterns entry %r" % pat
    if name.endswith(".pub"):
        return None
    for pat in SECRET_NAMES:
        if fnmatch.fnmatchcase(name, pat):
            return "file name matches %r" % pat
    for suffix in SECRET_SUFFIXES:
        if name.endswith(suffix):
            return "file extension %s" % suffix
    for d in SECRET_DIRS:
        if d in dirs:
            return "inside a %s directory" % d
    return None


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(event, dict) or event.get("hook_event_name", "PreToolUse") != "PreToolUse":
        return 0
    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        return 0
    project_dir = os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or os.getcwd()
    cfg = _config(project_dir)
    extra = cfg.get("extra_secret_patterns") or []
    allow = cfg.get("allow_patterns") or []
    for path in target_paths(tool_input):
        reason = secret_reason(path, project_dir, extra if isinstance(extra, list) else [],
                               allow if isinstance(allow, list) else [])
        if reason:
            shown = path if len(path) < 200 else path[:200] + "..."
            json.dump({"hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": (
                    "Blocked by protect_secrets hook: %s looks like a secret file (%s). "
                    "Do not edit it. If a value has to change, ask the user to edit it themselves."
                    % (shown, reason)),
            }}, sys.stdout)
            return 0
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # never break the session because of the hook itself
        sys.exit(0)
