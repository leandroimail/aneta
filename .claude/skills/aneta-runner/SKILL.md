---
name: aneta-runner
description: >
  Runs the Aneta systematic-review CLI (aneta.py) reliably by bootstrapping a working
  Python interpreter first. Use this whenever any pipeline step must be executed via
  aneta.py — search, enrichment, abstract/full-text screening, PDF download, PDF reading,
  pipeline report, or final export — or whenever "python aneta.py" fails with import
  errors or a broken virtualenv. Always resolve the interpreter through this skill before
  running aneta.py.
compatibility: >
  Requires python3 and bash. Needs network access the first time it bootstraps the
  virtualenv (pip install). Designed for the Aneta repo (aneta.py at the repo root).
metadata:
  version: "1.0"
  project: aneta-slr
---

# Aneta Runner

Single source of truth for **how to invoke `aneta.py`** in this repo. Every SLR agent
uses it so the broken-virtualenv workaround and the long-run pattern live in one place.

## Purpose

The repo ships `pyproject.toml` + `uv.lock`, so `uv sync` (Option B in
docs/como-fazer/executar.md) is a valid alternative. This skill stays the canonical path for
agents, though: it reuses a cached venv (`~/.cache/aneta-run-venv`) across sessions and works
even when `.venv` is absent or broken (e.g. corrupted by a OneDrive sync), which is the
failure mode it was written for.

## When To Use

- Before running **any** `aneta.py` command.
- When `python aneta.py ...` raises `ModuleNotFoundError` or venv errors.
- When an agent needs the funnel/report or to kick off a long screening/download run.

## When Not To Use

- For editing Aneta's Python source (just edit files directly).
- For authoring SLR config files (use the `slr-*` authoring skills).

## Resolve the interpreter (always do this first)

Run the bootstrap script — it prints the path of a working interpreter on stdout and
explains failures on stderr:

```bash
PY="$(bash .agents/skills/aneta-runner/scripts/ensure_env.sh "$PWD")"
echo "interpreter: $PY"
```

Strategy inside the script: try `~/.cache/aneta-run-venv/bin/python` (POSIX) or `~/.cache/aneta-run-venv/Scripts/python.exe` (Windows); if missing or failing
an import-check, create the venv and install `requirements.txt` + the known extra deps,
then re-check. Override the location with `ANETA_VENV=/path` if needed, and the interpreter used to create the venv with `ANETA_PYTHON` (Python 3.12.7+, path without spaces). Exit codes:
`0` ok (path on stdout), `2` dependency install failed, `3` still missing key deps.

## Run a command

Always export the resolved `$PY` and set `PYTHONUNBUFFERED=1` (aneta.py is already
line-buffered, but this also covers child processes and any pre-flush output):

```bash
PYTHONUNBUFFERED=1 "$PY" aneta.py --selection
```

Each call runs **one** command: the command options are mutually exclusive. Only the
modifiers `--llm`, `--stage`, and `--bib` combine with a command (see below).

### Long runs (screening, download) — run in the background

Screening and download take minutes to ~1 hour. Run them detached with a timestamped log
so the session is not blocked, then poll the log / response folders for progress:

```bash
LOG="/tmp/aneta_$(date +%s).log"
PYTHONUNBUFFERED=1 "$PY" aneta.py --fulltext_classifier_llm_async > "$LOG" 2>&1 &
echo "log: $LOG"
```

Progress signals to grep in the log: `successfully processed`, `⚠ Error`, `⏱ Timeout`,
and the per-LLM counts in `.data/OUTPUTS/raw_responses*/<llm>/`. Screening **resumes
safely**: re-running the same classifier skips already-answered papers (DOI-aware).

## Command catalog (pipeline order)

| Phase | Command | Notes |
|---|---|---|
| Search | `--search` | reads `config/search_config.yaml`; writes raw `.bib` files to `.data/.bibs/<base>/` |
| Enrichment | `--enrich_async` | **required before `--selection`**: fills DOI, abstract, keywords, and JCR/Scimago in the `.data/.bibs/` files in place. Each part runs only when its `enrich_*` key in `config/general_config.yaml` is `true`; with every key `false` the command does nothing and reports nothing (see `slr-project-config`) |
| Metadata selection | `--selection` | SQL scope filter + word lists + dedup → `select_bibs.bib` |
| Abstract screening | `--abstract_classifier_llm_one_on_one_async` | multi-LLM, long, background |
| Abstract select | `--select_abstracts` | `--process_responses` then `--filter_relevant_papers` → relevant/unrelevant |
| Bibliometry (optional) | `--bibliometry_async --stage post_abstract` | Phase 2.5; see `slr-bibliometry` |
| Download PDFs | `--download_pdf_async` | concurrent (`DOWNLOAD_MAX_CONCURRENT`, default 8); downloads the papers in `BIB_FILE_DOWNLOAD_PDF`; `--download_pdf_assisted` for HITL |
| Read PDFs | `--read_pdfs` | recommended, not required: docling markdown with tables (heavy optional dep). Without it, full-text screening extracts the text with PyMuPDF |
| Full-text screening | `--fulltext_classifier_llm_async` | multi-LLM, long, background |
| Full-text select | `--select_fulltext` | `--process_responses_fulltext` then `--filter_final_papers` |
| Bibliometry | `--bibliometry_async --stage final` | Phase 5; see `slr-bibliometry` |
| Report | `--pipeline_report` | funnel md/csv/json |
| Export | `--export_final` | delivery folder with PDFs + bib + reports + the decision spreadsheets of both screening stages |

### Modifiers

| Modifier | Applies to | Effect |
|---|---|---|
| `--llm <name>` | the four classifier commands (abstract and full text) | Runs only the clients whose id, name, or model matches the value (one value per call). Use it for a cheap smoke test or to fill the votes of one provider that failed. Without it, every client of `LLM_CLIENTS_ABSTRACT` or `LLM_CLIENTS_FULL_TEXT` runs |
| `--stage post_abstract\|final\|both` | `--bibliometry_async`, `--bibliometry` | Selects the corpus. Without it, `bibliometry_stage` in `config/general_config.yaml` decides |
| `--bib <path>` | `--bibliometry_async`, `--bibliometry` | Runs the bibliometry on this BibTeX instead of the stage's default file |

### Step commands, variants, and legacy commands (not in the standard flow)

| Command | What it does | Use |
|---|---|---|
| `--process_responses` / `--filter_relevant_papers` | The two steps of `--select_abstracts` | Re-run only the filter after a clause change |
| `--process_responses_fulltext` / `--filter_final_papers` | The two steps of `--select_fulltext` | Re-run only the final filter after a clause change |
| `--download_pdf` | Same cascade as `--download_pdf_async`; concurrency from `DOWNLOAD_MAX_CONCURRENT` (default 1 = sequential) | A publisher that limits parallel requests |
| `--download_pdf_fast` | `--download_pdf` without PDF validation | Quick grab of open-access PDFs that you check later (see `slr-pdf-acquisition`) |
| `--bibliometry` | Calls the same function as `--bibliometry_async` | Alias |
| `--fulltext_classifier_llm` | Calls the same function as `--fulltext_classifier_llm_async` | Alias |
| `--enrich` | Older sequential enrichment, same `enrich_*` keys | Prefer `--enrich_async` |
| `--abstract_classifier_llm_one_on_one` | Sequential version of the abstract classifier; skips pi-fast clients | Prefer the async command |
| `--abstract_classifier_llm` | Batch mode: all abstracts in one prompt per LLM, results in `.data/OUTPUTS/` without votes; skips pi-fast clients | Do not use for screening: `--select_abstracts` does not read its output |
| `--bibtex_to_json` | Converts `BIB_FILE` to `.data/OUTPUTS/select_bibs.json` | Utility; the classifier already writes this file |
| `--deprecated_abstract` | Abstract scraping for ACM/Springer exports | Deprecated; runs only with `RUN_DEPRECATED_JOBS=1` |

## Notes & gotchas

- `--read_pdfs` needs the heavy `docling` stack and assisted download needs
  `playwright`/`undetected_chromedriver` — not installed by the base bootstrap. If a run
  reports a missing optional dep, install it into the resolved venv: `"$PY" -m pip install docling`.
- Never echo API keys. Keys live in `config/.env` (gitignored) and are read by aneta via
  `os.getenv`; this skill never reads or prints them.
- Data outputs live under `.data/` (gitignored). Do not commit them.

## Quality checklist

- [ ] Resolved `$PY` via `ensure_env.sh` (did not assume `python`).
- [ ] Long runs detached with a log; polled progress instead of blocking.
- [ ] Reported errors/timeouts from the log to the user.
- [ ] Did not print secrets or commit `.data/`.
