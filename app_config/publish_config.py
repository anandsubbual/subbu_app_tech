#!/usr/bin/env python3
"""Edit and publish remote app config (force update, maintenance, feature flags).

Configs live next to this script as <app>.json and are served from:
  https://raw.githubusercontent.com/anandsubbual/subbu_app_tech/main/app_config/<app>.json

Every change is validated, stamped with updated_at, committed and pushed,
unless --no-push or --dry-run is given. Run with -h for usage.
"""

import argparse
import datetime
import json
import os
import re
import subprocess
import sys

CONFIG_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(CONFIG_DIR)
RAW_URL = "https://raw.githubusercontent.com/anandsubbual/subbu_app_tech/main/app_config/{}.json"
PLATFORMS = ("android", "ios", "macos", "windows")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")


def fail(message):
    sys.exit("error: " + message)


def config_path(app):
    return os.path.join(CONFIG_DIR, app + ".json")


def load(app):
    path = config_path(app)
    if not os.path.exists(path):
        fail("no config for app '{}' at {}".format(app, path))
    with open(path) as f:
        return json.load(f)


def validate(config):
    for name, p in config.get("platforms", {}).items():
        if name not in PLATFORMS:
            fail("unknown platform '{}'".format(name))
        for key in ("latest_version", "min_supported_version"):
            if not VERSION_RE.match(str(p.get(key, ""))):
                fail("{}.{} must look like 1.2.3".format(name, key))
        for key in ("latest_build", "min_supported_build"):
            if not isinstance(p.get(key), int) or p[key] < 0:
                fail("{}.{} must be a non-negative integer".format(name, key))
        if p["min_supported_build"] > p["latest_build"]:
            fail("{}: min_supported_build ({}) is above latest_build ({}); users could never satisfy it".format(
                name, p["min_supported_build"], p["latest_build"]))


def selected_platforms(config, platform):
    if platform == "all":
        return list(config["platforms"].keys())
    if platform not in config["platforms"]:
        fail("platform '{}' not in config".format(platform))
    return [platform]


def git(*args):
    subprocess.run(["git", "-C", REPO_ROOT] + list(args), check=True)


def save_and_publish(app, config, summary, args):
    validate(config)
    config["updated_at"] = datetime.datetime.utcnow().replace(microsecond=0).isoformat() + "Z"
    text = json.dumps(config, indent=2, ensure_ascii=False) + "\n"

    if args.dry_run:
        print(text)
        print("dry run: nothing written")
        return

    with open(config_path(app), "w") as f:
        f.write(text)
    print("updated {}".format(config_path(app)))

    if args.no_push:
        return
    git("add", config_path(app))
    git("commit", "-m", "{}: {}".format(app, summary))
    git("push", "origin", "HEAD:main")
    print("published: " + RAW_URL.format(app))


def cmd_show(app, config, args):
    print(json.dumps(config, indent=2, ensure_ascii=False))
    print("\nurl: " + RAW_URL.format(app))


def cmd_release(app, config, args):
    """Record a new store release; users below it see a soft (optional) update."""
    for name in selected_platforms(config, args.platform):
        p = config["platforms"][name]
        if args.build < p["latest_build"] and not args.allow_downgrade:
            fail("{}: build {} is lower than current latest_build {} (use --allow-downgrade)".format(
                name, args.build, p["latest_build"]))
        p["latest_version"] = args.version
        p["latest_build"] = args.build
    if args.message is not None:
        config["update"]["message"] = args.message
    return "release {}+{} on {}".format(args.version, args.build, args.platform)


def cmd_force_update(app, config, args):
    """Block every build below --min-build until the user updates."""
    for name in selected_platforms(config, args.platform):
        p = config["platforms"][name]
        if args.also_release and args.min_build > p["latest_build"]:
            if not args.min_version:
                fail("--also-release needs --min-version")
            p["latest_build"] = args.min_build
            p["latest_version"] = args.min_version
        if args.min_build > p["latest_build"]:
            fail("{}: --min-build {} is above latest_build {}; run 'release' for that build first".format(
                name, args.min_build, p["latest_build"]))
        p["min_supported_build"] = args.min_build
        if args.min_version:
            p["min_supported_version"] = args.min_version
    if args.message is not None:
        config["update"]["force_message"] = args.message
    return "force update below build {} on {}".format(args.min_build, args.platform)


def cmd_clear_force(app, config, args):
    for name in selected_platforms(config, args.platform):
        config["platforms"][name]["min_supported_build"] = 0
        config["platforms"][name]["min_supported_version"] = "0.0.0"
    return "clear force update on {}".format(args.platform)


def cmd_maintenance(app, config, args):
    config["maintenance"]["enabled"] = args.state == "on"
    if args.message is not None:
        config["maintenance"]["message"] = args.message
    return "maintenance {}".format(args.state)


def parse_value(raw):
    try:
        return json.loads(raw)
    except ValueError:
        return raw


def cmd_set(app, config, args):
    """Set any value by dotted path, e.g. features.gst_reports true."""
    keys = args.path.split(".")
    if keys[0] in ("schema_version", "app_id", "updated_at"):
        fail("'{}' is managed by this script".format(keys[0]))
    node = config
    for key in keys[:-1]:
        child = node.setdefault(key, {})
        if not isinstance(child, dict):
            fail("'{}' is not an object".format(key))
        node = child
    node[keys[-1]] = parse_value(args.value)
    return "set {}".format(args.path)


def cmd_unset(app, config, args):
    keys = args.path.split(".")
    node = config
    for key in keys[:-1]:
        node = node.get(key)
        if not isinstance(node, dict):
            fail("path '{}' not found".format(args.path))
    if keys[-1] not in node:
        fail("path '{}' not found".format(args.path))
    del node[keys[-1]]
    return "unset {}".format(args.path)


def version_arg(value):
    if not VERSION_RE.match(value):
        raise argparse.ArgumentTypeError("version must look like 1.2.3")
    return value


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--app", default="vanigam", help="config file name without .json (default: vanigam)")
    parser.add_argument("--no-push", action="store_true", help="write the file but do not commit/push")
    parser.add_argument("--dry-run", action="store_true", help="print the result without writing")
    sub = parser.add_subparsers(dest="command", required=True)
    platform_choices = PLATFORMS + ("all",)

    sub.add_parser("show", help="print the current config")

    p = sub.add_parser("release", help="set the latest store version (soft update)")
    p.add_argument("--platform", choices=platform_choices, required=True)
    p.add_argument("--version", type=version_arg, required=True)
    p.add_argument("--build", type=int, required=True)
    p.add_argument("--message", help="optional update dialog message")
    p.add_argument("--allow-downgrade", action="store_true")

    p = sub.add_parser("force-update", help="force users below a build to update")
    p.add_argument("--platform", choices=platform_choices, required=True)
    p.add_argument("--min-build", type=int, required=True)
    p.add_argument("--min-version", type=version_arg, help="display version of --min-build")
    p.add_argument("--message", help="optional force update dialog message")
    p.add_argument("--also-release", action="store_true",
                   help="also raise latest_version/latest_build to the minimum if it is newer")

    p = sub.add_parser("clear-force", help="remove the force update requirement")
    p.add_argument("--platform", choices=platform_choices, required=True)

    p = sub.add_parser("maintenance", help="turn maintenance mode on/off")
    p.add_argument("state", choices=("on", "off"))
    p.add_argument("--message")

    p = sub.add_parser("set", help="set any value by dotted path (value parsed as JSON if possible)")
    p.add_argument("path")
    p.add_argument("value")

    p = sub.add_parser("unset", help="remove a value by dotted path")
    p.add_argument("path")
    return parser


COMMANDS = {
    "show": cmd_show,
    "release": cmd_release,
    "force-update": cmd_force_update,
    "clear-force": cmd_clear_force,
    "maintenance": cmd_maintenance,
    "set": cmd_set,
    "unset": cmd_unset,
}


def main():
    args = build_parser().parse_args()
    config = load(args.app)
    summary = COMMANDS[args.command](args.app, config, args)
    if summary:
        save_and_publish(args.app, config, summary, args)


if __name__ == "__main__":
    main()
