"""Testes do validador da cláusula de inclusão da skill slr-inclusion-criteria (offline)."""
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / ".agents/skills/slr-inclusion-criteria/scripts/validate_filter.py"
CLAUSE = ("((is_relevant_yes_percent >= 65 AND total_responses >= {votes}) AND "
          "(principal_research_question_yes_percent >= 65 AND principal_research_question_total_count >= {votes}))")


def _run(tmp_path, clause, *args):
    path = tmp_path / "filter.yaml"
    path.write_text(f"filter: >\n  {clause}\n", encoding="utf-8")
    return subprocess.run([sys.executable, str(SCRIPT), str(path), *args],
                          capture_output=True, text=True, timeout=60)


def test_clause_without_panel_size_passes(tmp_path):
    result = _run(tmp_path, CLAUSE.format(votes=4))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PASS" in result.stdout


def test_guard_within_the_panel_passes(tmp_path):
    result = _run(tmp_path, CLAUSE.format(votes=3), "--panel-size", "3")
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("clause", [CLAUSE.format(votes=4), "is_relevant_yes_percent >= 65 AND total_responses > 3"])
def test_guard_larger_than_the_panel_fails(tmp_path, clause):
    result = _run(tmp_path, clause, "--panel-size", "3")
    assert result.returncode == 1
    assert "needs 4 votes, but the panel has 3 voters" in result.stdout


def test_missing_vote_guard_is_a_warning(tmp_path):
    result = _run(tmp_path, "is_relevant_yes_percent >= 65", "--panel-size", "3")
    assert result.returncode == 0
    assert "no minimum-votes guard" in result.stdout


@pytest.mark.parametrize("size", ["0", "three"])
def test_invalid_panel_size_is_rejected(tmp_path, size):
    result = _run(tmp_path, CLAUSE.format(votes=2), "--panel-size", size)
    assert result.returncode == 2
