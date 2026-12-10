"""Install hook scripts and merge them into .claude/settings.json without dropping existing config."""
import copy
import json
import os
import sys
from importlib import resources

from .catalog import HOOKS, hook_entry


class SettingsError(Exception):
    pass


def script_text(script):
    return resources.files(__package__).joinpath("hook_scripts", script).read_text(encoding="utf-8")


def default_python():
    return "python" if os.name == "nt" else "python3"


def load_settings(path):
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError as exc:
        raise SettingsError("cannot read %s: %s" % (path, exc))
    if not text.strip():
        return {}
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise SettingsError("%s is not valid JSON (%s). Fix it first; nothing was changed." % (path, exc))
    if not isinstance(data, dict):
        raise SettingsError("%s must contain a JSON object; nothing was changed." % path)
    return data


def _has_command(groups, script):
    needle = "/.claude/hooks/" + script
    for group in groups:
        if not isinstance(group, dict):
            continue
        for h in group.get("hooks") or []:
            if isinstance(h, dict) and needle in str(h.get("command", "")).replace("\\", "/"):
                return True
    return False


def merge_hooks(settings, names, python):
    """Return (new_settings, added_names). Existing entries for the same script are left alone."""
    new = copy.deepcopy(settings)
    hooks = new.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise SettingsError('"hooks" in settings must be an object; nothing was changed.')
    added = []
    for name in names:
        event = HOOKS[name]["event"]
        groups = hooks.setdefault(event, [])
        if not isinstance(groups, list):
            raise SettingsError('"hooks.%s" must be a list; nothing was changed.' % event)
        if _has_command(groups, HOOKS[name]["script"]):
            continue
        groups.append(hook_entry(name, python))
        added.append(name)
    return new, added


def remove_hooks(settings, names):
    new = copy.deepcopy(settings)
    hooks = new.get("hooks")
    if not isinstance(hooks, dict):
        return new, []
    removed = []
    for name in names:
        script = HOOKS[name]["script"]
        event = HOOKS[name]["event"]
        groups = hooks.get(event)
        if not isinstance(groups, list):
            continue
        kept = []
        for group in groups:
            if isinstance(group, dict) and isinstance(group.get("hooks"), list):
                inner = [h for h in group["hooks"]
                         if not (isinstance(h, dict) and ("/.claude/hooks/" + script) in
                                 str(h.get("command", "")).replace("\\", "/"))]
                if len(inner) != len(group["hooks"]):
                    removed.append(name)
                    if not inner:
                        continue
                    group = dict(group, hooks=inner)
            kept.append(group)
        if kept:
            hooks[event] = kept
        else:
            del hooks[event]
    if not hooks:
        del new["hooks"]
    return new, removed


def dumps(settings):
    return json.dumps(settings, indent=2, ensure_ascii=False) + "\n"


def write_if_changed(path, text):
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    except OSError:
        pass
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return True


def install(project_dir, names, python=None, dry_run=False):
    """Copy scripts into .claude/hooks and merge settings. Returns a list of human-readable actions."""
    python = python or default_python()
    claude_dir = os.path.join(project_dir, ".claude")
    hooks_dir = os.path.join(claude_dir, "hooks")
    settings_path = os.path.join(claude_dir, "settings.json")
    settings = load_settings(settings_path)
    new_settings, added = merge_hooks(settings, names, python)
    actions = []
    for name in names:
        script = HOOKS[name]["script"]
        dest = os.path.join(hooks_dir, script)
        text = script_text(script)
        exists = os.path.exists(dest)
        same = False
        if exists:
            with open(dest, encoding="utf-8") as f:
                same = f.read() == text
        if same:
            actions.append("unchanged .claude/hooks/%s" % script)
        else:
            actions.append("%s .claude/hooks/%s" % ("updated  " if exists else "installed", script))
            if not dry_run:
                write_if_changed(dest, text)
    if added:
        actions.append("settings   added %s to .claude/settings.json" % ", ".join(added))
    else:
        actions.append("settings   already has the selected hooks")
    if not dry_run and added:
        write_if_changed(settings_path, dumps(new_settings))
    return actions, new_settings


def uninstall(project_dir, names, dry_run=False):
    claude_dir = os.path.join(project_dir, ".claude")
    settings_path = os.path.join(claude_dir, "settings.json")
    settings = load_settings(settings_path)
    new_settings, removed = remove_hooks(settings, names)
    actions = []
    for name in names:
        dest = os.path.join(claude_dir, "hooks", HOOKS[name]["script"])
        if os.path.exists(dest):
            actions.append("removed   .claude/hooks/%s" % HOOKS[name]["script"])
            if not dry_run:
                os.remove(dest)
    if removed and os.path.exists(settings_path):
        actions.append("settings   removed %s from .claude/settings.json" % ", ".join(removed))
        if not dry_run:
            write_if_changed(settings_path, dumps(new_settings))
    return actions
