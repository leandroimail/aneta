"""Title rewrite for the Scopus TITLE(...) and DataCite titles.title:(...) lookups. No network."""
import pytest

from src.BibliographicIdentity import title_query_term


@pytest.mark.parametrize(("title", "term"), [
    # Hyphen at the start of a word is NOT (Scopus 500); the hyphen inside a word stays.
    ("UNICON: An Open Dataset of Electricity, Gas and Water Consumption in a Large Multi -Campus University Setting",
     "UNICON An Open Dataset of Electricity, Gas and Water Consumption in a Large Multi Campus University Setting"),
    # Parentheses inside TITLE(...) are a Scopus 400; the slash is harmless.
    ("A bridge from structured analysis (SA/RT) to specification and description language (SDL)",
     "A bridge from structured analysis SA/RT to specification and description language SDL"),
    ("Chapter 18: Enterprise Architecture (EA)", "Chapter 18 Enterprise Architecture EA"),
    # Unbalanced quote (400 in both), "?" wildcard and standalone hyphen.
    ('A picture is worth a thousand words"? - From project inception to first results: Describing '
     "cross-disciplinary collaboration in the digital humanities project ChIA",
     "A picture is worth a thousand words From project inception to first results Describing "
     "cross-disciplinary collaboration in the digital humanities project ChIA"),
    # "):" is a DataCite 400 and "word:" is read as a field name.
    ("Column Vocabulary Association (CVA): Semantic Interpretation of Dataless Tables",
     "Column Vocabulary Association CVA Semantic Interpretation of Dataless Tables"),
    # The apostrophe stays: splitting "d'Informatique" loses the Scopus record.
    ("Multimedia information modeling and retrieval (MRIM)/Laboratoire d'Informatique de Grenoble (LIG) at CHiC2013",
     "Multimedia information modeling and retrieval MRIM /Laboratoire d'Informatique de Grenoble LIG at CHiC2013"),
])
def test_failing_titles_become_plain_terms(title, term):
    assert title_query_term(title) == term


@pytest.mark.parametrize(("title", "term"), [
    ("Human-level control through deep reinforcement learning", "Human-level control through deep reinforcement learning"),
    ("To trust or not to trust a classifier", "To trust or not to trust a classifier"),
    ("AND/OR graphs: NOT a tree", "and/or graphs not a tree"),
    ("Rock-and-roll", "Rock-and-roll"),
    ("ANDROID BRAND NOTATION", "ANDROID BRAND NOTATION"),
    ("--leading [range] {phrase} <tag> wild* ~fuzzy boost^2 !neg back\\slash", "leading range phrase tag wild fuzzy boost 2 neg back slash"),
])
def test_operators_and_syntax_characters(title, term):
    assert title_query_term(title) == term
