# claude-code-hooks-starter

**Tested Claude Code hooks you can install in one command: block Claude from editing secret files (`.env`, private keys, credentials), auto-format files after every Write/Edit, and run your tests when Claude finishes so failing tests go straight back to it. Includes a `settings.json` generator. Python, zero dependencies.**

[![CI](https://github.com/metraflaxtech-png/claude-code-hooks-starter/actions/workflows/ci.yml/badge.svg)](https://github.com/metraflaxtech-png/claude-code-hooks-starter/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue)
![Dependencies: none](https://img.shields.io/badge/dependencies-none-brightgreen)
![Claude Code hooks](https://img.shields.io/badge/Claude%20Code-hooks-d97757)

Claude Code [hooks](https://code.claude.com/docs/en/hooks) run your own scripts at fixed points in a session. Writing them from scratch means getting the event JSON, exit codes, and loop-safety flags right. This project ships three small hooks that are tested against the documented hook protocol, plus a CLI that copies them into `.claude/hooks/` and adds them to `.claude/settings.json` without touching the settings you already have.

<!-- Demo GIF goes here once recorded: ![protect-secrets blocking an edit to .env](docs/demo.gif) -->

## Quick start (under a minute)

```bash
pipx install git+https://github.com/metraflaxtech-png/claude-code-hooks-starter.git
# or: uvx --from git+https://github.com/metraflaxtech-png/claude-code-hooks-starter.git claude-code-hooks-starter init

cd your-project
claude-code-hooks-starter init
```

```text
installed .claude/hooks/protect_secrets.py
installed .claude/hooks/auto_format.py
installed .claude/hooks/tests_on_stop.py
settings   added protect-secrets, auto-format, tests-on-stop to .claude/settings.json

Done. Start Claude Code in this project and run /hooks to see them.
```

Start Claude Code in the project. `/hooks` lists the installed hooks. Pick a subset with `--hooks protect-secrets,auto-format`, preview with `--dry-run`, and remove everything with `claude-code-hooks-starter uninstall`.

The hook scripts are plain Python files that only use the standard library, so you can also copy the ones you want from [`src/claude_code_hooks_starter/hook_scripts/`](src/claude_code_hooks_starter/hook_scripts) by hand and paste the matching block from `claude-code-hooks-starter show` into `.claude/settings.json`.

## The hooks

| Hook | Event | What it does |
| --- | --- | --- |
| `protect-secrets` | `PreToolUse` on `Edit\|Write\|MultiEdit\|NotebookEdit` | Denies the call when the target file looks like a secret file, and tells Claude why. |
| `auto-format` | `PostToolUse` on `Edit\|Write\|MultiEdit` | Formats the file Claude just changed with the formatter your project uses. |
| `tests-on-stop` | `Stop` | Runs the project's tests when Claude is about to finish. If they fail, it sends the failure output back so Claude keeps working. |

### protect-secrets

Blocked by default: `.env` and `.env.*` (templates like `.env.example` and `.env.sample` are allowed), SSH private keys (`id_rsa`, `id_ed25519`, ...), `*.pem`, `*.key`, `*.p12`, `*.pfx`, `*.ppk`, keystores, files inside `.ssh/`, `.gnupg/`, `.aws/` and `.kube/`, `.netrc`, `.npmrc`, `.pypirc`, and credential files such as `credentials.json` or `service-account*.json`.

Example, feeding the hook the same JSON Claude Code sends on stdin:

```bash
$ echo '{"hook_event_name":"PreToolUse","tool_name":"Edit","tool_input":{"file_path":".env"}}' \
    | python3 .claude/hooks/protect_secrets.py
{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "Blocked by protect_secrets hook: .env looks like a secret file (file name matches '.env'). Do not edit it. If a value has to change, ask the user to edit it themselves."}}
```

This is a guardrail against accidents, not a security boundary. It only sees the file tools in its matcher; a shell command can still write any file. Use Claude Code's [permission rules](https://code.claude.com/docs/en/permissions) for hard limits.

### auto-format

| File types | Formatter (first one found) |
| --- | --- |
| `.py`, `.pyi` | `ruff format`, then `black` |
| JS, TS, JSON, CSS, HTML, Markdown, YAML | `prettier`, only if the project has a Prettier config or dependency |
| `.go` | `gofmt` |
| `.rs` | `rustfmt` |
| `.tf`, `.tfvars` | `terraform fmt` |

Formatters are looked up in the project's `.venv`/`venv`, then `node_modules/.bin`, then `PATH`. If none is installed, or a formatter fails (for example on a syntax error), the hook stays out of the way; failures are written to stderr, which Claude Code shows without blocking.

### tests-on-stop

Detects the test runner from project files: pytest (`pytest.ini`, `conftest.py`, `[tool.pytest...]`, or test files under `tests/`), `go test` (`go.mod`), `cargo test` (`Cargo.toml`), or `npm test` (a `test` script in `package.json`). pytest runs with the first interpreter that can import it: the project's `.venv`/`venv`, then Python on `PATH`.

When tests fail, the hook returns `{"decision": "block", "reason": ...}` with the tail of the test output:

```text
Tests are failing (pytest, exit code 1, command: /tmp/demo/.venv/bin/python -m pytest -q -x --color=no -p no:cacheprovider). Fix them before finishing.

F
=================================== FAILURES ===================================
___________________________________ test_add ___________________________________

    def test_add():
>       assert add(1, 2) == 4
E       assert 3 == 4
...
FAILED tests/test_app.py::test_add - assert 3 == 4
1 failed in 0.01s
```

**Loop safety.** When Claude Code is already continuing because a Stop hook blocked, it sends `"stop_hook_active": true`. This hook checks that flag and does not block again, so a test that cannot be fixed will not trap the session.

## Configuration

Create `.claude/hooks/hooks-starter.json` in your project (all keys optional):

```json
{
  "extra_secret_patterns": ["*.tfvars", "prod-*.yaml"],
  "allow_patterns": [".npmrc"],
  "disable_formatters": ["black"],
  "test_command": ["make", "test"],
  "test_timeout_seconds": 120
}
```

Patterns are file-name globs (`fnmatch`). `test_command` is an argument list, run without a shell.

## Generated settings

`claude-code-hooks-starter show` prints the hooks block:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Edit|Write|MultiEdit|NotebookEdit",
        "hooks": [
          {
            "type": "command",
            "command": "python3 \"${CLAUDE_PROJECT_DIR}/.claude/hooks/protect_secrets.py\"",
            "timeout": 10
          }
        ]
      }
    ]
  }
}
```

(The full output also has the `PostToolUse` and `Stop` entries.) The command uses `python3` on macOS and Linux and `python` on Windows; pass `--python py` or another interpreter if you need to. On Windows, Claude Code runs command hooks through Git Bash when it is installed.

## FAQ

**How do I stop Claude Code from editing my .env file?**
Run `claude-code-hooks-starter init --hooks protect-secrets`. The `PreToolUse` hook denies `Edit`/`Write` calls on `.env` and other secret files and explains why to Claude.

**How do I auto-format code after Claude Code edits a file?**
`claude-code-hooks-starter init --hooks auto-format` adds a `PostToolUse` hook that runs ruff, black, prettier, gofmt, rustfmt, or terraform fmt on the changed file.

**How do I make Claude Code run tests before it finishes?**
`claude-code-hooks-starter init --hooks tests-on-stop` adds a `Stop` hook. If tests fail, Claude gets the failure output and keeps working; if `stop_hook_active` is true, the hook lets the turn end.

**Will `init` overwrite my existing `.claude/settings.json`?**
No. It merges: other settings and other hooks stay as they are, and a hook that is already registered is not added twice. If the file is not valid JSON, `init` stops and changes nothing. Use `--dry-run` to preview.

**Do the hooks need this package installed to run?**
No. The installed scripts in `.claude/hooks/` are standalone and use only the Python standard library. The package is only needed for `init`, `show`, and `uninstall`.

**Does it work with Cursor or other agents?**
The scripts follow Claude Code's hook protocol. Other tools with compatible hook events may work, but only Claude Code is tested here.

## Development

```bash
git clone https://github.com/metraflaxtech-png/claude-code-hooks-starter.git
cd claude-code-hooks-starter
python3 -m pip install -e ".[dev]"
python3 -m pytest
```

Tests feed each hook the JSON events from the [Claude Code hooks reference](https://code.claude.com/docs/en/hooks) and check the decision it returns. CI runs Python 3.9–3.13 on Linux plus macOS and Windows, and a smoke test that installs the hooks into a demo project, feeds each one an event, and uninstalls them. See [CONTRIBUTING.md](CONTRIBUTING.md) and the [good first issues](https://github.com/metraflaxtech-png/claude-code-hooks-starter/labels/good%20first%20issue). Questions or ideas? Open a [discussion](https://github.com/metraflaxtech-png/claude-code-hooks-starter/discussions). Please follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Contributors

Thanks to everyone who contributes. Your name goes here when your first pull request is merged.

## License

[MIT](LICENSE) © 2026 Sangram More

## More from metraflaxtech-png

- [llm-output-extract](https://github.com/metraflaxtech-png/llm-output-extract): extract and validate structured output from LLM replies (Markdown fences, broken JSON, XML/tool-call tags, JSON Schema checks)
- [claude-code-subagents](https://github.com/metraflaxtech-png/claude-code-subagents): ready-to-use Claude Code subagents (code-reviewer, test-writer, doc-updater, debugger, security-auditor) plus a subagent front matter linter
- [mcp-server-test-runner](https://github.com/metraflaxtech-png/mcp-server-test-runner): MCP server that lets AI coding agents discover and run tests and get structured results
- [mcp-server-git-history](https://github.com/metraflaxtech-png/mcp-server-git-history): MCP server giving AI coding agents read-only git history (log, blame, line history, churn)
- [mcp-server-repo-context](https://github.com/metraflaxtech-png/mcp-server-repo-context): MCP server giving Claude Code and Cursor token-budgeted repo context
- [mcp-server-docs-search](https://github.com/metraflaxtech-png/mcp-server-docs-search): MCP server that lets AI agents search your local Markdown docs
- [llm-tool-schema-lint](https://github.com/metraflaxtech-png/llm-tool-schema-lint): lint LLM function-calling and MCP tool schemas before your model sees them
- [agents-md-sync](https://github.com/metraflaxtech-png/agents-md-sync): one source for AGENTS.md, CLAUDE.md, Cursor rules, and Copilot instructions
- [agent-toolbelt](https://github.com/metraflaxtech-png/agent-toolbelt): ready-to-use skills, rules, and prompts for AI coding agents (Claude Code, Cursor, AGENTS.md)
- [prompttest](https://github.com/metraflaxtech-png/prompttest): regression-test LLM prompts with YAML suites in CI
