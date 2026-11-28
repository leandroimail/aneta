#!/usr/bin/env python3
"""Validate an Aneta search_config.yaml and optionally measure its SQL scope.

Usage:   python validate_search.py config/search_config.yaml
         python validate_search.py config/search_config.yaml --bib select_bibs.bib --audit scope.csv
Exit:    0 valid | 1 invalid | 2 file/parse error. WARN lines do not change the exit code.
"""
import argparse
import csv
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

try:
    import yaml
except ImportError:
    print("ERROR: PyYAML not installed. Resolve the interpreter via aneta-runner first.", file=sys.stderr)
    sys.exit(2)

KNOWN_BASES = ["arxiv", "science_direct", "spring_nature", "web_of_science", "ieee", "scopus", "acm"]
SEARCHABLE_BASES = [base for base in KNOWN_BASES if base != "acm"]
REPO_ROOT = Path(__file__).resolve().parents[4]
# The parser and the SQL check use Aneta's own modules from src/.
sys.path.insert(0, str(REPO_ROOT))


def _validate_scope(config: Path, bib: Path, audit: Path | None) -> bool:
    from src.BibTex import read_bibtex
    from src.Selection import pre_include_sql

    fields = ("title", "abstract", "keywords", "year", "publication", "jcr", "scimago")
    entries = read_bibtex(bib)
    if not entries:
        raise ValueError(f"No readable entries in {bib}")
    records = [{**dict.fromkeys(fields, ""), **entry, "scope_position": index}
               for index, entry in enumerate(entries)]
    initial_dir = Path.cwd()
    with TemporaryDirectory(prefix="aneta-sql-scope-") as scratch:
        folder = Path(scratch) / "config"
        folder.mkdir()
        shutil.copy2(config, folder / "search_config.yaml")
        try:
            os.chdir(scratch)
            kept = {row["scope_position"] for row in pre_include_sql(records)}
        finally:
            os.chdir(initial_dir)

    if audit:
        with audit.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(("posicao", "id", "doi", "titulo", "resumo_disponivel", "retido"))
            writer.writerows((i + 1, row["ID"], row.get("doi", ""), row.get("title", ""),
                              bool(row.get("abstract", "").strip()), i in kept)
                             for i, row in enumerate(entries))
    dropped = len(entries) - len(kept)
    print(f"Aneta SQL: {len(kept)}/{len(entries)} retained; {dropped} removed "
          f"({dropped / len(entries):.1%}).")
    return bool(kept)


def main(path: Path, bib: Path | None = None, audit: Path | None = None) -> int:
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

    issues, warnings = [], []
    enabled = [b for b in SEARCHABLE_BASES if data.get(b) is True]
    if data.get("corpus_parsifal") is True:
        enabled.append("corpus_parsifal")
        warnings.append("corpus_parsifal: records come from historical exports; "
                        "aneta --search does not query them.")
    if not enabled:
        issues.append("no source enabled (set at least one of "
                      f"{', '.join(SEARCHABLE_BASES)} or corpus_parsifal to true).")
    if data.get("acm") is True:
        warnings.append("acm is enabled but not API-supported (search will skip it).")

    for warning in warnings:
        print(f"WARN: {warning}")

    ss = data.get("search_string")
    if not isinstance(ss, str) or not ss.strip():
        issues.append("search_string: missing or empty.")
    else:
        from src.SeachDataBases.query_language import QueryParseError, parse_query

        try:
            parse_query(ss)
        except QueryParseError as error:
            issues.append(f"search_string: {error}")

    scope = data.get("filter_string")
    if not isinstance(scope, str) or not scope.strip():
        issues.append("filter_string: use a nonempty SQL predicate, or 'TRUE' for a baseline.")

    if issues:
        print(f"FAIL: {len(issues)} issue(s) in {path}")
        for i in issues:
            print(f"  - {i}")
        return 1

    if bib:
        try:
            if not _validate_scope(path, bib, audit):
                print("FAIL: the SQL scope retained no records.", file=sys.stderr)
                return 1
        except (OSError, ValueError, RuntimeError) as error:
            print(f"FAIL: cannot verify the SQL scope: {error}", file=sys.stderr)
            return 1
        except Exception as error:
            print(f"FAIL: Aneta rejected the scope filter: {error}", file=sys.stderr)
            return 1
    print(f"PASS: {path} valid. Enabled bases: {', '.join(enabled)}.")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--bib", type=Path, help="standardized Aneta BibTeX to use for the SQL check")
    parser.add_argument("--audit", type=Path, help="CSV of retained and removed records")
    args = parser.parse_args()
    if args.audit and not args.bib:
        parser.error("--audit requires --bib")
    sys.exit(main(args.config.resolve(), args.bib, args.audit))
