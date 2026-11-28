"""Storage paths and identifiers shared by the pipeline."""
import os
from pathlib import Path
from urllib.parse import quote


def cache_root():
    return Path(os.getenv("ANETA_CACHE_DIR") or "~/.cache/aneta").expanduser()


def doi_key(doi):
    return doi.strip().lower().removeprefix("https://doi.org/").removeprefix("http://doi.org/")


def doi_filename(doi):
    # Historical filenames preserve case, including percent-encoded characters.
    return quote(doi.replace("https://doi.org/", "").replace("http://doi.org/", "").strip(), safe="")


def paper_key(entry):
    """Identify a local full text without writing a synthetic DOI into the citation."""
    doi = (entry.get("doi") or entry.get("DOI") or "").strip()
    if doi:
        return doi
    bib_id = entry.get("ID") or entry.get("_source_bibtex_id")
    if not bib_id:
        return ""
    if "arxiv.org/" in (entry.get("url") or "").lower():
        return bib_id  # historical arXiv storage
    from hashlib import sha256
    title = (entry.get("title") or entry.get("article_title") or "").strip()
    return "bib-" + sha256((bib_id + "\0" + title).encode()).hexdigest()
