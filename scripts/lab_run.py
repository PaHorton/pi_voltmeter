#!/usr/bin/env python3
"""Print SQL to paste into the admin SQL console to start, end or list lab runs.

Usage:
  python scripts/lab_run.py start "Cooldown 1"
  python scripts/lab_run.py end
  python scripts/lab_run.py list
"""
import argparse
import os
import re
import sys

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def runs_table() -> str:
    parts = os.environ.get("LAB_RUNS_TABLE", "public.lab_runs").split(".")
    if not 1 <= len(parts) <= 2 or any(not _IDENT.fullmatch(p) for p in parts):
        raise ValueError("LAB_RUNS_TABLE must be a plain table identifier")
    return ".".join(parts)


def quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def start_sql(system: str, label: str, notes=None) -> str:
    table = runs_table()
    return (f"BEGIN;\n"
            f"UPDATE {table} SET ended_at = now() WHERE system_id = {quote(system)} AND ended_at IS NULL;\n"
            f"INSERT INTO {table} (system_id, label, notes) VALUES "
            f"({quote(system)}, {quote(label)}, {quote(notes) if notes else 'NULL'});\n"
            f"COMMIT;")


def end_sql(system: str) -> str:
    return (f"UPDATE {runs_table()} SET ended_at = now() "
            f"WHERE system_id = {quote(system)} AND ended_at IS NULL;")


def list_sql(system: str) -> str:
    return (f"SELECT id, label, started_at, ended_at FROM {runs_table()} "
            f"WHERE system_id = {quote(system)} ORDER BY started_at DESC LIMIT 20;")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--system", default="cryocooler")
    sub = parser.add_subparsers(dest="command", required=True)
    start = sub.add_parser("start")
    start.add_argument("label")
    start.add_argument("--notes")
    sub.add_parser("end")
    sub.add_parser("list")
    args = parser.parse_args(argv)

    if args.command == "start":
        print(start_sql(args.system, args.label, args.notes))
    elif args.command == "end":
        print(end_sql(args.system))
    else:
        print(list_sql(args.system))
    return 0


if __name__ == "__main__":
    sys.exit(main())
