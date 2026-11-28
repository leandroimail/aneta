"""DOI-less papers go through acquisition, full-text prompts, consolidation and export."""
import json
from unittest.mock import Mock

import pymupdf
import pytest
import requests

from src.BibTex import write_bibtex
from src.CachePaths import paper_key
from src import DonwloadPapers as downloader
from src.ExportFinalResults import export_final_results
from src.FilterRelevantPapers import match_bibtex_entries
from src.GenerativeAI.LLMSelectPapersByFullTextAsync import build_fulltext_prompts
from src.GenerativeAI.LLMUtilExcel import consolidate_responses_by_doi, read_article_info
from src.PipelineReport import _pull_download
from src.Proceedings import matches_pdf


TITLE = "Enabling Self-Service BI on Document Stores"
ENTRY = {"ID": "Chouder/2017", "ENTRYTYPE": "inproceedings", "title": TITLE,
         "author": "Chouder, Mohamed and Rizzi, Stefano and Chalal, Rachid", "year": "2017",
         "series": "CEUR Workshop Proceedings", "volume": "1810"}
URL = "https://ceur-ws.org/Vol-1810/DOLAP_paper_23.pdf"


def make_pdf(heading, byline="Mohamed Chouder, Stefano Rizzi, Rachid Chalal", pages=2, ending="References"):
    with pymupdf.open() as doc:
        doc.new_page().insert_text((35, 70), f"{heading}\n{byline}\nAbstract\nEvidence used for classification.")
        for _ in range(pages - 1):
            doc.new_page().insert_text((35, 70), f"Results of the evaluation\n{ending}\n[1] Example.")
        return doc.tobytes()


@pytest.mark.parametrize(("heading", "byline", "pages", "ending"), [
    ("A different study", "Chouder and Rizzi", 2, "References"),
    (TITLE+" in health care", "Chouder and Rizzi", 2, "References"),
    (TITLE, "Authors with different names", 2, "References"),
    ("Unrelated paper\nReferences\n"+TITLE, "Chouder and Rizzi", 2, "References"),
    (TITLE, "Chouder and Rizzi", 1, ""),
    (TITLE, "Chouder and Rizzi", 2, "Beginning of methods"),
    ("Table of Contents\n"+TITLE, "Chouder and Rizzi", 2, "References"),
])
def test_wrong_or_partial_pdf_is_rejected(tmp_path, heading, byline, pages, ending):
    path = tmp_path/"candidate.pdf"
    path.write_bytes(make_pdf(heading, byline, pages, ending))
    assert matches_pdf(path, ENTRY) is False


def test_selected_paper_without_doi_reaches_fulltext_and_final_export(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH_DATA", str(tmp_path))
    monkeypatch.setenv("ANETA_CACHE_DIR", str(tmp_path/"cache"))
    monkeypatch.setenv("FOLDER_SAVE_PDF", "PDFs")
    wrong_url = "https://example.org/other.pdf"
    entry = dict(ENTRY, url=wrong_url)
    pdfs = tmp_path/"PDFs"
    bib = tmp_path/"selected.bib"
    write_bibtex(str(bib), [entry])
    document = make_pdf(TITLE)
    def get(url, **kwargs):
        response = Mock(spec=requests.Response)
        response.status_code, response.url = 200, url
        if url == "https://ceur-ws.org/Vol-1810/":
            response.content = f'<a href="DOLAP_paper_23.pdf"><span>{TITLE}</span></a>'.encode()
        else:
            assert url in (wrong_url, URL)
            response.headers = {"Content-Type": "application/pdf"}
            response.iter_content.return_value = [document if url == URL else make_pdf("Unrelated study")]
        return response
    monkeypatch.setattr(requests, "get", get)
    downloader.download_all_papers(str(bib), str(pdfs), max_workers=2)
    key = paper_key(entry)
    assert (pdfs/(key+".pdf")).read_bytes() == document
    assert URL in (pdfs/"downloaded_log.txt").read_text()
    assert (pdfs/"failed_log.txt").read_text() == ""
    assert _pull_download({"relevant_bib": str(bib), "pdfs": str(pdfs)}) == {
        "selecionados_com_doi": 0, "selecionados_sem_doi": 1, "com_pdf": 1, "sem_pdf": 0, "cobertura_pct": 100.0}
    monkeypatch.setattr(requests, "get", lambda *a, **kw: pytest.fail("repeat download"))
    downloader.download_all_papers(str(bib), str(pdfs), max_workers=1)
    papers, pending = build_fulltext_prompts(str(bib))
    assert pending == []
    assert [(p["id"], p["doi"], p["bibtex_id"]) for p in papers] == [(key, "", ENTRY["ID"])]
    assert "Evidence used for classification" in papers[0]["prompt"]
    output = tmp_path/"OUTPUTS"
    info = read_article_info(str(output/"select_bibs_fulltext.json"))
    votes = {"panel": [{"id": key, "_response_id": "'00001", "_provider": "panel", "_model": "test",
                         "is_relevant": {"answer": "yes"}}]}
    rows = consolidate_responses_by_doi(votes, info)
    assert rows[0]["doi"] == ""
    assert match_bibtex_entries(rows, [entry])[0] == [entry]
    results = output/"processed_responses"
    results.mkdir(exist_ok=True)
    (results/"final_papers.json").write_text(json.dumps(rows))
    write_bibtex(str(output/"final_papers.bib"), [entry])
    delivery = tmp_path/"export"
    export_final_results(str(delivery))
    assert (delivery/"pdfs"/(key+".pdf")).read_bytes() == document

    # A replaced document and a stale markdown must never be submitted on resume.
    (pdfs/(key+".pdf")).write_bytes(make_pdf("Another paper"))
    (pdfs/"markdowns").mkdir(exist_ok=True)
    (pdfs/"markdowns"/(key+".md")).write_text("Old OCR text")
    papers, pending = build_fulltext_prompts(str(bib))
    assert papers == []
    assert [p["id"] for p in pending] == [entry["ID"]]
