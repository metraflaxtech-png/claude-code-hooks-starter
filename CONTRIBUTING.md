# Contributing to claude-code-hooks-starter

Thanks for helping. New hooks, more formatters and test runners, and docs fixes are all welcome. The [good first issues](https://github.com/metraflaxtech-png/claude-code-hooks-starter/labels/good%20first%20issue) are a concrete starting point; comment on one to claim it.

## Quick start

```bash
git clone https://github.com/metraflaxtech-png/claude-code-hooks-starter.git
cd claude-code-hooks-starter
python3 -m pip install -e ".[dev]"
python3 -m pytest
```

Python 3.9+ is required. There are **no runtime dependencies**; please keep it that way.

## Project layout

```
src/claude_code_hooks_starter/hook_scripts/   # the standalone hook scripts copied into .claude/hooks/
src/claude_code_hooks_starter/catalog.py      # hook names, events, matchers, timeouts
src/claude_code_hooks_starter/settings.py     # merge into / remove from .claude/settings.json
src/claude_code_hooks_starter/cli.py          # init, show, list, uninstall
tests/                                        # each hook is run as a subprocess with a JSON event on stdin
```

## Adding a hook

1. Add a standalone script in `hook_scripts/` (standard library only, Python 3.9+). Read the event JSON from stdin and follow the [hooks reference](https://code.claude.com/docs/en/hooks) for the decision format of your event.
2. Never crash the session: catch errors and exit 0 unless the hook is meant to block.
3. Register it in `catalog.py`.
4. Add tests that send realistic event JSON and check stdout, stderr, and the exit code.

## Ground rules

- **No shell.** Build argument lists; never `shell=True`.
- Do not overwrite user settings: merge, and refuse to touch invalid JSON.
- Hooks that can block more than once (Stop, SubagentStop) must check `stop_hook_active`.

Please follow the [Code of Conduct](CODE_OF_CONDUCT.md).
