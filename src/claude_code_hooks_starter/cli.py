"""Command-line interface: init, list, show, check, uninstall."""
import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__
from .catalog import HOOKS
from .settings import SettingsError, dumps, install, uninstall, load_settings, script_text


def check(project_dir):
    try:
        settings = load_settings(os.path.join(project_dir, ".claude", "settings.json"))
    except SettingsError as exc:
        print("FAIL settings: %s" % exc)
        return 1
    hooks = settings.get("hooks", {})
    if not isinstance(hooks, dict):
        print('FAIL settings: "hooks" must be an object')
        return 1
    failed = False
    for name, spec in HOOKS.items():
        script = Path(project_dir, ".claude", "hooks", spec["script"])
        commands = []
        groups = hooks.get(spec["event"], [])
        if isinstance(groups, list):
            for group in groups:
                if not isinstance(group, dict) or group.get("matcher") != spec["matcher"]:
                    continue
                entries = group.get("hooks", [])
                if not isinstance(entries, list):
                    continue
                for entry in entries:
                    if not isinstance(entry, dict) or entry.get("type") != "command":
                        continue
                    command = entry.get("command")
                    if not isinstance(command, str):
                        continue
                    try:
                        parts = shlex.split(command, posix=os.name != "nt")
                        if os.name == "nt":
                            parts = [part.strip('"') for part in parts]
                    except ValueError:
                        continue
                    if len(parts) == 2 and parts[1] in (
                            "${CLAUDE_PROJECT_DIR}/.claude/hooks/" + spec["script"], str(script)):
                        commands.append(parts[0])
        problems = []
        if not commands:
            problems.append("missing registration under %s" % spec["event"])
        try:
            current = script.read_text(encoding="utf-8") == script_text(spec["script"])
            if not current:
                problems.append("outdated script")
        except (OSError, UnicodeError) as exc:
            current = False
            problems.append("cannot read script: %s" % exc)
        for python in commands:
            executable = shutil.which(python)
            if not executable:
                problems.append("interpreter not found: %s" % python)
                continue
            # Only smoke-test packaged code; an outdated script may have arbitrary side effects.
            if current:
                event = {"hook_event_name": spec["event"], "tool_name": "Edit",
                         "tool_input": {}, "stop_hook_active": True}
                try:
                    result = subprocess.run(
                        [executable, str(script)], input=json.dumps(event),
                        capture_output=True, text=True, timeout=10, cwd=project_dir,
                        env=dict(os.environ, CLAUDE_PROJECT_DIR=project_dir))
                    if result.returncode:
                        problems.append("sample event exited %s" % result.returncode)
                except (OSError, subprocess.TimeoutExpired) as exc:
                    problems.append("sample event failed: %s" % exc)
        failed = failed or bool(problems)
        print("%s %s: %s" % ("FAIL" if problems else "OK", name,
                                "; ".join(problems) if problems else "installed and healthy"))
    return int(failed)


def parse_names(value):
    if not value or value == "all":
        return list(HOOKS)
    names = [n.strip() for n in value.split(",") if n.strip()]
    unknown = [n for n in names if n not in HOOKS]
    if unknown:
        raise argparse.ArgumentTypeError("unknown hook(s): %s (choose from %s)"
                                         % (", ".join(unknown), ", ".join(HOOKS)))
    return names


def build_parser():
    p = argparse.ArgumentParser(
        prog="claude-code-hooks-starter",
        description="Install tested Claude Code hooks (protect secrets, auto-format, run tests on Stop) "
                    "into a project's .claude/settings.json.")
    p.add_argument("--version", action="version", version="%(prog)s " + __version__)
    sub = p.add_subparsers(dest="cmd")

    i = sub.add_parser("init", help="copy hook scripts into .claude/hooks and add them to .claude/settings.json")
    i.add_argument("--dir", default=".", help="project directory (default: current directory)")
    i.add_argument("--hooks", default="all", type=parse_names,
                   help="comma-separated: %s (default: all)" % ", ".join(HOOKS))
    i.add_argument("--python", help='python command used in settings.json (default: "python" on Windows, "python3" elsewhere)')
    i.add_argument("--dry-run", action="store_true", help="show what would change, and print the resulting settings.json")

    s = sub.add_parser("show", help="print the settings.json hooks block for the selected hooks, without writing files")
    s.add_argument("--hooks", default="all", type=parse_names)
    s.add_argument("--python", help="python command used in settings.json")

    u = sub.add_parser("uninstall", help="remove the installed hook scripts and their settings.json entries")
    u.add_argument("--dir", default=".")
    u.add_argument("--hooks", default="all", type=parse_names)
    u.add_argument("--dry-run", action="store_true")

    sub.add_parser("list", help="list the available hooks")
    c = sub.add_parser("check", help="validate installed hook scripts and settings")
    c.add_argument("--dir", default=".", help="project directory (default: current directory)")
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.cmd:
        parser.print_help()
        return 0
    if args.cmd == "list":
        for name, spec in HOOKS.items():
            where = spec["event"] + (" (%s)" % spec["matcher"] if spec["matcher"] else "")
            print("%-16s %-36s %s" % (name, where, spec["summary"]))
        return 0
    if args.cmd == "show":
        from .settings import default_python, merge_hooks
        settings, _ = merge_hooks({}, args.hooks, args.python or default_python())
        sys.stdout.write(dumps(settings))
        return 0
    project_dir = os.path.abspath(args.dir)
    if not os.path.isdir(project_dir):
        print("error: %s is not a directory" % project_dir, file=sys.stderr)
        return 2
    try:
        if args.cmd == "check":
            return check(project_dir)
        if args.cmd == "init":
            actions, settings = install(project_dir, args.hooks, args.python, args.dry_run)
            for a in actions:
                print(a)
            if args.dry_run:
                print("\n--- .claude/settings.json would be ---")
                sys.stdout.write(dumps(settings))
            else:
                print("\nDone. Start Claude Code in this project and run /hooks to see them.")
            return 0
        if args.cmd == "uninstall":
            actions = uninstall(project_dir, args.hooks, args.dry_run)
            print("\n".join(actions) if actions else "nothing to remove")
            return 0
    except SettingsError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
