"""Find full-text locations for selected BibTeX records with no registered DOI."""

import os
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup
import pymupdf
import requests

from src.PDFValidation import validate_pdf_file
from src.BibliographicIdentity import json_get, surnames, title_matches, words, year_of


def locations(entry):
    for field in ("url_pdf", "url"):
        if url := entry.get(field):
            yield url.strip("{} ")
    venue = " ".join(entry.get(k, "") for k in ("publication", "booktitle", "series", "journal", "publisher"))
    volume = entry.get("volume", "").strip("{} ")
    if "ceur" in venue.lower() and re.fullmatch(r"\d{1,5}", volume):
        try:
            url = f"https://ceur-ws.org/Vol-{volume}/"
            response = requests.get(url, timeout=12)
            response.raise_for_status()
            soup = BeautifulSoup(response.content, "html.parser")
            for link in soup.find_all("a", href=True):
                if title_matches(entry, link.get_text(" ", strip=True)):
                    yield urljoin(response.url, link["href"])
        except requests.RequestException:
            pass
    params = {"search": entry["title"].strip("{} "), "per_page": 10}
    if api_key := os.getenv("OPENALEX_API_KEY"):
        params["api_key"] = api_key
    for work in json_get("https://api.openalex.org/works", **params).get("results", []):
        if not title_matches(entry, work.get("display_name")):
            continue
        year = year_of(entry.get("year"))
        if year and work.get("publication_year") and abs(year - work["publication_year"]) > 1:
            continue
        for location in work.get("locations", []):
            for field in ("pdf_url", "landing_page_url"):
                if url := location.get(field):
                    yield url
    # DBLP indexes the electronic edition in conference proceedings.
    data = json_get("https://dblp.org/search/publ/api", q=entry["title"], format="json", h=10)
    for hit in data.get("result", {}).get("hits", {}).get("hit", []):
        info = hit.get("info", {})
        if title_matches(entry, info.get("title")):
            urls = info.get("ee") or []
            yield from [urls] if isinstance(urls, str) else urls


def verified_pdf(path, entry):
    return os.path.isfile(path) and validate_pdf_file(path)[0] and matches_pdf(path, entry)


def matches_pdf(path, entry):
    """Check the article heading, byline and evidence of a complete paper."""
    try:
        with pymupdf.open(path) as doc:
            first = doc[0].get_text()
            heading = re.split(r"(?im)^\s*(?:abstract|introduction|references|bibliography)\b", first, 1)[0]
            if re.search(r"(?im)^\s*(?:table of contents|contents|sumário)\s*$", heading[:1200]):
                return False
            lines = [words(line) for line in heading.splitlines() if line.strip()]
            title = words(entry.get("title"))
            expected = surnames(entry)
            byline = set()
            for start in range(min(10, len(lines))):
                tokens = []
                for end in range(start, min(start + 10, len(lines))):
                    tokens.extend(lines[end])
                    if tokens == title:
                        byline.update(word for line in lines[end + 1:end + 16] for word in line)
                        break
                    if tokens != title[:len(tokens)]:
                        break
            if not expected or len(expected & byline) < min(2, len(expected)):
                return False
            page_range = re.fullmatch(r"\s*(\d+)\s*[-–—]+\s*(\d+)\s*", entry.get("pages", "").strip("{} "))
            count = entry.get("numpages") or entry.get("page_count") or ""
            pages = int(count) if count.isdecimal() else 0
            if page_range and int(page_range[2]) >= int(page_range[1]):
                pages = max(pages, int(page_range[2]) - int(page_range[1]) + 1)
            if pages and len(doc) < pages:
                return False
            if len(doc) == 1 and pages != 1:
                return False
            tail = "\n".join(p.get_text() for p in doc.pages(max(0, len(doc) - 3), len(doc)))
            return bool(re.search(r"(?im)^\s*(?:[0-9IVX.]+\s+)?(?:references|bibliography|conclusions?|referências|conclusões)\b", tail)
                        or (pages and pages == len(doc) and len(words(tail)) >= 100))
    except (OSError, RuntimeError, ValueError, IndexError):
        return False
