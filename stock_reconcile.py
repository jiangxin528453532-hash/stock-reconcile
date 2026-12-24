#!/usr/bin/env python3
"""Reconcile expected and counted inventory, entirely locally."""

import argparse
import csv
from collections import Counter
from decimal import Decimal, localcontext
from pathlib import Path
import re
import sys

VERSION = "0.1.0"
INPUT_FIELDS = ("store", "sku", "quantity")
OUTPUT_FIELDS = (
    "store", "sku", "expected", "actual", "difference", "status",
)
QUANTITY = re.compile(r"[+-]?[0-9]{1,18}(?:\.[0-9]{1,12})?\Z")
ZERO = Decimal(0)


class InputError(ValueError):
    """An invalid inventory input."""


def add(left, right):
    # Given bounded input quantities, 80 digits is far beyond the largest
    # representable total from a physically feasible number of CSV lines.
    with localcontext() as context:
        context.prec = 80
        return left + right


def parse_count(value):
    value = value.strip()
    if not QUANTITY.fullmatch(value):
        raise InputError("quantity must be a signed plain decimal (up to 18 whole and 12 fractional digits)")
    return Decimal(value)


def parse_key(value, field):
    value = value.strip()
    if not value:
        raise InputError(f"{field} must not be empty")
    if any(ord(char) < 32 or 127 <= ord(char) <= 159 for char in value):
        raise InputError(f"{field} must not contain control characters")
    return value


def read_inventory(path, duplicates="error"):
    """Read a UTF-8 (optionally BOM-prefixed) CSV into an exact key/count map."""
    result = {}
    try:
        with path.open(encoding="utf-8-sig", newline="") as source:
            reader = csv.DictReader(source, strict=True)
            fields = reader.fieldnames
            if fields is None or len(fields) != 3 or set(fields) != set(INPUT_FIELDS):
                raise InputError(f"{path}: expected exactly these columns: {', '.join(INPUT_FIELDS)}")
            for row in reader:
                try:
                    if None in row or any(row[field] is None for field in INPUT_FIELDS):
                        raise InputError("wrong number of columns")
                    key = parse_key(row["store"], "store"), parse_key(row["sku"], "sku")
                    count = parse_count(row["quantity"])
                    if key in result and duplicates == "error":
                        raise InputError("duplicate (store, sku); use --duplicates sum only when appropriate")
                    result[key] = add(result[key], count) if key in result else count
                except InputError as error:
                    raise InputError(f"{path}:{reader.line_num}: {error}") from error
    except (csv.Error, UnicodeError) as error:
        raise InputError(f"{path}: invalid UTF-8 CSV: {error}") from error
    return result


def decimal_text(value):
    if not value:
        return "0"
    rendered = format(value, "f")
    return rendered.rstrip("0").rstrip(".") if "." in rendered else rendered


def reconcile(expected, actual):
    """Produce rows in deterministic order; missing entries remain distinguishable."""
    for store, sku in sorted(set(expected) | set(actual)):
        key = store, sku
        before = expected.get(key, ZERO)
        after = actual.get(key, ZERO)
        delta = add(after, before.copy_negate())
        if key not in expected:
            status = "only_actual"
        elif key not in actual:
            status = "only_expected"
        elif delta == ZERO:
            status = "match"
        else:
            status = "changed"
        yield store, sku, before, after, delta, status


def spreadsheet_key(value):
    # CSV quoting does not prevent spreadsheet formula interpretation.
    # Prefix potentially active text; numerical output is constructed internally.
    return "'" + value if value.startswith(("=", "+", "-", "@")) else value


def write_report(output, rows, include_matches=False, raw_keys=False):
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(OUTPUT_FIELDS)
    stats = Counter()
    for store, sku, expected, actual, difference, status in rows:
        stats[status] += 1
        if status == "match" and not include_matches:
            continue
        if not raw_keys:
            store, sku = spreadsheet_key(store), spreadsheet_key(sku)
        writer.writerow((store, sku, decimal_text(expected), decimal_text(actual),
                         decimal_text(difference), status))
    return stats


def parser():
    command = argparse.ArgumentParser(
        description="Compare two UTF-8 inventory CSV files by store and SKU.",
    )
    command.add_argument("--version", action="version", version=VERSION)
    command.add_argument("expected", type=Path, help="expected/book inventory CSV")
    command.add_argument("actual", type=Path, help="actual/count inventory CSV")
    command.add_argument("--output", "-o", type=Path, help="new report file (default: standard output)")
    command.add_argument("--duplicates", choices=("error", "sum"), default="error",
                         help="duplicate keys: reject (default) or sum explicitly")
    command.add_argument("--include-matches", action="store_true", help="include unchanged keys")
    command.add_argument("--raw-keys", action="store_true", help="disable spreadsheet-formula protection for text keys")
    command.add_argument("--fail-on-difference", action="store_true",
                         help="exit 1 if any differences or missing keys; malformed input exits 2")
    return command


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        expected = read_inventory(args.expected, args.duplicates)
        actual = read_inventory(args.actual, args.duplicates)
        rows = reconcile(expected, actual)
        if args.output is None:
            # Keep redirected CSV UTF-8 even on legacy Windows locales.
            if hasattr(sys.stdout, "reconfigure"):
                sys.stdout.reconfigure(encoding="utf-8", newline="")
            stats = write_report(sys.stdout, rows, args.include_matches, args.raw_keys)
        else:
            # Exclusive creation prevents accidental overwrite, including input files.
            with args.output.open("x", newline="", encoding="utf-8") as output:
                try:
                    stats = write_report(output, rows, args.include_matches, args.raw_keys)
                except (OSError, csv.Error, UnicodeError):
                    # Leave a partial report in place rather than silently deleting it.
                    print("stock-reconcile: report may be incomplete", file=sys.stderr)
                    raise
    except (InputError, OSError, csv.Error, UnicodeError) as error:
        print(f"stock-reconcile: {error}", file=sys.stderr)
        return 2

    differences = stats["changed"] + stats["only_expected"] + stats["only_actual"]
    print(f"match={stats['match']} changed={stats['changed']} "
          f"only_expected={stats['only_expected']} only_actual={stats['only_actual']}",
          file=sys.stderr)
    return 1 if differences and args.fail_on_difference else 0


if __name__ == "__main__":
    raise SystemExit(main())
