#!/usr/bin/env python3
"""PostToolUse hook: format a file right after Claude Code writes or edits it.

Supported formatters (the first one found is used):
  .py .pyi                 ruff format, then black
  .js .jsx .ts .tsx ...    prettier (only if the project has a prettier config or dependency)
  .go                      gofmt
  .rs                      rustfmt
  .tf .tfvars              terraform fmt

Formatters are looked up in the project's .venv/venv, then node_modules/.bin, then PATH.
Commands are argument lists, never a shell string. The hook never blocks: it exits 0 even
when a formatter is missing or fails. Only Python's standard library is used (Python 3.9+).
"""
import json
import os
import shutil
import subprocess
import sys

PY = [".py", ".pyi"]
PRETTIER = [".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts", ".json", ".jsonc",
            ".css", ".scss", ".less", ".html", ".vue", ".svelte", ".md", ".mdx", ".yaml", ".yml"]
PRETTIER_MARKERS = [
    ".prettierrc", ".prettierrc.json", ".prettierrc.yml", ".prettierrc.yaml", ".prettierrc.js",
    ".prettierrc.cjs", ".prettierrc.mjs", ".prettierrc.toml", "prettier.config.js",
    "prettier.config.cjs", "prettier.config.mjs",
]
MAX_BYTES = 2_000_000


def _config(project_dir):
    path = os.path.join(project_dir, ".claude", "hooks", "hooks-starter.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def find_tool(name, project_dir):
    for rel in (os.path.join(".venv", "bin"), os.path.join("venv", "bin"),
                os.path.join(".venv", "Scripts"), os.path.join("venv", "Scripts"),
                os.path.join("node_modules", ".bin")):
        for ext in ("", ".exe", ".cmd"):
            cand = os.path.join(project_dir, rel, name + ext)
            if os.path.isfile(cand):
                return cand
    return shutil.which(name)


def has_prettier_config(project_dir):
    """True if the project or one of its parent directories configures prettier."""
    d = os.path.abspath(project_dir)
    while True:
        if any(os.path.exists(os.path.join(d, m)) for m in PRETTIER_MARKERS):
            return True
        pkg = os.path.join(d, "package.json")
        try:
            with open(pkg, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and "prettier" in data:
                return True
        except (OSError, ValueError):
            pass
        if os.path.isdir(os.path.join(d, "node_modules", "prettier")):
            return True
        parent = os.path.dirname(d)
        if parent == d or os.path.isdir(os.path.join(d, ".git")):
            return False
        d = parent


def choose_formatter(path, project_dir, disabled=()):
    ext = os.path.splitext(path)[1].lower()
    candidates = []
    if ext in PY:
        candidates = [("ruff", ["format", "--quiet"]), ("black", ["--quiet"])]
    elif ext in PRETTIER:
        if has_prettier_config(project_dir):
            candidates = [("prettier", ["--write", "--log-level", "warn"])]
    elif ext == ".go":
        candidates = [("gofmt", ["-w"])]
    elif ext == ".rs":
        candidates = [("rustfmt", [])]
    elif ext in (".tf", ".tfvars"):
        candidates = [("terraform", ["fmt"])]
    for name, args in candidates:
        if name in disabled:
            continue
        tool = find_tool(name, project_dir)
        if tool:
            return name, [tool] + args + [path]
    return None, None


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(event, dict) or event.get("hook_event_name", "PostToolUse") != "PostToolUse":
        return 0
    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        return 0
    path = tool_input.get("file_path") or tool_input.get("notebook_path")
    if not isinstance(path, str) or not path:
        return 0
    project_dir = os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or os.getcwd()
    if not os.path.isabs(path):
        path = os.path.join(event.get("cwd") or project_dir, path)
    if not os.path.isfile(path) or os.path.getsize(path) > MAX_BYTES:
        return 0
    disabled = _config(project_dir).get("disable_formatters") or []
    name, cmd = choose_formatter(path, project_dir, disabled if isinstance(disabled, list) else [])
    if not cmd:
        return 0
    env = dict(os.environ, NO_COLOR="1")
    try:
        proc = subprocess.run(cmd, cwd=project_dir, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print("auto_format: %s could not run: %s" % (name, exc), file=sys.stderr)
        return 0
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout).decode("utf-8", "replace").strip()
        print("auto_format: %s exited %d on %s\n%s" % (name, proc.returncode, path, msg[:2000]),
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)
