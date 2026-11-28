"""Testes do validador de search_config.yaml da skill slr-search-strategy (offline)."""
import csv
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

SCRIPT = Path(__file__).resolve().parents[1] / ".agents/skills/slr-search-strategy/scripts/validate_search.py"
SEARCH = '("knowledge graph" OR "ontology") AND ("data integration")'
SCOPE = "year >= 2020 AND lower(concat_ws(' ', title, abstract, keywords)) LIKE '%knowledge graph%'"


def _config(tmp_path, **values):
    data = {"ieee": True, "search_string": SEARCH, "filter_string": SCOPE, **values}
    path = tmp_path / "search_config.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def _run(tmp_path, *args):
    # Executa fora da raiz do projeto: o script precisa achar src/ sozinho.
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], cwd=tmp_path,
                          capture_output=True, text=True, timeout=120)


@pytest.fixture
def bib(tmp_path):
    path = tmp_path / "select_bibs.bib"
    path.write_text(
        "@article{a1,\n title={Knowledge graph for integration},\n abstract={Study},\n year={2022}\n}\n"
        "@article{a2,\n title={Unrelated topic},\n year={2022}\n}\n"
        "@article{a3,\n title={Knowledge graph history},\n abstract={Old},\n year={2010}\n}\n",
        encoding="utf-8")
    return path


def test_valid_config_passes(tmp_path):
    result = _run(tmp_path, _config(tmp_path))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PASS" in result.stdout


@pytest.mark.parametrize("values, message", [
    ({"search_string": '("knowledge graph" OR "ontology"'}, "search_string:"),
    ({"filter_string": " "}, "filter_string:"),
    ({"ieee": False, "acm": True}, "no source enabled"),
])
def test_invalid_config_fails(tmp_path, values, message):
    result = _run(tmp_path, _config(tmp_path, **values))
    assert result.returncode == 1
    assert message in result.stdout


def test_acm_is_reported_as_a_warning(tmp_path):
    result = _run(tmp_path, _config(tmp_path, acm=True))
    assert result.returncode == 0
    assert "WARN: acm" in result.stdout


def test_corpus_parsifal_counts_as_a_source_without_bib(tmp_path):
    result = _run(tmp_path, _config(tmp_path, ieee=False, corpus_parsifal=True))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "WARN: corpus_parsifal" in result.stdout


def test_scope_audit_lists_retained_and_removed_records(tmp_path, bib):
    audit = tmp_path / "scope.csv"

    result = _run(tmp_path, _config(tmp_path), "--bib", bib, "--audit", audit)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "1/3 retained; 2 removed" in result.stdout
    with audit.open(encoding="utf-8") as stream:
        rows = {row["id"]: row for row in csv.DictReader(stream)}
    assert [rows[key]["retido"] for key in ("a1", "a2", "a3")] == ["True", "False", "False"]
    assert rows["a2"]["resumo_disponivel"] == "False"


def test_scope_that_retains_nothing_fails(tmp_path, bib):
    config = _config(tmp_path, filter_string="lower(title) LIKE '%missing term%'")
    result = _run(tmp_path, config, "--bib", bib)
    assert result.returncode == 1
    assert "retained no records" in result.stderr


@pytest.mark.parametrize("content, warned", [("survey\n", True), ("\n  \n", False)])
def test_selection_word_lists_are_reported(tmp_path, content, warned):
    (tmp_path / "exclude.txt").write_text(content, encoding="utf-8")
    (tmp_path / ".conf").write_text('PATH_EXLUDE_FILE="exclude.txt"\nPATH_INCLUDE_FILE=""\n', encoding="utf-8")

    result = _run(tmp_path, _config(tmp_path))

    assert result.returncode == 0, result.stdout + result.stderr
    assert ("WARN: PATH_EXLUDE_FILE (exclude.txt) is not empty" in result.stdout) is warned


def test_audit_requires_bib(tmp_path):
    result = _run(tmp_path, _config(tmp_path), "--audit", tmp_path / "scope.csv")
    assert result.returncode == 2
    assert "--audit requires --bib" in result.stderr
