"""Regression cases from the three-review comparison. Network responses are fixtures."""
import asyncio
from copy import deepcopy
from unittest.mock import AsyncMock, Mock

import pytest
import requests

from src import BibliographicIdentity as identity
from src import EnrichBibtex as sync
from src import EnrichBibtexAsync as asynchronous
from src.BibTex import read_bibtex, write_bibtex


JIANG = "10.1201/b18828-176"
SPECTRUM = "10.1201/b18828-179"
HAO = "10.3390/rs13132511"
LI = "10.3761/j.issn.1672-9234.2025.06.014"
UFEED = "10.1145/3132847.3132887"
JIANG_TITLE = "Heterogeneous data integration system based on ontology"
HAO_TITLE = "Construction and application of a knowledge graph"
UFEED_SUBTITLE = "Refining web data integration based on user feedback"
ENTRIES = [
    dict(ID="silvia_0564", title="{"+JIANG_TITLE+"}", author="Jiang, Yong Liang and Zhang, Ya Min",
         year="2015", url="http://dx.doi.org/"+SPECTRUM),
    dict(ID="silvia_0586", title=HAO_TITLE, author="Hao, Xuejie and Ji, Zheng and Li, Xiuhong",
         year="2021", url="http://dx.doi.org/"+HAO),
    dict(ID="ufeed", title="UFeed: "+UFEED_SUBTITLE, author="Ahmed El-Roby and Ashraf Aboulnaga", year="2017"),
]


def work(doi, title, names, year, subtitle=""):
    return {"DOI": doi, "title": [title], "subtitle": [subtitle] if subtitle else [],
            "author": [{"family": name} for name in names], "issued": {"date-parts": [[year]]}}


WORKS = {
    JIANG: work(JIANG, JIANG_TITLE, [], 2015),
    SPECTRUM: work(SPECTRUM, "Adaptive compressive wideband spectrum sensing with adjustable measurement length",
                   ["Zhu", "Peng"], 2015),
    HAO: work(HAO, HAO_TITLE, ["Hao", "Ji", "Li", "Yin", "Liu", "Sun", "Liu", "Yang"], 2021),
    LI: work(LI, HAO_TITLE+" for diabetic foot", ["Li"], 2025),
    UFEED: work(UFEED, "UFeed", ["El-Roby", "Aboulnaga"], 2017, UFEED_SUBTITLE),
}


@pytest.fixture
def registry(monkeypatch):
    records = deepcopy(WORKS)
    def get(url, params=None, **kwargs):
        response = Mock(spec=requests.Response)
        if url == "https://api.crossref.org/works":
            params = params or {}
            response.json.return_value = {"message": {"items": list(records.values())}}
        elif url.startswith("https://api.crossref.org/works/"):
            doi = url.removeprefix("https://api.crossref.org/works/")
            response.json.return_value = {"message": records.get(doi, {})}
        elif url == "https://doi.org/" + JIANG:
            response.headers = {"Content-Type": "text/html"}
            response.content = (f'<meta name="citation_doi" content="{JIANG}">'
                                f'<meta name="citation_title" content="{JIANG_TITLE} : Yong Liang Jiang Ya Min Zhang">'
                                '<meta name="citation_publication_date" content="2015/08/18">').encode()
        else:
            raise requests.ConnectionError("offline")
        return response
    monkeypatch.setattr(identity.requests, "get", get)
    return records


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_enrichment_rejects_mislinked_dois_and_writes_three_verified_works(tmp_path, monkeypatch, registry, mode):
    module = sync if mode == "sync" else asynchronous
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH_DATA", str(tmp_path))
    (tmp_path/"config").mkdir()
    (tmp_path/"config/search_config.yaml").write_text("corpus: true\n")
    bib = tmp_path/".bibs/corpus/input.bib"
    bib.parent.mkdir(parents=True)
    write_bibtex(str(bib), [dict(entry, ENTRYTYPE="article") for entry in ENTRIES])
    for source in ("unpaywall", "openalex", "datacite", "scopus"):
        def propose(*args, source=source):
            data = next(arg for arg in args if isinstance(arg, dict))
            if source == "scopus":
                return {ENTRIES[0]["title"]: SPECTRUM, HAO_TITLE: LI}.get(data["title"])
        stub = AsyncMock(side_effect=propose) if mode == "async" else Mock(side_effect=propose)
        monkeypatch.setattr(module, "get_doi_by_title_from_"+source, stub)
    def run():
        if mode == "async":
            monkeypatch.setattr(asynchronous, "REQUEST_SEMAPHORE", asyncio.Semaphore(5))
            asyncio.run(module.enrich_bibtex_dois())
        else:
            module.enrich_bibtex_dois()
    run()
    output = {entry["ID"]: entry for entry in read_bibtex(str(bib))}
    assert {key: entry["doi"] for key, entry in output.items()} == {"silvia_0564": JIANG, "silvia_0586": HAO, "ufeed": UFEED}
    assert output["silvia_0564"]["url"] == "https://doi.org/" + JIANG
    assert output["silvia_0564"]["original_url"] == ENTRIES[0]["url"]
    assert output["silvia_0586"]["url"] == ENTRIES[1]["url"]
    before = bib.read_bytes()
    run()
    assert bib.read_bytes() == before


@pytest.mark.parametrize(("entry", "doi", "reason"), [
    (ENTRIES[0], SPECTRUM, "título divergente"),
    (ENTRIES[1], LI, "título divergente"),
    (dict(ENTRIES[1], author="Costa, A and Alves, B"), HAO, "autoria divergente"),
    (dict(ENTRIES[1], year="2017"), HAO, "ano divergente"),
    (ENTRIES[2], UFEED, "confirmado"),
])
def test_registration_matches_original_metadata(registry, entry, doi, reason):
    assert identity.verify_doi(entry, doi) == (reason, "Crossref")


def test_two_distinct_verified_dois_remain_pending(registry):
    duplicate = "10.5555/ambiguous"
    registry[duplicate] = dict(registry[HAO], DOI=duplicate)
    assert identity.resolve_candidates(ENTRIES[1], []) is None


def test_title_only_or_offline_proposal_stays_pending(registry):
    registry.clear()
    assert identity.resolve_candidates(ENTRIES[1], [("Scopus", LI)]) is None


@pytest.mark.parametrize("creator", ["Jiang, Y.L.", "Jiang Y.L."])
def test_scopus_preserves_exact_but_mislinked_proposal_for_independent_verification(registry, creator):
    hit = {"dc:title": JIANG_TITLE, "dc:creator": creator, "prism:coverDate": "2015-01-01",
           "prism:doi": SPECTRUM}
    doi = identity.scopus_proposal(ENTRIES[0], [hit])
    assert doi == SPECTRUM
    assert identity.verify_doi(ENTRIES[0], doi) == ("título divergente", "Crossref")


def test_scopus_filters_similar_title_and_conflicting_year_before_proposing_doi():
    li = {"dc:title": HAO_TITLE+" for diabetic foot", "dc:creator": "Li, X.", "prism:doi": LI,
          "prism:coverDate": "2025-06-01"}
    assert identity.scopus_proposal(ENTRIES[1], [li]) == ""
    assert identity.scopus_proposal(ENTRIES[1], [dict(li, **{"dc:title":HAO_TITLE})]) == ""


def test_citation_without_authors_or_year_cannot_be_resolved_by_title_alone(registry):
    assert identity.resolve_candidates({"title": HAO_TITLE}, [("Scopus", HAO)]) is None


def test_shared_secondary_surname_alone_cannot_confirm_a_common_title(registry):
    registry[LI] = work(LI, HAO_TITLE, ["Li"], 2021)
    assert identity.verify_doi(ENTRIES[1], LI) == ("autoria divergente", "Crossref")
