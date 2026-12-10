import re
from types import SimpleNamespace
from unittest.mock import MagicMock

import pymupdf
import pytest

from src import DonwloadPapers as downloader
from src.DonwloadPapers import _pdf_candidates, extract_pdf_from_html, validate_pdf_file
from src.PDFValidation import elsevier_declared_page_count, is_elsevier_first_page_preview, is_supplement_file
from src.PdfCache import PdfCache


def test_rejects_malformed_file_with_pdf_header_and_footer(tmp_path):
    path = tmp_path / "false.pdf"
    path.write_bytes(b"%PDF-1.7\n" + b"not a PDF object\n" * 100 + b"%%EOF\n")
    assert not validate_pdf_file(str(path))[0]


def test_accepts_a_pdf_with_readable_page_objects(tmp_path):
    path = tmp_path / "valid.pdf"
    with pymupdf.open() as document:
        document.new_page().insert_text((60, 80), "A valid scholarly paper. " * 80)
        document.save(path)
    assert validate_pdf_file(str(path), min_size_bytes=0)[0]


def test_rejects_pdf_preview_shorter_than_publisher_page_range(tmp_path):
    path = tmp_path / "preview.pdf"
    with pymupdf.open() as document:
        document.new_page().insert_text(
            (60, 80), "Future Generation Computer Systems 98 (2019) 238-251\nScienceDirect"
        )
        document.save(path)
    valid, reason = validate_pdf_file(str(path), min_size_bytes=0)
    assert not valid
    assert "1 de 14" in reason


def test_does_not_count_repository_cover_as_an_article_page(tmp_path):
    path = tmp_path / "cover-and-preview.pdf"
    with pymupdf.open() as document:
        document.new_page().insert_text((60, 80), "Repository cover")
        document.new_page().insert_text((60, 80), "Journal 98 (2019) 12-13\nScienceDirect")
        document.save(path)
    valid, reason = validate_pdf_file(str(path), min_size_bytes=0)
    assert not valid
    assert "1 de 2" in reason


def test_rejects_an_editorial_notice_in_place_of_the_article(tmp_path):
    path = tmp_path / "notice.pdf"
    with pymupdf.open() as document:
        document.new_page().insert_text((60, 80), "Repository cover")
        document.new_page().insert_text(
            (60, 80), "WITHDRAWN: A scientific article\nThis article has been\nwithdrawn by the publisher."
        )
        document.save(path)
    valid, reason = validate_pdf_file(str(path), min_size_bytes=0)
    assert not valid
    assert "aviso editorial" in reason


def test_distinguishes_publisher_supplement_from_article_front_matter():
    assert is_supplement_file("1\nSupporting Information.\nTables and references.")
    assert is_supplement_file("Article title (Supporting Information)\nFigure S1")
    assert not is_supplement_file("Article title\nAbstract\nFull study\nSupporting Information\nOnline")


def test_reads_elsevier_page_range_at_the_foot_of_the_first_page():
    text = "Heading\n" + "Introduction\n" * 20 + "b i o s y s t e m s 1 5 7 ( 2 0 1 7 ) 1 0 9 e1 2 1\nScienceDirect"

    assert elsevier_declared_page_count(text) == 13


def test_detects_article_number_preview_and_accepts_one_page_editorial():
    preview = "Data Engineering 129 (2020) 101836\nScienceDirect\nA B S T R A C T\nExample\n1. Introduction\nExcerpt"
    editorial = "ScienceDirect\nMessage from the Editor\nAn editorial of one page."

    assert is_elsevier_first_page_preview(preview, 1)
    assert not is_elsevier_first_page_preview(preview, 2)
    assert not is_elsevier_first_page_preview(editorial, 1)


def test_article_number_preview_can_end_with_the_abstract():
    preview = "ScienceDirect\nA B S T R A C T\nExcerpt\nExample Journal 55 (2023) 100756\nElsevier"
    complete = preview.replace("Excerpt", "Study text\nReferences\nAuthor, 2023")

    assert is_elsevier_first_page_preview(preview, 1)
    assert not is_elsevier_first_page_preview(complete, 1)


def test_elsevier_chapter_preview_contains_only_the_introduction():
    preview = "CHAPTER\n9.1 INTRODUCTION\nText excerpt\nDOI: 10.1016/B978-0-00-000000-0.00012-3\nElsevier\n251"
    complete = preview.replace("Text excerpt", "Complete text\nReferences\nAuthor, 2020")

    assert is_elsevier_first_page_preview(preview, 1)
    assert not is_elsevier_first_page_preview(complete, 1)


def test_elsevier_chapter_preview_has_references_on_a_later_page():
    preview = "CHAPTER SEVEN\nContents\n1. Introduction\n165\nReferences\n185\n1. Introduction\nText excerpt\n"
    preview += "Elsevier\nhttps://doi.org/10.1016/bs.book.2020.01.001\n165"

    assert is_elsevier_first_page_preview(preview, 1)
    assert not is_elsevier_first_page_preview(preview, 22)


def test_springer_candidates_are_for_the_requested_doi():
    doi = "10.1007/978-3-030-30952-7_42"
    expected = f"https://link.springer.com/content/pdf/{doi}.pdf"
    wrong_pdf = "https://link.springer.com/content/pdf/10.1007/978-3-030-30952-7.pdf"
    page = SimpleNamespace(
        url=f"https://link.springer.com/chapter/{doi}",
        eval_on_selector_all=lambda selector, _: {
            'meta[name="citation_pdf_url"]': [wrong_pdf],
            'meta[name="citation_pdf_url"], a[href]': [
                wrong_pdf, "https://static-content.springer-cdn.net/supplement.pdf", expected + "?pdf=button",
            ],
            "a[href]": ["https://static-content.springer-cdn.net/supplement.pdf", wrong_pdf,
                        expected + "?pdf=button"],
            "iframe": [wrong_pdf],
        }.get(selector, []),
    )
    result = _pdf_candidates(page, doi)
    assert result == [expected, expected + "?pdf=button"]


def test_springer_html_does_not_follow_related_works():
    doi = "10.1007/s11192-022-04266-0"
    landing = f"https://link.springer.com/article/{doi}"
    html = '<a href="/content/pdf/10.1007/unrelated.pdf">Other paper</a>'
    assert extract_pdf_from_html(landing, html) == f"https://link.springer.com/content/pdf/{doi}.pdf"


def test_repository_follows_a_pdf_for_the_requested_handle():
    landing = "https://open.metu.edu.tr/handle/11511/49299"
    guide = '<a href="/bitstream/handle/11511/92036/Upload%20Guide.pdf">Guide</a>'
    paper = '<a href="/bitstream/handle/11511/49299/Article.pdf">Article</a>'

    assert extract_pdf_from_html(landing, guide) is None
    assert extract_pdf_from_html(landing, guide + paper) == (
        "https://open.metu.edu.tr/bitstream/handle/11511/49299/Article.pdf"
    )


@pytest.mark.parametrize("source", [
    "https://link.springer.com/content/pdf/10.1007/s11192-022-04266-0.pdf",
    "http://link.springer.com/content/pdf/10.1007/s11192-022-04266-0",
])
def test_springer_download_uses_http_content_negotiation(monkeypatch, tmp_path, source):
    url = "https://link.springer.com/content/pdf/10.1007/s11192-022-04266-0.pdf"
    path = str(tmp_path / "article.pdf")
    response = MagicMock(status_code=200, headers={"Content-Type": "application/pdf"})
    response.__enter__.return_value = response
    request = MagicMock(return_value=response)
    save = MagicMock(return_value=True)
    monkeypatch.setattr(downloader.requests, "get", request)
    monkeypatch.setattr(downloader, "_save_response_content", save)

    assert downloader.download_pdf_url(source, path)
    request.assert_called_once_with(url, headers={"Accept": "application/pdf, */*;q=0.8"},
                                    stream=True, timeout=20)
    save.assert_called_once_with(response, path, skip_validation=False)


def test_doi_download_retries_an_invalid_existing_file(monkeypatch, tmp_path):
    doi = "10.1007/s11192-022-04266-0"
    cached = tmp_path / (downloader.sanitize_filename(doi) + ".pdf")
    cached.write_bytes(b"<!DOCTYPE html><title>Access denied</title>")
    retry = MagicMock(return_value=True)
    monkeypatch.setattr(downloader, "download_pdf_url", retry)
    url = "https://link.springer.com/content/pdf/" + doi + ".pdf"

    assert downloader.download_doi_entry(
        {"doi": doi, "url_pdf": url}, str(tmp_path), {"downloaded": [], "failed": []}, [])
    retry.assert_called_once_with(url, str(cached), skip_validation=False)
    archived = list(tmp_path.glob("pdf-invalido-*/*.pdf"))
    assert len(archived) == 1
    assert archived[0].read_bytes() == b"<!DOCTYPE html><title>Access denied</title>"


def test_cdp_unavailable_keeps_unresolved_downloads(monkeypatch, tmp_path):
    entries = [{"doi": "10.1007/s11192-022-04266-0"}]
    monkeypatch.setattr(downloader, "_find_chrome", lambda: None)

    assert downloader.batch_download_cdp(entries, str(tmp_path), {}) == entries


def test_cdp_parallel_preserves_pending_entries_after_profile_failure(monkeypatch, tmp_path):
    entries = [{"doi": f"10.1007/example-{index}"} for index in range(5)]
    monkeypatch.setenv("DOWNLOAD_CDP_CONCURRENT", "3")

    def download_profile(batch, pdf_dir, logs, skip_validation, port, assisted):
        assert port == 0
        assert not assisted
        if batch[0] is entries[1]:
            raise RuntimeError("browser profile failed")
        return batch[1:]

    monkeypatch.setattr(downloader, "_download_cdp_profile", download_profile)

    assert downloader.batch_download_cdp(entries, str(tmp_path), {}) == [entries[1], entries[3], entries[4]]


def test_bibtex_escaped_doi_is_unescaped_in_requests(monkeypatch, tmp_path):
    original = r"10.1007/978-3-030-30952-7\_42"
    canonical = "10.1007/978-3-030-30952-7_42"
    resolve = MagicMock(return_value=MagicMock(status_code=404, headers={}, url=""))
    monkeypatch.setattr(downloader.requests, "get", resolve)
    crossref = MagicMock(return_value="https://example.org/content.pdf")
    monkeypatch.setattr(downloader, "get_crossref_pdf_link", crossref)
    download = MagicMock(return_value=True)
    monkeypatch.setattr(downloader, "download_pdf_url", download)

    assert downloader.download_doi_entry({"doi": original}, str(tmp_path), {"downloaded": []}, [])

    assert resolve.call_args.args[0] == "https://doi.org/" + canonical
    crossref.assert_called_once_with(canonical)
    download.assert_called_once_with("https://example.org/content.pdf",
                                     str(tmp_path / (downloader.sanitize_filename(original) + ".pdf")),
                                     skip_validation=False)


def _write_pdf(path, *pages, **save_options):
    with pymupdf.open() as document:
        for text in pages:
            document.new_page().insert_text((60, 80), text)
        document.set_metadata({"title": "padding " * 200})
        document.save(path, **save_options)
    return path


PREVIEW_TEXT = "Journal 98 (2019) 238-251\nScienceDirect"


def test_rejects_password_protected_pdf(tmp_path):
    path = _write_pdf(tmp_path / "protected.pdf", "Full paper",
                      encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="user")
    valid, reason = validate_pdf_file(str(path))
    assert not valid
    assert "protegido" in reason


def test_rejects_pdf_that_needs_structural_repair(tmp_path):
    path = _write_pdf(tmp_path / "source.pdf", "Full paper")
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(re.sub(rb"startxref\s+\d+", b"startxref\n999999", path.read_bytes()))
    valid, reason = validate_pdf_file(str(broken))
    assert not valid
    assert "corrompida" in reason


def test_cache_restore_discards_an_invalid_cached_pdf(monkeypatch, tmp_path):
    monkeypatch.setenv("ANETA_CACHE_DIR", str(tmp_path / "cache"))
    review = tmp_path / "review"
    review.mkdir()
    preview = _write_pdf(tmp_path / "preview.pdf", PREVIEW_TEXT)
    article = _write_pdf(tmp_path / "article.pdf", "Full paper")
    PdfCache().store("10.1/preview", preview, pin=True)
    PdfCache().store("10.1/article", article, pin=True)

    downloader._cache_pdfs([{"doi": "10.1/preview"}, {"doi": "10.1/article"}], str(review))

    assert not (review / (downloader.sanitize_filename("10.1/preview") + ".pdf")).exists()
    assert (review / (downloader.sanitize_filename("10.1/article") + ".pdf")).read_bytes() == article.read_bytes()


def test_cache_does_not_store_an_invalid_pdf(monkeypatch, tmp_path):
    monkeypatch.setenv("ANETA_CACHE_DIR", str(tmp_path / "cache"))
    doi = "10.1/preview"
    review = tmp_path / "review"
    review.mkdir()
    _write_pdf(review / (downloader.sanitize_filename(doi) + ".pdf"), PREVIEW_TEXT)

    downloader._cache_pdfs([{"doi": doi}], str(review), store=True)

    assert not PdfCache().restore(doi, tmp_path / "restored.pdf")


def test_assisted_mode_retries_an_invalid_existing_pdf(monkeypatch, tmp_path):
    monkeypatch.setenv("ANETA_CACHE_DIR", str(tmp_path / "cache"))
    doi = "10.1/preview"
    pdf_dir = tmp_path / "pdfs"
    pdf_dir.mkdir()
    pdf_path = _write_pdf(pdf_dir / (downloader.sanitize_filename(doi) + ".pdf"), PREVIEW_TEXT)
    bib = tmp_path / "papers.bib"
    bib.write_text("@article{a1,\n title={Paper},\n doi={%s}\n}\n" % doi, encoding="utf-8")
    received = []
    monkeypatch.setattr("builtins.input", lambda _: "s")
    monkeypatch.setattr(downloader, "batch_download_cdp",
                        lambda entries, *args, **kwargs: received.extend(entries) or entries)

    assert downloader.download_assisted(str(bib), str(pdf_dir))

    assert [entry["doi"] for entry in received] == [doi]
    assert not pdf_path.exists()
    assert len(list(pdf_dir.glob("pdf-invalido-*/*.pdf"))) == 1


ELSEVIER_REDIRECT_PAGE = (
    "<html><head><title>Redirecting</title>"
    "<meta HTTP-EQUIV=\"REFRESH\" content=\"2; url='/retrieve/articleSelectSinglePerm?"
    "Redirect=https%3A%2F%2Fwww.sciencedirect.com%2Fscience%2Farticle%2Fpii%2FS1&amp;key=abc'\"/>"
    "</head><body><table><tr><td></td></tr></table></body></html>"
)


def _markdown_fallback(monkeypatch, tmp_path, pages):
    """Roda só a etapa final (HTML para Markdown) com respostas HTTP simuladas por URL."""
    requested = []

    def fake_get(url, **kwargs):
        requested.append(url)
        status, text = pages[url]
        return SimpleNamespace(status_code=status, text=text, url=url)

    monkeypatch.setattr(downloader.requests, "get", fake_get)
    # A etapa do Markdown só roda depois do PyPaperBot; o módulo falso não baixa nada.
    monkeypatch.setitem(downloader.sys.modules, "PyPaperBot",
                        SimpleNamespace(__main__=SimpleNamespace(main=lambda: None)))
    monkeypatch.setattr(downloader, "load_config", lambda: {
        "enable_PyPaperBot_download": True, "enable_save_md_to_lost_papers": True})
    logs = {"downloaded": [], "failed": [], "markdown_saved": []}
    downloader.batch_download_pypaperbot([{"doi": "10.1016/j.example.2021.1"}], str(tmp_path), logs)
    return requested, logs, list((tmp_path / "markdown").glob("*.md")) if (tmp_path / "markdown").exists() else []


def test_meta_refresh_target_resolves_relative_url_and_entities():
    target = downloader._meta_refresh_target("https://linkinghub.elsevier.com/retrieve/pii/S1", ELSEVIER_REDIRECT_PAGE)
    assert target == ("https://linkinghub.elsevier.com/retrieve/articleSelectSinglePerm?"
                      "Redirect=https%3A%2F%2Fwww.sciencedirect.com%2Fscience%2Farticle%2Fpii%2FS1&key=abc")
    assert downloader._meta_refresh_target("https://example.org", "<html><body>Article</body></html>") is None


def test_markdown_fallback_does_not_save_a_redirect_page(monkeypatch, tmp_path):
    doi_url = "https://doi.org/10.1016/j.example.2021.1"
    target = downloader._meta_refresh_target(doi_url, ELSEVIER_REDIRECT_PAGE)
    requested, logs, saved = _markdown_fallback(monkeypatch, tmp_path, {
        doi_url: (200, ELSEVIER_REDIRECT_PAGE),
        target: (200, ELSEVIER_REDIRECT_PAGE.replace("REFRESH", "X-NONE")),
    })
    assert requested == [doi_url, target]
    assert saved == []
    assert logs["markdown_saved"] == []
    assert "HTML sem texto de artigo" in logs["failed"][0]


def test_markdown_fallback_follows_meta_refresh_to_the_article(monkeypatch, tmp_path):
    doi_url = "https://doi.org/10.1016/j.example.2021.1"
    target = downloader._meta_refresh_target(doi_url, ELSEVIER_REDIRECT_PAGE)
    article = "<html><body><h1>Schema matching</h1><p>" + "full text sentence " * 200 + "</p></body></html>"
    requested, logs, saved = _markdown_fallback(monkeypatch, tmp_path, {
        doi_url: (200, ELSEVIER_REDIRECT_PAGE), target: (200, article)})
    assert requested == [doi_url, target]
    assert len(saved) == 1
    assert "# Schema matching" in saved[0].read_text(encoding="utf-8")
    assert len(logs["markdown_saved"]) == 1 and logs["failed"] == []


def test_markdown_fallback_reports_a_blocked_redirect_target(monkeypatch, tmp_path):
    doi_url = "https://doi.org/10.1016/j.example.2021.1"
    target = downloader._meta_refresh_target(doi_url, ELSEVIER_REDIRECT_PAGE)
    _, logs, saved = _markdown_fallback(monkeypatch, tmp_path, {
        doi_url: (200, ELSEVIER_REDIRECT_PAGE), target: (403, "<title>ScienceDirect</title>")})
    assert saved == []
    assert len(logs["failed"]) == 1


def test_find_chrome_checks_windows_install_folders(monkeypatch, tmp_path):
    chrome = tmp_path / "Google" / "Chrome" / "Application" / "chrome.exe"
    chrome.parent.mkdir(parents=True)
    chrome.write_bytes(b"")
    monkeypatch.setenv("PROGRAMFILES", str(tmp_path))
    monkeypatch.setattr("shutil.which", lambda name: None)
    monkeypatch.setattr(downloader.os.path, "exists", lambda path: path == str(chrome))
    assert downloader._find_chrome() == str(chrome)
