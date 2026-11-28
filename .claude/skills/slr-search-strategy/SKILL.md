---
name: slr-search-strategy
description: >
  Guides a human to author the search strategy of a systematic review in
  config/search_config.yaml for Aneta — which databases to query, the generic search
  string (Aneta's boolean DSL), and the DuckDB SQL keyword prefilter. Use when defining or
  revising search, databases, or scope. Drafts and verifies the filter against a BibTeX
  snapshot through Aneta before abstract screening.
compatibility: >
  Requires the Aneta Python environment with PyYAML and DuckDB. Uses a standardized Aneta
  BibTeX snapshot for the scope check.
metadata:
  version: "1.0"
  project: aneta-slr
---

# SLR Search Strategy

Authoring guide for `config/search_config.yaml`: the databases, the generic search string,
and the scope filter. The human owns the strategy (reproducibility); this skill interviews,
drafts, and validates.

## When To Use

- Defining the search for a new review, or revising the query/databases/scope filter.

## File structure (config/search_config.yaml)

1. **Database toggles** (booleans): `arxiv`, `science_direct`, `spring_nature`,
   `web_of_science`, `ieee`, `scopus` (`acm` is not API-supported). Enable the bases the
   protocol commits to.
2. **`search_string`**: the generic query in Aneta's DSL — **translated automatically to
   each database's native syntax**, restricted to title/abstract/keywords where supported.
   - Operators: `AND`, `OR`, `NOT` (case-insensitive); precedence `NOT > AND > OR`.
   - Parentheses set precedence: `("a" OR "b") AND "c"`.
   - `IN`: `"agents" IN ("LLM","GPT")` ≡ `"agents" AND ("LLM" OR "GPT")`.
   - Phrases in quotes: `"large language model"`; single terms may be unquoted.
   - Wildcard `%` (LIKE-style): `organi%` matches organization/organizational. Scopus/WoS/
     IEEE use `*` (min 3 chars before `%`); arXiv/ScienceDirect/Springer **do not support
     wildcards** (the `%` is stripped with a warning).
3. **`filter_string`**: the DuckDB `WHERE` predicate applied by Aneta's `--selection`
   to merged metadata before deduplication. Use keyword groups over `title`, `abstract`,
   and `keywords`, with `year` or other protocol limits as needed. Search terms in
   `search_string` and vote thresholds in `filter_accept_results_llm*.yaml` serve separate stages.

## Method

1. Interview: research concepts → synonyms → boolean structure. Build the `search_string`
   from concept blocks joined by `AND`, each block an `OR` of synonyms.
2. Decide databases from the protocol's information sources.
3. Draft `search_string` and the keyword SQL `filter_string`. Group synonyms with OR
   and combine essential concepts. Use `concat_ws(' ', title, abstract, keywords)` to handle
   missing fields and preserve the protocol's alternative routes.
4. Run the SQL through Aneta on a frozen standardized BibTeX. Use the same snapshot for
   the baseline and the draft. Save the retained and removed rows and examine both groups.
   ```bash
   PY="$(bash .agents/skills/aneta-runner/scripts/ensure_env.sh "$PWD")"
   "$PY" .agents/skills/slr-search-strategy/scripts/validate_search.py config/search_config.yaml \
     --bib CAMINHO_DO_BIBTEX_PADRONIZADO --audit verificacao-filtro.csv
   ```
5. Record input, retained and removed counts, reduction percentage, and the behavior of
   known positives, out-of-scope cases, and records without abstracts. Widen groups of terms
   if the filter removes relevant studies beyond the protocol's tolerance. Repeat the check.
6. Freeze the verified configuration before screening. Follow the user's approval or
   delegation instructions. Save a revised scope as a separate profile when the user asks
   to keep an active batch on its original configuration.

> Theory of mind: a search that is too narrow silently loses studies (a SLR validity
> threat); too broad explodes screening cost. Aim for high recall, then let the LLM
> screening + scope filter trim precision.

## Quality checklist

- [ ] At least one database enabled; all enabled bases match the protocol.
- [ ] `search_string` parses (balanced parentheses/quotes; valid operators).
- [ ] Wildcards used only where supported (or accepted that they are stripped).
- [ ] `filter_string` ran through Aneta on the frozen metadata and produced the audit CSV.
- [ ] The reduction, known positives removed, and impact of missing abstracts were recorded.
- [ ] For every enabled base, its API key exists in `config/.env` (`IEEE_API_KEY`,
      `ELSEVIER_API_KEY`, `SPRINGER_API_KEY`, `WEB_OF_SCIENCE_KEY`; arXiv needs none).
- [ ] Validator passes; approval or delegation is documented.

## Outputs

- `config/search_config.yaml` and the SQL scope audit.
