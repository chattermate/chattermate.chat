"""
Copyright 2024-2026 ChatterMate

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.

The command line: `fetch` and `import`. See the package docstring.
"""

import argparse
import os
import sys
from datetime import timedelta
from pathlib import Path
from typing import List, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.models.channels import ChannelType
from scripts.respondio_import import __doc__ as PACKAGE_DOC
from scripts.respondio_import.columns import CONTACT_FIELDS, MESSAGE_FIELDS, parse_overrides
from scripts.respondio_import.reader import InputError
from scripts.respondio_import.run import ImportOptions, run_import

TOKEN_ENV = "RESPONDIO_TOKEN"
# Where a conversation can have been; Slack has no Respond.io counterpart
CHANNELS = tuple(c.value for c in ChannelType if c is not ChannelType.SLACK)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m scripts.respondio_import", description=PACKAGE_DOC,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    fetch = commands.add_parser("fetch", help="download a workspace through the Respond.io API")
    fetch.add_argument("--out", required=True, type=Path, help="folder to write to")
    fetch.add_argument("--token", help=f"API access token (or set {TOKEN_ENV})")
    fetch.add_argument("--no-files", action="store_true", help="don't download message files")

    run = commands.add_parser("import", help="import exported contacts and messages")
    run.add_argument("--org-id", required=True, help="the ChatterMate organization to import into")
    run.add_argument("--folder", type=Path, help="a folder written by fetch")
    run.add_argument("--contacts", type=Path, help="contacts CSV from Data export")
    run.add_argument("--messages", type=Path, help="messages CSV from Data export")
    run.add_argument("--channel", choices=CHANNELS,
                     help="the channel a messages CSV's conversations were on (needed with --messages)")
    run.add_argument("--contacts-map", action="append", default=[], metavar="HEADER=FIELD",
                     help=f"name a contacts column the import doesn't recognise; fields: {', '.join(CONTACT_FIELDS)}")
    run.add_argument("--messages-map", action="append", default=[], metavar="HEADER=FIELD",
                     help=f"name a messages column the import doesn't recognise; fields: {', '.join(MESSAGE_FIELDS)}")
    run.add_argument("--timezone", default="UTC", help="zone of dates without one, e.g. Europe/Madrid")
    run.add_argument("--phones-without-plus", action="store_true",
                     help="phone numbers are written with their country code but no '+', e.g. 34612345678")
    run.add_argument("--month-first", action="store_true", help="dates are written 12/31/2026, not 31/12/2026")
    run.add_argument("--encoding", help="file encoding, when not UTF-8 or Windows-1252")
    run.add_argument("--gap-hours", type=float, default=24,
                     help="quiet hours that end a conversation (default 24)")
    run.add_argument("--batch-size", type=int, default=500, help="rows saved per commit")
    run.add_argument("--dry-run", action="store_true", help="show what would be imported; save nothing")
    return parser


def _options(args) -> ImportOptions:
    if args.folder and (args.contacts or args.messages):
        raise InputError("use --folder, or --contacts/--messages, not both")
    if not args.folder and not args.contacts:
        raise InputError("give --folder (from fetch) or --contacts (a CSV)")
    if args.messages and not args.channel:
        raise InputError("--messages needs --channel: the CSV doesn't say which channel it was")
    if args.gap_hours <= 0 or args.batch_size <= 0:
        raise InputError("--gap-hours and --batch-size must be above 0")
    try:
        tz = ZoneInfo(args.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise InputError(f"--timezone {args.timezone!r} is not a time zone name")
    try:
        contact_map = parse_overrides(args.contacts_map, CONTACT_FIELDS)
        message_map = parse_overrides(args.messages_map, MESSAGE_FIELDS)
    except ValueError as e:
        raise InputError(str(e))
    return ImportOptions(
        organization_id=args.org_id, folder=args.folder, contacts=args.contacts, messages=args.messages,
        channel=args.channel, contact_map=contact_map, message_map=message_map, tz=tz,
        day_first=not args.month_first, digits_are_international=args.phones_without_plus, encoding=args.encoding, gap=timedelta(hours=args.gap_hours),
        batch_size=args.batch_size, dry_run=args.dry_run,
    )


def _fetch(args) -> int:
    from scripts.respondio_import.fetch import FetchError, RespondioClient, fetch
    try:
        client = RespondioClient(args.token or os.environ.get(TOKEN_ENV, ""))
        counts = fetch(client, args.out, with_files=not args.no_files)
    except FetchError as e:
        print(f"Fetch stopped: {e}", file=sys.stderr)
        return 1
    print("Saved to", args.out)
    print(", ".join(f"{n} {what}" for what, n in counts.items()))
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "fetch":
        return _fetch(args)
    try:
        report = run_import(_options(args))
    except InputError as e:
        print(f"Nothing imported: {e}", file=sys.stderr)
        return 2
    print(report.render())
    return 0


if __name__ == "__main__":
    sys.exit(main())
