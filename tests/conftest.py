import json
import os
import subprocess
import sys

import pytest

HOOKS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "src", "claude_code_hooks_starter", "hook_scripts")


def run_hook(script, event, project_dir, env_extra=None):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(project_dir))
    env.pop("VIRTUAL_ENV", None)
    if env_extra:
        env.update(env_extra)
    proc = subprocess.run([sys.executable, os.path.join(HOOKS_DIR, script)],
                          input=json.dumps(event), capture_output=True, text=True,
                          cwd=str(project_dir), env=env, timeout=120)
    return proc


@pytest.fixture
def hook():
    return run_hook
