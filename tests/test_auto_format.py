import json
import os
import stat
import sys

import pytest

pytestmark = pytest.mark.skipif(os.name == "nt", reason="fake formatter scripts use a POSIX shebang")


def fake_tool(project, name, body):
    bindir = project / ".venv" / "bin"
    bindir.mkdir(parents=True, exist_ok=True)
    tool = bindir / name
    tool.write_text("#!%s\n%s\n" % (sys.executable, body))
    tool.chmod(tool.stat().st_mode | stat.S_IEXEC)
    return tool


def post(path):
    return {"hook_event_name": "PostToolUse", "tool_name": "Write", "tool_input": {"file_path": str(path)}}


def test_formats_python_with_project_ruff(hook, tmp_path):
    fake_tool(tmp_path, "ruff", "import sys\np=sys.argv[-1]\ns=open(p).read()\nopen(p,'w').write(s.replace('x=1','x = 1'))")
    f = tmp_path / "a.py"
    f.write_text("x=1\n")
    p = hook("auto_format.py", post(f), tmp_path)
    assert p.returncode == 0
    assert f.read_text() == "x = 1\n"


def test_formatter_failure_is_reported_on_stderr_without_blocking(hook, tmp_path):
    fake_tool(tmp_path, "ruff", "import sys\nsys.stderr.write('syntax error')\nsys.exit(2)")
    f = tmp_path / "a.py"
    f.write_text("def (:\n")
    p = hook("auto_format.py", post(f), tmp_path)
    assert p.returncode == 0
    assert p.stdout == ""
    assert "ruff exited 2" in p.stderr


def test_no_formatter_is_silent(hook, tmp_path):
    f = tmp_path / "notes.txt"
    f.write_text("hi")
    p = hook("auto_format.py", post(f), tmp_path)
    assert p.returncode == 0 and p.stdout == "" and p.stderr == ""


def test_prettier_only_when_project_uses_it(hook, tmp_path):
    fake_tool(tmp_path, "prettier", "import sys\nopen(sys.argv[-1],'a').write('// formatted\\n')")
    f = tmp_path / "a.js"
    f.write_text("const a=1\n")
    hook("auto_format.py", post(f), tmp_path)
    assert "formatted" not in f.read_text()
    (tmp_path / ".prettierrc").write_text("{}")
    hook("auto_format.py", post(f), tmp_path)
    assert "formatted" in f.read_text()


def test_disable_formatters_config(hook, tmp_path):
    fake_tool(tmp_path, "ruff", "import sys\nopen(sys.argv[-1],'a').write('# touched\\n')")
    d = tmp_path / ".claude" / "hooks"
    d.mkdir(parents=True)
    (d / "hooks-starter.json").write_text(json.dumps({"disable_formatters": ["ruff", "black"]}))
    f = tmp_path / "a.py"
    f.write_text("x=1\n")
    hook("auto_format.py", post(f), tmp_path)
    assert "touched" not in f.read_text()


@pytest.mark.skipif(not __import__("shutil").which("gofmt"), reason="gofmt not installed")
def test_real_gofmt(hook, tmp_path):
    f = tmp_path / "main.go"
    f.write_text("package main\nfunc  main( ){ }\n")
    p = hook("auto_format.py", post(f), tmp_path)
    assert p.returncode == 0, p.stderr
    assert f.read_text() == "package main\n\nfunc main() {}\n"
