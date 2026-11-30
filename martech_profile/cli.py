"""Command line entry point for the fixture-only milestone."""

import argparse
import json
from pathlib import Path
import sys

from . import __version__
from .storage import ProfileError, check_slug
from .workflow import approve, generate_draft, import_run, prepare_review


def add_common(parser):
    parser.add_argument("--version", action="version", version=f"martech-profile {__version__}")
    parser.add_argument("--project-root", default=argparse.SUPPRESS, type=Path, metavar="PATH")
    parser.add_argument("--json", default=argparse.SUPPRESS, action="store_true", dest="json_output")


def parser():
    root = argparse.ArgumentParser(prog="martech-profile", description="Build a client profile from local evidence.")
    add_common(root)
    commands = root.add_subparsers(dest="command", required=True)
    summaries = {
        "scan": "Import a normalized JSON evidence fixture",
        "review": "Generate or check the review checklist",
        "generate": "Render the draft Markdown profile",
        "approve": "Publish an approved snapshot and Markdown profile",
    }
    for command, help_text in summaries.items():
        command_parser = commands.add_parser(command, help=help_text)
        add_common(command_parser)
        command_parser.add_argument("client")
        command_parser.add_argument("--run-id", required=command != "scan")
        if command == "scan":
            command_parser.add_argument("--input", required=True, type=Path, metavar="PATH")
        elif command == "review":
            command_parser.add_argument("--check", action="store_true")
        elif command == "generate":
            command_parser.add_argument("--format", choices=("markdown",), default="markdown")
        else:
            command_parser.add_argument("--reviewer", required=True)
    return root


def main(argv=None):
    args = parser().parse_args(argv)
    as_json = getattr(args, "json_output", False)
    try:
        project_root = getattr(args, "project_root", Path.cwd()).resolve()
        client_id = check_slug(args.client, "client ID")
        run_id = check_slug(args.run_id, "run ID") if args.run_id is not None else None
        client_dir = project_root / "clients" / client_id
        if args.command == "scan":
            if args.input.suffix.lower() != ".json":
                raise ProfileError("Evidence input must be a JSON file.", 2)
            result = import_run(client_dir, client_id, project_root / args.input, run_id)
        elif args.command == "review":
            result = prepare_review(client_dir, client_id, run_id, check=args.check)
        elif args.command == "generate":
            result = generate_draft(client_dir, client_id, run_id)
        else:
            result = approve(client_dir, client_id, run_id, args.reviewer)
    except (OSError, ProfileError) as exc:
        code = exc.code if isinstance(exc, ProfileError) else 1
        if as_json:
            print(json.dumps({"error": str(exc), "code": code}, ensure_ascii=True))
        else:
            print(f"martech-profile: {exc}", file=sys.stderr)
        return code

    if as_json:
        print(json.dumps(result, ensure_ascii=True))
    else:
        for key, value in result.items():
            print(f"{key.replace('_', ' ')}: {value}")
    return 0
