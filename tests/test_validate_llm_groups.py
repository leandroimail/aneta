"""Testes do validador de painéis da skill slr-llm-config (offline, sem chaves reais)."""
import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / ".agents/skills/slr-llm-config/scripts/validate_llm_groups.py"


@pytest.fixture
def validator(tmp_path, monkeypatch):
    # O script carrega .conf e config/.env da pasta atual: aqui, uma pasta vazia.
    monkeypatch.chdir(tmp_path)
    spec = importlib.util.spec_from_file_location("validate_llm_groups", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _votes(raw_dir, name):
    folder = raw_dir / name
    folder.mkdir(parents=True)
    (folder / f"response_1_{name}_model_raw.txt").write_text("{}", encoding="utf-8")


def test_foreign_vote_folders_lists_only_llms_outside_the_panel(validator, tmp_path):
    raw_dir = tmp_path / "raw_responses"
    for name in ("openai-luna", "pi-glm", "pi-minimax"):
        _votes(raw_dir, name)
    (raw_dir / "empty-folder").mkdir()

    assert validator.foreign_vote_folders(str(raw_dir), ["openai-luna", "google-flash"]) == ["pi-glm", "pi-minimax"]
    assert validator.foreign_vote_folders(str(tmp_path / "missing"), ["openai-luna"]) == []


def test_main_warns_about_votes_from_another_panel(validator, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PATH_DATA", str(tmp_path / ".data"))
    for name, value in {"LLM_CLIENTS_ABSTRACT": "luna,flash", "LLM_LUNA_PROVIDER": "openai",
                        "LLM_LUNA_MODEL": "model-a", "LLM_LUNA_API_KEY": "test-only",
                        "LLM_FLASH_PROVIDER": "openai", "LLM_FLASH_MODEL": "model-b",
                        "LLM_FLASH_API_KEY": "test-only"}.items():
        monkeypatch.setenv(name, value)
    raw_dir = tmp_path / ".data/OUTPUTS/raw_responses"
    _votes(raw_dir, "luna")
    _votes(raw_dir, "pi-deepseek")

    assert validator.main(["ABSTRACT"]) == 0
    output = capsys.readouterr().out
    assert "[ABSTRACT] 2 client(s) resolved" in output
    assert "votes from LLMs outside this panel: pi-deepseek." in output
    assert "test-only" not in output
