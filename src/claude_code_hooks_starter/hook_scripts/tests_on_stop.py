#!/usr/bin/env python3
"""Stop hook: run the project's tests before Claude Code finishes its turn.

If the tests fail, the hook prints {"decision": "block", "reason": ...} so Claude keeps
working and sees the failure output. If they pass, or no test runner is detected, it exits 0.

Loop safety: when the input has "stop_hook_active": true, Claude is already continuing
because of a stop hook, so this hook does not block again.

Test commands are fixed per runner (argument lists, never a shell string):
  pytest      <project python> -m pytest -q -x --color=no
  go test     go test ./...
  cargo test  cargo test --quiet
  npm test    npm test   (only if package.json has a "test" script)

pytest runs with the first interpreter that can import it: the project's .venv/venv, the
interpreter running this hook, then python3/python on PATH. If none can, pytest is skipped.
Override the command in .claude/hooks/hooks-starter.json: {"test_command": ["make", "test"]}.
Only Python's standard library is used (Python 3.9+).
"""
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile

MAX_OUTPUT = 6000
DEFAULT_TIMEOUT = 240
MAX_HASH_FILE_BYTES = 16 * 1024 * 1024


def _config(project_dir):
    path = os.path.join(project_dir, ".claude", "hooks", "hooks-starter.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def python_candidates(project_dir):
    """Interpreters to try for pytest, in order: the project's .venv/venv, the interpreter
    running this hook, then python3/python on PATH."""
    cands = []
    for rel in (os.path.join(".venv", "bin", "python"), os.path.join("venv", "bin", "python"),
                os.path.join(".venv", "Scripts", "python.exe"),
                os.path.join("venv", "Scripts", "python.exe")):
        cand = os.path.join(project_dir, rel)
        if os.path.isfile(cand):
            cands.append(cand)
    if os.environ.get("VIRTUAL_ENV"):
        for rel in (os.path.join("bin", "python"), os.path.join("Scripts", "python.exe")):
            cand = os.path.join(os.environ["VIRTUAL_ENV"], rel)
            if os.path.isfile(cand):
                cands.append(cand)
    cands.append(sys.executable)
    for name in ("python3", "python"):
        found = shutil.which(name)
        if found:
            cands.append(found)
    seen, out = set(), []
    for c in cands:
        key = os.path.realpath(c)
        if key not in seen:
            seen.add(key)
            out.append(c)
    return out


def pytest_python(project_dir):
    """The first candidate that can import pytest, or None."""
    for cand in python_candidates(project_dir):
        try:
            proc = subprocess.run([cand, "-c", "import pytest"], stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if proc.returncode == 0:
            return cand
    return None


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def _python_uses_pytest(project_dir):
    if any(os.path.exists(os.path.join(project_dir, f)) for f in ("pytest.ini", "conftest.py")):
        return True
    if "[tool.pytest" in _read(os.path.join(project_dir, "pyproject.toml")):
        return True
    if "pytest" in _read(os.path.join(project_dir, "setup.cfg")) + _read(os.path.join(project_dir, "tox.ini")):
        return True
    tests = os.path.join(project_dir, "tests")
    if os.path.isdir(tests):
        for _root, _dirs, files in os.walk(tests):
            if any((f.startswith("test_") and f.endswith(".py")) or f.endswith("_test.py") for f in files):
                return True
    return False


def detect_command(project_dir, cfg):
    override = cfg.get("test_command")
    if isinstance(override, list) and override and all(isinstance(a, str) for a in override):
        return "custom", list(override)
    py = pytest_python(project_dir) if _python_uses_pytest(project_dir) else None
    if py:
        return "pytest", [py, "-m", "pytest", "-q", "-x", "--color=no",
                          "-p", "no:cacheprovider"]
    if os.path.exists(os.path.join(project_dir, "go.mod")) and shutil.which("go"):
        return "go test", ["go", "test", "./..."]
    if os.path.exists(os.path.join(project_dir, "Cargo.toml")) and shutil.which("cargo"):
        return "cargo test", ["cargo", "test", "--quiet"]
    pkg = os.path.join(project_dir, "package.json")
    if os.path.exists(pkg):
        try:
            scripts = json.loads(_read(pkg)).get("scripts") or {}
        except (ValueError, AttributeError):
            scripts = {}
        npm = shutil.which("npm")
        if isinstance(scripts, dict) and scripts.get("test") and npm:
            return "npm test", [npm, "test"]
    return None, None


def tail(text, limit=MAX_OUTPUT):
    text = text.strip()
    if len(text) <= limit:
        return text
    return "... (earlier output trimmed)\n" + text[-limit:]


def run(cmd, project_dir, timeout):
    env = dict(os.environ, CI="true", NO_COLOR="1", PYTHONDONTWRITEBYTECODE="1")
    kwargs = {}
    if os.name != "nt":
        kwargs["start_new_session"] = True
    proc = subprocess.Popen(cmd, cwd=project_dir, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **kwargs)
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        if os.name != "nt":
            try:
                import signal
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                proc.kill()
        else:
            proc.kill()
        out, _ = proc.communicate()
        return None, out.decode("utf-8", "replace")
    return proc.returncode, out.decode("utf-8", "replace")


def block(reason):
    json.dump({"decision": "block", "reason": reason}, sys.stdout)


def _git_output(args, cwd, timeout=15):
    try:
        proc = subprocess.run(args, cwd=cwd, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout


def _hash_path(hasher, path):
    try:
        st = os.lstat(path)
    except OSError:
        hasher.update(b"missing")
        return
    hasher.update(("%d:%d:" % (st.st_mode, st.st_size)).encode("ascii"))
    if stat.S_ISLNK(st.st_mode):
        try:
            hasher.update(b"link:" + os.fsencode(os.readlink(path)))
        except OSError:
            hasher.update(b"link:err")
    elif stat.S_ISREG(st.st_mode):
        if st.st_size <= MAX_HASH_FILE_BYTES:
            try:
                with open(path, "rb") as f:
                    while True:
                        chunk = f.read(65536)
                        if not chunk:
                            break
                        hasher.update(chunk)
                return
            except OSError:
                pass
        hasher.update(b"mtime:" + str(st.st_mtime_ns).encode("ascii"))
    else:
        hasher.update(b"mtime:" + str(st.st_mtime_ns).encode("ascii"))


def project_fingerprint(project_dir):
    """Return a cheap fingerprint for a git repo, or None if not a git repo."""
    git = shutil.which("git")
    if not git:
        return None
    top_raw = _git_output([git, "-C", project_dir, "rev-parse", "--show-toplevel"], project_dir)
    if top_raw is None:
        return None
    toplevel = os.fsdecode(top_raw).rstrip("\r\n")
    status_raw = _git_output([git, "-C", toplevel, "status", "--porcelain", "-z", "-uall"], toplevel)
    if status_raw is None:
        return None
    head_raw = _git_output([git, "-C", toplevel, "rev-parse", "HEAD"], toplevel)
    head = head_raw.strip() if head_raw is not None else b"unborn"

    hasher = hashlib.sha256()
    hasher.update(b"head:" + head + b"\0")
    staged_raw = _git_output([git, "-C", toplevel, "diff", "--cached", "--raw", "-z"], toplevel)
    if staged_raw is not None:
        hasher.update(b"staged:" + staged_raw + b"\0")

    tokens = status_raw.split(b"\0")
    i = 0
    while i < len(tokens):
        entry = tokens[i]
        if not entry:
            i += 1
            continue
        xy = entry[:2]
        rel_bytes = entry[3:]
        hasher.update(entry + b"\0")
        _hash_path(hasher, os.path.join(toplevel, os.fsdecode(rel_bytes)))
        if xy[:1] in (b"R", b"C") or xy[1:2] in (b"R", b"C"):
            if i + 1 < len(tokens):
                hasher.update(tokens[i + 1] + b"\0")
            i += 2
        else:
            i += 1
    return hasher.hexdigest()


def cache_path(project_dir):
    key = hashlib.sha256(os.path.realpath(project_dir).encode("utf-8", "surrogateescape")).hexdigest()[:24]
    return os.path.join(tempfile.gettempdir(), "claude-code-hooks-starter-stop-%s.json" % key)


def _read_cache(path, fingerprint, cmd):
    if not fingerprint:
        return None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    if data.get("fingerprint") != fingerprint or data.get("cmd") != cmd:
        return None
    outcome = data.get("outcome")
    if outcome == "pass":
        return ("pass", "")
    if outcome == "fail" and isinstance(data.get("reason"), str):
        return ("fail", data["reason"])
    return None


def _write_cache(path, project_dir, fingerprint, cmd, outcome, reason=""):
    if not fingerprint:
        return
    payload = {
        "project_dir": os.path.realpath(project_dir),
        "fingerprint": fingerprint,
        "cmd": cmd,
        "outcome": outcome,
        "reason": reason,
    }
    tmp_path = None
    try:
        tmp_dir = os.path.dirname(path)
        os.makedirs(tmp_dir, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(prefix=".stop-cache-", suffix=".tmp", dir=tmp_dir)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        os.replace(tmp_path, path)
    except OSError:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        event = {}
    if not isinstance(event, dict):
        event = {}
    if event.get("stop_hook_active") is True:
        return 0
    project_dir = os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or os.getcwd()
    if not os.path.isdir(project_dir):
        return 0
    cfg = _config(project_dir)
    name, cmd = detect_command(project_dir, cfg)
    if not cmd:
        return 0
    fingerprint = project_fingerprint(project_dir)
    cpath = cache_path(project_dir) if fingerprint else None
    if cpath:
        cached = _read_cache(cpath, fingerprint, cmd)
        if cached is not None:
            outcome, reason = cached
            if outcome == "fail":
                block(reason)
            return 0
    try:
        timeout = float(cfg.get("test_timeout_seconds") or DEFAULT_TIMEOUT)
    except (TypeError, ValueError):
        timeout = DEFAULT_TIMEOUT
    try:
        code, out = run(cmd, project_dir, timeout)
    except OSError as exc:
        print("tests_on_stop: could not start %s: %s" % (name, exc), file=sys.stderr)
        return 0
    shown = " ".join(cmd)
    if code is None:
        block("The %s run did not finish within %d seconds (command: %s). Check for a hanging "
              "test, or raise test_timeout_seconds in .claude/hooks/hooks-starter.json.\n\n%s"
              % (name, int(timeout), shown, tail(out)))
        return 0
    if name == "pytest" and code == 5:  # no tests collected
        if cpath:
            _write_cache(cpath, project_dir, fingerprint, cmd, "pass")
        return 0
    if code != 0:
        reason = ("Tests are failing (%s, exit code %d, command: %s). Fix them before finishing.\n\n%s"
                  % (name, code, shown, tail(out)))
        if cpath:
            _write_cache(cpath, project_dir, fingerprint, cmd, "fail", reason)
        block(reason)
        return 0
    if cpath:
        _write_cache(cpath, project_dir, fingerprint, cmd, "pass")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)
