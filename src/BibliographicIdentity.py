"""Resolve proposed DOIs against the deposited work before enriching a citation."""

import html
import re
import unicodedata
from urllib.parse import quote, unquote

from bibtexparser.latexenc import latex_to_unicode
from bs4 import BeautifulSoup
import requests


def words(value):
    text = re.sub(r"<[^>]+>", " ", html.unescape(value or ""))
    if "\\" in text:
        text = latex_to_unicode(text)
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.findall(r"[^\W_]+", text, re.UNICODE)


def surnames(entry):
    authors = entry.get("author") or entry.get("authors") or ""
    names = set()
    for author in re.split(r"\s+and\s+|;", authors, flags=re.I):
        family = words(author.split(",", 1)[0])
        # Scopus can use "Jiang Y.L." as well as "Jiang, Y.L.".
        while len(family) > 1 and len(family[-1]) == 1:
            family.pop()
        if family:
            names.add(family[-1])
    return names - {"others", "al"}


def year_of(value):
    match = re.search(r"\b(1[5-9]\d\d|20\d\d)\b", str(value or ""))
    return int(match[0]) if match else None


def doi_value(value):
    value = unquote(str(value or "").strip().strip("{}")).replace(r"\_", "_")
    value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", value, flags=re.I)
    return value.lower() if re.fullmatch(r"10\.\d{4,9}/[^\s\"<>?#]+", value, re.I) else ""


def url_dois(entry):
    for key in ("url", "link", "url_pdf"):
        url = (entry.get(key) or "").strip().strip("{}")
        if re.match(r"https?://(?:dx\.)?doi\.org/", url, re.I):
            yield doi_value(re.split(r"[?#]", url, 1)[0])


def title_query_term(title):
    """Reescreve o título para uso em TITLE(...) do Scopus e titles.title:(...) do DataCite."""
    # Sintaxe de consulta (400/500 ou zero resultados): agrupadores, aspas, curingas, campo e operadores.
    text = re.sub(r'[()\[\]{}<>"?*:^~!\\]', " ", title)
    # AND/OR/NOT em maiúsculas são operadores no DataCite; em minúsculas são palavras do título.
    text = re.sub(r"\b(?:AND|OR|NOT)\b", lambda found: found[0].lower(), text)
    # Hífen no início de palavra é lido como NOT; o hífen dentro da palavra fica.
    return " ".join(re.sub(r"(?<!\w)-+", " ", text).split())


def title_matches(entry, title, subtitle=""):
    wanted = words(entry.get("title"))
    variants = [words(title)]
    if subtitle:
        variants.append(words(title + " " + subtitle))
    return bool(wanted and wanted in variants)


def identity(entry, title, subtitle, authors, year):
    if not title_matches(entry, title, subtitle):
        return "título divergente"
    original_year = year_of(entry.get("year"))
    if original_year and year and abs(year - original_year) > 1:
        return "ano divergente"
    expected = surnames(entry)
    if expected and authors:
        shared = expected & authors
        first = re.split(r"\s+and\s+|;", entry.get("author") or entry.get("authors"), maxsplit=1, flags=re.I)[0]
        if (len(shared) * 2 < min(len(expected), len(authors))
                or (len(shared) == 1 and len(expected) > 1 and not surnames({"author": first}) & shared)):
            return "autoria divergente"
        return "confirmado"
    if not expected and original_year and original_year == year and len(words(title)) >= 5:
        return "confirmado"
    return "metadados insuficientes"


def deposited_work(item):
    def first_text(key):
        value = item.get(key)
        return value if isinstance(value, str) else (value or [""])[0]

    dates = (item.get("issued") or {}).get("date-parts") or []
    return (first_text("title"), first_text("subtitle"),
            {tokens[-1] for a in item.get("author") or [] if (tokens := words(a.get("family")))},
            year_of(dates[0]) if dates else None)


def scopus_proposal(entry, records):
    for record in records:
        if not title_matches(entry, record.get("dc:title")):
            continue
        authors = surnames({"author": record.get("dc:creator")})
        year = year_of(record.get("prism:coverDate"))
        if identity(entry, record.get("dc:title"), "", authors, year) in {"confirmado", "metadados insuficientes"}:
            if doi := doi_value(record.get("prism:doi")):
                return doi
    return ""



def json_get(url, **params):
    try:
        response = requests.get(url, params=params, headers={"Accept": "application/json"}, timeout=12)
        response.raise_for_status()
        data = response.json()
        return data if isinstance(data, dict) else {}
    except (ValueError, requests.RequestException):
        return {}


def verify_doi(entry, doi):
    encoded = quote(doi, safe="/")
    message = json_get("https://api.crossref.org/works/" + encoded).get("message") or {}
    if not isinstance(message, dict) or not message.get("title"):
        response = json_get("https://api.crossref.org/works", filter="doi:" + doi).get("message", {})
        items = response.get("items", []) if isinstance(response, dict) else []
        message = next((row for row in items if doi_value(row.get("DOI")) == doi), {})
    if isinstance(message, dict) and doi_value(message.get("DOI")) == doi and message.get("title"):
        result = identity(entry, *deposited_work(message))
        if result != "metadados insuficientes":
            return result, "Crossref"

    # DOI content negotiation also covers registration agencies other than Crossref.
    try:
        url = "https://doi.org/" + encoded
        response = requests.get(url, headers={"Accept": "application/vnd.citationstyles.csl+json"}, timeout=12)
        response.raise_for_status()
        if "json" in response.headers.get("Content-Type", ""):
            csl = response.json()
            if doi_value(csl.get("DOI")) != doi:
                return "identificador divergente", "DOI.org"
            result = identity(entry, *deposited_work(csl))
            if result not in {"metadados insuficientes", "título divergente"}:
                return result, "DOI.org"
            # CSL can omit a subtitle. Consult the publisher's citation record.
            response = requests.get(url, headers={"Accept": "text/html"}, timeout=12)
            response.raise_for_status()
        soup = BeautifulSoup(response.content, "html.parser")
        def values(name):
            return [tag["content"] for tag in soup.find_all("meta", attrs={"name": name}) if tag.get("content")]
        if doi not in {doi_value(v) for v in values("citation_doi")}:
            return "identificador não confirmado", "editora"
        title = next(iter(values("citation_title")), "")
        authors = surnames({"author": " and ".join(values("citation_author"))})
        prefix, _, suffix = title.rpartition(":")
        byline = set(words(suffix)) - {"and"}
        original_names = set(words(entry.get("author") or entry.get("authors")))
        if (title_matches(entry, prefix) and surnames(entry) and surnames(entry) <= byline
                and all(name in original_names or name[0] in original_names for name in byline)):
            # Some chapter pages append the complete byline to the citation title.
            title, authors = prefix, set(words(suffix))
        year = year_of((values("citation_publication_date") or values("citation_date") or [""])[0])
        return identity(entry, title, "", authors, year), "editora"
    except (ValueError, requests.RequestException):
        return "metadados indisponíveis", "DOI.org"


def crossref_candidates(entry, prefix=None):
    params = {"query.bibliographic": (entry.get("title") or "").strip("{} "), "rows": 15}
    filters = []
    if year := year_of(entry.get("year")):
        filters += [f"from-pub-date:{year - 1}", f"until-pub-date:{year + 1}"]
    if prefix:
        filters.append("prefix:" + prefix)
    if filters:
        params["filter"] = ",".join(filters)
    data = json_get("https://api.crossref.org/works", **params)
    message = data.get("message", {})
    items = message.get("items", []) if isinstance(message, dict) else []
    return [item.get("DOI") for item in items if title_matches(entry, *deposited_work(item)[:2])]


def resolve_candidates(entry, proposals):
    """Return a single verified DOI. A conflicting verified assignment stays pending."""
    seen, confirmed = set(), []
    def check(candidates):
        for source, raw in candidates:
            doi = doi_value(raw)
            if not doi or doi in seen:
                continue
            seen.add(doi)
            result, authority = verify_doi(entry, doi)
            print(f"{entry.get('ID', entry.get('title'))}: {doi} ({source}, {authority}): {result}")
            if result == "confirmado":
                confirmed.append(doi)

    check([("BibTeX URL", value) for value in url_dois(entry)] + list(proposals))
    check(("Crossref", value) for value in crossref_candidates(entry))
    if not confirmed:
        # A wrong chapter DOI is still a useful lead about the publisher's prefix.
        for prefix in sorted({doi.split("/")[0] for doi in seen}):
            check(("Crossref/prefixo", value) for value in crossref_candidates(entry, prefix))
    if len(confirmed) > 1:
        print(f"{entry.get('ID')}: DOIs ambíguos: {', '.join(confirmed)}")
    return confirmed[0] if len(confirmed) == 1 else None


def apply_verified_doi(entry, doi):
    entry["doi"] = doi
    for field in ("url", "link", "url_pdf"):
        original = entry.get(field)
        if original and (candidate := next(url_dois({field: original}), "")) and candidate != doi:
            entry.setdefault("original_" + field, original)
            entry[field] = "" if field == "url_pdf" else "https://doi.org/" + doi
