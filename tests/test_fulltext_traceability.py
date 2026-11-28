"""Rastreabilidade do full-text: chave BibTeX verificada e respostas obsoletas (offline)."""
import asyncio
import json
import os
from types import SimpleNamespace

from src.FilterRelevantPapers import match_bibtex_entries
from src.GenerativeAI import LLMSelectPapersByFullTextAsync as fulltext
from src.GenerativeAI.LLMUtilExcel import (
    consolidate_responses_by_doi,
    flatten_json_response,
    read_article_info,
    read_raw_responses,
)


def _article_info(tmp_path):
    path = tmp_path / "select_bibs_fulltext.json"
    path.write_text(json.dumps([
        {"id": "10.1/a", "doi": "10.1/a", "title": "A", "position": 1, "bibtex_id": "a1",
         "text_sha256": "hash-a"},
        {"id": "10.1/b", "doi": "10.1/b", "title": "B", "position": 2, "bibtex_id": "b1",
         "text_sha256": "hash-b"},
    ]), encoding="utf-8")
    return read_article_info(str(path))


def test_bibtex_key_is_verified_by_response_position(tmp_path):
    articles = _article_info(tmp_path)

    verified = flatten_json_response({"_response_id": "'00002", "id": "10.1/b"}, articles)
    wrong_doi = flatten_json_response({"_response_id": "'00001", "id": "10.1/b"}, articles)

    assert verified["_source_bibtex_id"] == "b1"
    assert verified["text_sha256"] == "hash-b"
    assert "_source_bibtex_id" not in wrong_doi
    assert "text_sha256" not in wrong_doi


def test_verified_key_selects_the_screened_entry_among_duplicate_dois(tmp_path):
    articles = _article_info(tmp_path)
    responses = {"llm": [
        {"_response_id": "'00002", "_provider": "llm", "_model": "m", "id": "10.1/b",
         "is_relevant": {"answer": "yes"}},
    ]}
    consolidated = consolidate_responses_by_doi(responses, articles)
    entries = [{"ID": "duplicate", "doi": "10.1/b"}, {"ID": "b1", "doi": "10.1/b"}]

    matches, stats = match_bibtex_entries(consolidated, entries)

    assert consolidated[0]["_source_bibtex_id"] == "b1"
    assert matches == [entries[1]]
    assert stats.matched_id == 1


def test_record_without_verified_key_falls_back_to_doi():
    entries = [{"ID": "a1", "doi": "10.1/a"}]

    matches, stats = match_bibtex_entries([{"_source_bibtex_id": None, "doi": "10.1/a"}], entries)

    assert matches == entries
    assert stats.matched_doi == 1


def _write_raw(path, doi):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"id": doi, "is_relevant": {"answer": "yes"}}), encoding="utf-8")


def test_processed_json_older_than_raw_response_is_parsed_again(tmp_path):
    raw_dir = tmp_path / "OUTPUTS" / "raw_responses_fulltext"
    raw = raw_dir / "llm" / "response_2_llm_model_raw.txt"
    processed = (tmp_path / "OUTPUTS" / "processed_responses" / "final_json_raw_responses_fulltext"
                 / "llm" / "model" / "response_2_llm_model.json")
    _write_raw(raw, "10.1/new")
    processed.parent.mkdir(parents=True)
    processed.write_text(json.dumps({"id": "10.1/old"}), encoding="utf-8")
    os.utime(processed, (1, 1))

    assert read_raw_responses(str(raw_dir))["llm"][0]["id"] == "10.1/new"

    processed.write_text(json.dumps({"id": "10.1/cached"}), encoding="utf-8")
    assert read_raw_responses(str(raw_dir))["llm"][0]["id"] == "10.1/cached"


def test_changed_text_reclassifies_only_verified_stale_responses(tmp_path, monkeypatch):
    out_dir = tmp_path / "llm"
    papers = [{"idx": i, "doi": f"10.1/{i}", "prompt": f"p{i}", "text_sha256": f"new-{i}"}
              for i in range(3)]
    for paper in papers:
        _write_raw(out_dir / f"response_{paper['idx'] + 1}_llm_m_raw.txt", paper["doi"])
    # 0: texto mudou; 1: resposta anterior ao registro de hash; 2: texto igual.
    (out_dir / fulltext.TEXT_HASHES_FILE).write_text(json.dumps({
        "response_1_llm_m_raw.txt": "old-0", "response_3_llm_m_raw.txt": "new-2",
    }), encoding="utf-8")
    called = []

    async def classify(article, client):
        called.append(article.sequence)
        article.raw_response = json.dumps({"id": papers[article.sequence]["doi"], "new": True})

    monkeypatch.setattr(fulltext, "process_article_async", classify)
    cfg = SimpleNamespace(rate_limit=1000, max_concurrent=1, name="llm", model_name="m", overwrite=False)

    asyncio.run(fulltext._process_papers_for_client(cfg, None, papers, str(tmp_path)))

    assert called == [0]
    assert json.loads((out_dir / "response_1_llm_m_raw.txt").read_text())["new"] is True
    assert (out_dir / "response_1_llm_m_raw.txt.stale").exists()
    hashes = json.loads((out_dir / fulltext.TEXT_HASHES_FILE).read_text())
    assert hashes == {"response_1_llm_m_raw.txt": "new-0", "response_3_llm_m_raw.txt": "new-2"}
