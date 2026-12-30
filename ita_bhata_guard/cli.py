# SPDX-License-Identifier: MIT
"""Command-line interface for ita-bhata-guard.

Author: Abu Samet Ibna Haque
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import List, Optional

from .core import __version__, audit, flags_to_csv, load_csv, render_text

TEMPLATES = {
    "moulding.csv": (
        "date,group,moulded\n"
        "2026-11-10,Rahim Sardar group (fictional),40000\n"
    ),
    "kiln.csv": (
        "round_id,loaded_date,loaded,unloaded_date,unloaded,coal_kg,coal_cost\n"
        "R1,2026-11-20,150000,2026-12-08,148000,17700,212400\n"
    ),
    "sorting.csv": (
        "date,grade,qty\n"
        "2026-12-09,first,120000\n"
    ),
    "sales.csv": (
        "date,buyer,grade,qty,rate_per_1000,paid\n"
        "2026-12-15,Example Builders (fictional),first,60000,13500,500000\n"
    ),
    "labour.csv": (
        "group,rate_per_1000,dadon_given,paid\n"
        "Rahim Sardar group (fictional),950,120000,70000\n"
    ),
}


def _parse_day(text: Optional[str], option: str) -> Optional[date]:
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise SystemExit(f"error: {option} must be YYYY-MM-DD, got {text!r}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ita-bhata-guard",
        description="Offline brick-field (ita bhata) season audit for Bangladesh: "
                    "moulded-to-sold mass balance, coal per 1,000, sardar dadon "
                    "recovery, buyer dues and advances.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    audit_cmd = sub.add_parser("audit", help="audit munshi CSV registers")
    audit_cmd.add_argument("--moulding", help="moulding.csv (date,group,moulded)")
    audit_cmd.add_argument("--kiln", help="kiln.csv (round_id,loaded_date,loaded,unloaded_date,unloaded,coal_kg,coal_cost)")
    audit_cmd.add_argument("--sorting", help="sorting.csv (date,grade,qty)")
    audit_cmd.add_argument("--sales", help="sales.csv (date,buyer,grade,qty,rate_per_1000,paid)")
    audit_cmd.add_argument("--labour", help="labour.csv (group,rate_per_1000,dadon_given,paid)")
    audit_cmd.add_argument("--lang", choices=["en", "bn"], default="en",
                           help="report language (default: en)")
    audit_cmd.add_argument("--today", help="audit date YYYY-MM-DD (default: today)")
    audit_cmd.add_argument("--season-end", help="season end YYYY-MM-DD for pace projection")
    audit_cmd.add_argument("--coal-outlier-factor", type=float, default=1.25,
                           help="flag rounds burning more than median x this (default: 1.25)")
    audit_cmd.add_argument("--low-rate-factor", type=float, default=0.8,
                           help="flag sales below grade median rate x this (default: 0.8)")
    audit_cmd.add_argument("--round-max-days", type=int, default=21,
                           help="days a loaded round may stay unloaded (default: 21)")
    audit_cmd.add_argument("--first-class-min-pct", type=float, default=None,
                           help="warn if first-class yield %% of sorted is below this")
    audit_cmd.add_argument("--json", dest="json_path", help="also write full JSON report here")
    audit_cmd.add_argument("--csv", dest="csv_path", help="also write flags CSV here")
    audit_cmd.add_argument("--strict", action="store_true",
                           help="exit 2 if any critical flag is found")
    audit_cmd.add_argument("--strict-warnings", action="store_true",
                           help="exit 2 if any warning or critical flag is found")

    init_cmd = sub.add_parser("init", help="write template CSV registers into a directory")
    init_cmd.add_argument("directory", help="directory to create templates in")
    init_cmd.add_argument("--force", action="store_true", help="overwrite existing files")
    return parser


def _load(path: Optional[str], required: List[str]) -> list:
    if not path:
        return []
    return load_csv(path, required)


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "init":
        target = Path(args.directory)
        target.mkdir(parents=True, exist_ok=True)
        written = []
        for name, content in TEMPLATES.items():
            destination = target / name
            if destination.exists() and not args.force:
                print(f"skip (exists): {destination}")
                continue
            destination.write_text(content, encoding="utf-8")
            written.append(str(destination))
        for path in written:
            print(f"wrote: {path}")
        return 0

    if not any([args.moulding, args.kiln, args.sorting, args.sales, args.labour]):
        print("error: give at least one register CSV "
              "(--moulding/--kiln/--sorting/--sales/--labour)", file=sys.stderr)
        return 2

    try:
        report = audit(
            moulding=_load(args.moulding, ["date", "group", "moulded"]),
            kiln=_load(args.kiln, ["round_id", "loaded", "unloaded"]),
            sorting=_load(args.sorting, ["grade", "qty"]),
            sales=_load(args.sales, ["buyer", "grade", "qty", "rate_per_1000", "paid"]),
            labour=_load(args.labour, ["group", "rate_per_1000", "dadon_given", "paid"]),
            today=_parse_day(args.today, "--today"),
            season_end=_parse_day(args.season_end, "--season-end"),
            coal_outlier_factor=args.coal_outlier_factor,
            low_rate_factor=args.low_rate_factor,
            round_max_days=args.round_max_days,
            first_class_min_pct=args.first_class_min_pct,
        )
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    sys.stdout.write(render_text(report, lang=args.lang))
    if args.json_path:
        Path(args.json_path).write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.csv_path:
        Path(args.csv_path).write_text(flags_to_csv(report["flags"]), encoding="utf-8")

    counts = report["flag_counts"]
    if args.strict_warnings and (counts["critical"] or counts["warning"]):
        return 2
    if args.strict and counts["critical"]:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
