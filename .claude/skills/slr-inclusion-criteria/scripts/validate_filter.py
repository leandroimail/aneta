#!/usr/bin/env python3
"""Validate an Aneta filter_accept_results_llm*.yaml selection clause.

Usage:   python validate_filter.py config/filter_accept_results_llm.yaml [--panel-size N]
Exit:    0 valid | 1 invalid | 2 file/parse error.

Checks: a non-empty `filter` clause, balanced parentheses, a minimum-votes guard, and that
column tokens look like real consolidated columns (warn on suspicious names). With
--panel-size, a minimum-votes guard that needs more votes than the panel has is an error,
because no paper can pass it.
"""
import argparse
import re
import sys

try:
    import yaml
except ImportError:
    print("ERROR: PyYAML not installed. Resolve the interpreter via aneta-runner first.", file=sys.stderr)
    sys.exit(2)

KNOWN_SUFFIXES = ("_yes_count", "_no_count", "_other_count", "_total_count",
                  "_yes_percent", "_no_percent", "_other_percent")
KNOWN_BARE = {"total_responses"}
SQL_WORDS = {"and", "or", "not", "null", "is", "in", "between"}
VOTE_GUARD = re.compile(r"\b(total_responses|[A-Za-z0-9_]+_total_count)\s*(>=|>)\s*(\d+)")


def _impossible_guards(clause: str, panel_size: int) -> list[str]:
    issues = []
    for column, operator, number in VOTE_GUARD.findall(clause):
        needed = int(number) + (operator == ">")
        if needed > panel_size:
            issues.append(f"'{column} {operator} {number}' needs {needed} votes, but the panel has "
                          f"{panel_size} voters; no paper can pass it.")
    return issues


def main(path: str, panel_size: int | None = None) -> int:
    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    except FileNotFoundError:
        print(f"ERROR: file not found: {path}", file=sys.stderr)
        return 2
    except yaml.YAMLError as e:
        print(f"ERROR: invalid YAML in {path}: {e}", file=sys.stderr)
        return 2
    if not isinstance(data, dict):
        print(f"ERROR: {path} top level must be a mapping.", file=sys.stderr)
        return 2

    clause = data.get("filter")
    issues, warns = [], []
    if not isinstance(clause, str) or not clause.strip():
        print(f"FAIL: {path} — missing/empty `filter` clause.")
        return 1

    if clause.count("(") != clause.count(")"):
        issues.append("unbalanced parentheses in the clause.")
    if not VOTE_GUARD.search(clause):
        warns.append("no minimum-votes guard (total_responses / _total_count) — a single "
                     "vote could decide a paper.")
    if panel_size is not None:
        issues += _impossible_guards(clause, panel_size)

    # Column-like tokens: identifiers compared to a number.
    for tok in re.findall(r"[A-Za-z_][A-Za-z0-9_]*(?=\s*[<>=])", clause):
        low = tok.lower()
        if low in SQL_WORDS or low in KNOWN_BARE:
            continue
        if not low.endswith(KNOWN_SUFFIXES):
            warns.append(f"column '{tok}' has no known suffix "
                         f"({', '.join(KNOWN_SUFFIXES)}); verify it exists in the consolidated data.")

    if issues:
        print(f"FAIL: {len(issues)} issue(s) in {path}")
        for i in issues:
            print(f"  - {i}")
        for w in warns:
            print(f"  (warn) {w}")
        return 1

    print(f"PASS: {path} clause looks valid.")
    for w in warns:
        print(f"  (warn) {w}")
    return 0


def _positive(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("the panel needs at least 1 voter")
    return number


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("config", help="filter_accept_results_llm*.yaml")
    parser.add_argument("--panel-size", type=_positive,
                        help="number of voters in the stage's panel (from validate_llm_groups.py)")
    args = parser.parse_args()
    sys.exit(main(args.config, args.panel_size))
