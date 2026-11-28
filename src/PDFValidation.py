"""Sinais de completude que podem ser conferidos no próprio PDF."""

import os
import re


_PAGE_RANGE = re.compile(r"\([12]\d{3}\)(\d{1,6})[-–—e](\d{1,6})$")
_ARTICLE_NUMBER = re.compile(r"\([12]\d{3}\)\s+e?\d{5,8}[ \t]*$", re.IGNORECASE | re.MULTILINE)
_ABSTRACT = re.compile(r"^\s*a\s*b\s*s\s*t\s*r\s*a\s*c\s*t\b", re.IGNORECASE | re.MULTILINE)
_INTRODUCTION = re.compile(r"^\s*(?:\d+(?:\.\d+)*[. \t]+)?introduction\b", re.IGNORECASE | re.MULTILINE)
_END_SECTION = re.compile(r"^\s*(?:\d+\.?[ \t]*)?(?:references|conclusions?)[ \t]*$",
                          re.IGNORECASE | re.MULTILINE)
_ELSEVIER_CHAPTER_DOI = re.compile(r"\b10\.1016/(?:b978-|bs\.)", re.IGNORECASE)
_CONTENTS_REFERENCES = re.compile(r"^references[ \t]*\n[ \t]*(\d{1,6})[ \t]*$",
                                 re.IGNORECASE | re.MULTILINE)
_NOTICE_HEADING = re.compile(
    r"^\s*(?:withdrawal notice\b|retraction (?:note|notice)\b|withdrawn\s*:|retracted article\s*:)",
    re.IGNORECASE | re.MULTILINE,
)
_NOTICE_TEXT = re.compile(
    r"(?:has been|is hereby)\s+(?:withdrawn|retracted)|correspondence regarding this retraction",
    re.IGNORECASE,
)
_SUPPLEMENT_START = re.compile(
    r"\A\s*(?:\d+\s+)?(?:supporting information|supplementary (?:material|information|appendix))\b",
    re.IGNORECASE,
)
_SUPPLEMENT_LABEL = re.compile(
    r"\((?:supporting information|supplementary material)\)|"
    r"^\s*(?:supporting information|supplementary material)\.?\s*$",
    re.IGNORECASE | re.MULTILINE,
)


def is_replacement_notice(text: str, page_count: int) -> bool:
    """Identifica avisos breves que substituem a íntegra no endereço da obra."""
    return (page_count <= 2 and bool(_NOTICE_HEADING.search(text[:2500]))
            and bool(_NOTICE_TEXT.search(" ".join(text.split()))))


def is_supplement_file(first_page_text: str) -> bool:
    """Identifica um anexo cujo cabeçalho indica material suplementar."""
    header = first_page_text[:1000]
    return bool(_SUPPLEMENT_START.search(header) or (
        _SUPPLEMENT_LABEL.search(header) and not (_ABSTRACT.search(header) or _INTRODUCTION.search(header))
    ))


def _has_elsevier_imprint(text: str) -> bool:
    compact = "".join(text.casefold().split())
    return "sciencedirect" in compact or "elsevier" in compact


def is_elsevier_first_page_preview(text: str, page_count: int) -> bool:
    """Identifica prévias de artigos e capítulos da Elsevier com uma só página."""
    if page_count != 1 or not _has_elsevier_imprint(text):
        return False
    chapter = _ELSEVIER_CHAPTER_DOI.search(text)
    if chapter:
        references = _CONTENTS_REFERENCES.search(text)
        page = text.strip().rsplit("\n", 1)[-1].strip()
        if references and page.isascii() and page.isdecimal() and int(references[1]) > int(page):
            return True
    if _END_SECTION.search(text):
        return False
    abstract = _ABSTRACT.search(text)
    return bool((chapter or abstract) and _INTRODUCTION.search(text)
                or abstract and _ARTICLE_NUMBER.search(text))


def elsevier_declared_page_count(first_page_text: str) -> int | None:
    """Lê a faixa de páginas do cabeçalho editorial da versão publicada."""
    if not _has_elsevier_imprint(first_page_text):
        return None
    for line in first_page_text.splitlines():
        match = _PAGE_RANGE.search("".join(line.split()))
        if match:
            first, last = map(int, match.groups())
            if 0 <= last - first < 500:
                return last - first + 1
    return None


def validate_pdf_file(file_path: str, expected_size: int | None = None, min_size_bytes: int = 1024) -> tuple[bool, str]:
    """Validate if a PDF file has the expected structure and size."""
    if not os.path.exists(file_path):
        return False, "Arquivo PDF não encontrado após download."

    file_size = os.path.getsize(file_path)
    if expected_size is not None and file_size != expected_size:
        return False, (
            f"Tamanho inconsistente: esperado {expected_size} bytes, obtido {file_size} bytes"
        )

    if file_size < min_size_bytes:
        return False, f"Arquivo muito pequeno para ser um PDF válido ({file_size} bytes)."

    try:
        with open(file_path, "rb") as pdf_file:
            header = pdf_file.read(5)
            if header != b"%PDF-":
                return False, "Assinatura PDF inválida."

            try:
                pdf_file.seek(-1024, os.SEEK_END)
            except OSError:
                pdf_file.seek(0, os.SEEK_END)
                pdf_file.seek(0)
            tail = pdf_file.read()
            if b"%%EOF" not in tail:
                return False, "Marcador %%EOF não encontrado no final do PDF."
    except OSError as exc:
        return False, f"Erro ao validar PDF: {exc}"

    try:
        import pymupdf

        with pymupdf.open(file_path, filetype="pdf") as document:
            if document.needs_pass or not document.page_count or document.is_repaired:
                return False, "PDF protegido, sem páginas ou com estrutura corrompida."
            first_page = document.load_page(0)
            document.load_page(document.page_count - 1)
            prefix_pages = 0
            first_text = first_page.get_text()
            if is_supplement_file(first_text):
                return False, "O PDF contém material suplementar da publicação."
            if is_replacement_notice(first_text, document.page_count):
                return False, "O PDF contém um aviso editorial de retirada no lugar do artigo."
            if is_elsevier_first_page_preview(first_text, document.page_count):
                return False, "O PDF contém só a primeira página da publicação da Elsevier."
            expected_pages = elsevier_declared_page_count(first_text)
            if expected_pages is None and document.page_count > 1:
                second_text = document.load_page(1).get_text()
                if is_replacement_notice(f"{first_text}\n{second_text}", document.page_count):
                    return False, "O PDF contém um aviso editorial de retirada no lugar do artigo."
                expected_pages = elsevier_declared_page_count(second_text)
                prefix_pages = int(expected_pages is not None)
            article_pages = document.page_count - prefix_pages
            if expected_pages is not None and article_pages < expected_pages:
                return False, f"PDF parcial: {article_pages} de {expected_pages} páginas declaradas."
    except (OSError, RuntimeError, ValueError) as exc:
        return False, f"Não foi possível abrir o PDF: {exc}"

    return True, f"PDF válido ({file_size} bytes)."
