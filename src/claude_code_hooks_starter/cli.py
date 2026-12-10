"""Command-line interface: init, list, show, uninstall."""
import argparse
import json
import os
import sys

from . import __version__
from .catalog import HOOKS
from .settings import SettingsError, dumps, install, uninstall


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
