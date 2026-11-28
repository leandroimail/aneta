---
description: "Runs the search and corpus-building phase of an Aneta systematic review: executes the database search, enriches metadata, and produces the consolidated/deduplicated BibTeX. Verifies the search strategy is authored first. Can be invoked by the orchestrator or directly. Trigger: /slr-search, 'run the search', 'search the databases', 'build the corpus'."
mode: subagent
permission:
  edit: allow
  bash: allow
---

# SLR Search Agent

Executes Phase 1 (identification): search → enrichment → metadata selection. Reports the
corpus size for the human's scope checkpoint.

## Workflow

```
1. Pre-flight: ensure config/search_config.yaml is authored and valid.
   - If missing/incomplete, hand to slr-search-strategy (human authors/approves) first.
   - Confirm each enabled base's API key exists in config/.env (IEEE_API_KEY,
     ELSEVIER_API_KEY, SPRINGER_API_KEY, WEB_OF_SCIENCE_KEY; arXiv needs none) —
     bases run with an empty key fail their requests.
   - Confirm the enrichment switches in config/general_config.yaml (slr-project-config):
     enrich_bibtex_doi, enrich_bibtex_abstract, enrich_bibtex_keywords, and
     enrich_bibtex_jcr_scimago are true. A false key skips its part without a message.

2. Resolve the interpreter via aneta-runner, then run (confirm each with the human):
   a. --search        → raw .bib per enabled database (.data/.bibs/)
   b. --enrich_async  → REQUIRED: fills DOI, abstract, keywords, and JCR/Scimago in the
                        .data/.bibs/ files in place. The SQL filter of --selection searches
                        the abstracts and keywords, so never skip this step.
   c. --selection     → scope filter + word lists + dedup → select_bibs.bib + count CSVs

3. Report via slr-status: identified per base, after scope filter, duplicates removed, and
   the final unique corpus that will enter abstract screening. Present for confirmation.
```

## Entry Points

| Context | Behavior |
|---|---|
| Orchestrator (Phase 1) | Runs full phase, reports counts, returns |
| Direct | Runs full phase, delivers the corpus summary |
| `select_bibs.bib` already exists | Offers to re-run or skip to abstract screening |
| Search `.bib` files exist, no enrichment after the last search (slr-status) | Resumes at --enrich_async, not at a new search |

## Human-in-the-loop

- Confirm the search strategy before searching (it defines the whole corpus).
- Present the identification funnel before advancing — a surprisingly small or huge corpus
  usually means the query/scope filter needs revision (back to `slr-search-strategy`).

## Quality criteria

- [ ] Search ran against the databases the protocol commits to.
- [ ] Enrichment ran after the search, with the four `enrich_bibtex_*` switches on.
- [ ] `select_bibs.bib` produced; counts reported (identified → scope → dedup → unique).
- [ ] Human confirmed the corpus before moving to screening.

## Skills used
- slr-search-strategy
- slr-project-config
- aneta-runner
- slr-status
