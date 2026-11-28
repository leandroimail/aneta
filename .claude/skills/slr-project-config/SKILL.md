---
name: slr-project-config
description: >
  Guides a human to set the Aneta project configuration: .conf (data paths, output file
  locations, the BibTeX that the download reads, PDF/markdown folders, screening rate limits,
  full-text text cap, delivery folder) and the pipeline switches in
  config/general_config.yaml (which enrichment parts and download strategies run). Use when
  initializing a new review's configuration, relocating data, tuning operational parameters
  (concurrency, FULLTEXT_MAX_CHARS, FINAL_RESULTS_FOLDER), or when enrichment or download
  does less than expected. The skill proposes a draft from the standard defaults and the
  human reviews and approves.
compatibility: >
  Edits .conf and config/general_config.yaml only after the human approves. Pairs with the
  other slr-* authoring skills, whose output paths must match .conf.
metadata:
  version: "1.1"
  project: aneta-slr
---

# SLR Project Config (.conf and general_config.yaml)

Authoring guide for the two files that control how Aneta runs:

- `.conf`: operational settings and the canonical paths that the pipeline reads via
  `os.getenv`.
- `config/general_config.yaml`: the switches that turn parts of the enrichment, download,
  and bibliometry on or off.

Most values are stable defaults; the human confirms or adjusts a few. The full reference of
every `.conf` variable is in `docs/tecnica/configuracao.md`.

## When To Use

- Initializing the configuration for a new review, or changing data location / operational
  knobs.
- When `--enrich_async` or a download strategy seems to do nothing: check the switches.

## `.conf`: key variables (defaults shown)

| Var | Default | Meaning |
|---|---|---|
| `PATH_DATA` | `.data` | root for all data/outputs (gitignored) |
| `BIB_FILE` | `OUTPUTS/select_bibs.bib` | enriched/selected corpus (input of abstract screening) |
| `BIB_FILE_DOWNLOAD_PDF` | `OUTPUTS/relevant_abstract_papers.bib` | the papers that `--download_pdf*` downloads. Always set it: the code fallback `.OUTPUTS/select_bibs.bib` is not a valid path |
| `FOLDER_SAVE_PDF` | `PDFs` | downloaded PDFs (under `PATH_DATA`) |
| `DOWNLOAD_MAX_CONCURRENT` | unset | `--download_pdf_async` uses 8 when unset; `--download_pdf` and `--download_pdf_fast` use 1 (sequential) |
| `DOWNLOAD_BROWSER_CONCURRENT` | `8` | concurrency of the browser step of the download cascade |
| `PDF_PRE_SELECTION_FOLDER` / `PDF_POST_SELECTION_FOLDER` | `PDFs_PreSelection` / `PDFs` | folders that `--read_pdfs` reads |
| `PDF_PROCESSING_MODE` | `both` | `--read_pdfs` reads `pre`, `post`, or `both` folders |
| `GENERATE_MARKDOWN_OUTPUT` | `true` | `--read_pdfs` writes the docling markdown used by full-text screening. Without the key the code uses `false` and writes no markdown |
| `MARKDOWN_OUTPUT_FOLDER` | `PDFs/markdowns` | docling output |
| `PDF_MAX_CONCURRENT` / `PDF_TIMEOUT_SECONDS` | `5` / `60` | `--read_pdfs` parallelism and per-PDF timeout |
| `PATH_INCLUDE_FILE` / `PATH_EXLUDE_FILE` / `PATH_EXLUDE_MANUAL_FILE` | empty lists | word lists that `--selection` applies besides the SQL (see `slr-search-strategy`) |
| `TYPE_DEDUPLICATION` | `default` | `--selection` deduplication; `fuzzy` is slow, use it only on small corpora |
| `FILTER_LLM_CONFIG_PATH` | `config/filter_accept_results_llm.yaml` | abstract inclusion clause |
| `FILTER_LLM_CONFIG_FULLTEXT_PATH` | `config/filter_accept_results_llm_fulltext.yaml` | final clause |
| `FULLTEXT_MAX_CHARS` | `400000` | cap of text sent per paper (0 = no cap) |
| `FINAL_RESULTS_FOLDER` | `OUTPUTS/final_results` | delivery folder for `--export_final` |
| `PATH_JCR` / `PATH_SCIMAGO` | `ImpactFiles/*.csv` | journal-impact enrichment tables |

There are more `*_OUTPUT` path vars (relevant/unrelevant/final/decision spreadsheets). Keep
their **defaults** unless there is a reason to move them — several skills and the pipeline
report resolve these exact names, so a custom value must be consistent everywhere.

## `config/general_config.yaml`: pipeline switches

### Enrichment (`--enrich_async`, `--enrich`)

| Key | Default | When `true` |
|---|---|---|
| `enrich_bibtex_doi` | `true` | finds missing DOIs |
| `enrich_bibtex_abstract` | `true` | fills missing abstracts |
| `enrich_bibtex_keywords` | `true` | fills missing keywords |
| `enrich_bibtex_jcr_scimago` | `true` | adds JCR and Scimago journal metrics (needs `PATH_JCR` / `PATH_SCIMAGO`) |
| `enrich_arxiv` | `false` | also enriches the arXiv records (they already carry abstracts) |

Keep the first four `true` for a review: the SQL scope filter of `--selection` searches the
abstracts and keywords that enrichment fills. A `false` key skips its part without a
message, and with every key `false` the command does nothing.

### Download cascade (`--download_pdf*`)

| Key | Default | When `true` |
|---|---|---|
| `enable_playwright_download` | `true` | browser step: real Chrome over CDP, or headless Playwright when Chrome is missing |
| `enable_search_link_file_by_google_scholars` | `false` | Google Scholar link search for the papers that still failed |
| `enable_PyPaperBot_download` | `true` | PyPaperBot as the last resort |
| `enable_save_md_to_lost_papers` | `true` | saves the HTML/XML version as Markdown for papers without a PDF |

### Bibliometry

The `bibliometry_*` keys belong to `slr-bibliometry`. `enable_bibliometry` is not read by
the code; `bibliometry_using_scopus` is not implemented.

## Method

1. Confirm `PATH_DATA` (one review per checkout — keep `.data` unless archiving).
2. Propose the standard `.conf` (defaults above) as a draft; flag only the knobs worth
   tuning: `FULLTEXT_MAX_CHARS` (lower it if a model's context is small),
   `PDF_MAX_CONCURRENT`/`DOWNLOAD_MAX_CONCURRENT` (speed), `FINAL_RESULTS_FOLDER`. Confirm
   that `BIB_FILE_DOWNLOAD_PDF` points to `relevant_abstract_papers.bib`.
3. Review `config/general_config.yaml` with the human: the enrichment keys stay `true`
   unless the protocol says otherwise; decide which download strategies the institution
   permits (for example, PyPaperBot).
4. Present the drafts; the human reviews and approves; then save the files.

> Theory of mind: changing an output path here without updating the skills/report that read
> it silently breaks the funnel/export. Prefer defaults; if you must change one, change it
> everywhere it is referenced. A switch turned off also fails silently: the phase runs and
> reports success, with less data.

## Quality checklist

- [ ] `PATH_DATA` set; `.data` is gitignored.
- [ ] `BIB_FILE_DOWNLOAD_PDF` points to the papers approved by abstract screening.
- [ ] Filter-config paths point at the files authored by `slr-inclusion-criteria`.
- [ ] The four `enrich_bibtex_*` keys are `true`, or the protocol records why one is off.
- [ ] The download switches match what the human permits.
- [ ] The `--selection` word lists are empty, or the human approved their contents.
- [ ] Any non-default output path is consistent across `.conf`, the skills, and the report.
- [ ] Human reviewed and approved before saving.

## Outputs

- `.conf` and `config/general_config.yaml` (human-approved).
