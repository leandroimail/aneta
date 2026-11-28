---
name: slr-bibliometry
description: >
  Guides the execution, parameterization, and analysis of bibliometrics in Aneta.
  Integrates OpenAlex citation and institutional metadata, journal impact metrics (JCR/SJR),
  and native Python bibliometric analyses. Supports parameterization to run either
  posterior to abstract screening (post_abstract) or in the final phase (final).
compatibility: >
  Requires the Aneta pipeline with Python environment (resolved via aneta-runner).
  Uses OpenAlex API for citation metrics and generates the figures and exports in Python.
metadata:
  version: "1.0"
  project: aneta-slr
---

# SLR Bibliometry (Aneta)

This skill guides the execution and interpretation of bibliometric analyses within an Aneta Systematic Literature Review.

---

## 1. When To Use

- To characterize the scientific landscape of the review (citation impact, leading authors, top institutions, international collaboration, Bradford's core journals, thematic evolution).
- To run bibliometrics **either after abstract screening** (exploring the candidate literature) **or in the final phase** (characterizing the definitive accepted corpus).

---

## 2. Parameterization in `config/general_config.yaml`

The execution timing and options are configured in `config/general_config.yaml`:

```yaml
######################## Bibliometry options ########################
# Not read by aneta.py: the bibliometry runs when you run the command.
enable_bibliometry: true
# Execution stage:
#   - "final": runs on papers selected after full-text screening (final_papers.bib)
#   - "post_abstract": runs on papers approved by abstract screening (relevant_abstract_papers.bib)
#   - "both": runs on both stages for comparative funnel analysis
bibliometry_stage: "final"

bibliometry_using_openalex: true
bibliometry_for_arxiv: false
bibliometry_generate_r_plots: true
bibliometry_generate_py_charts: true
```

---

## 3. How To Run

Always resolve the Python environment through `aneta-runner`:

```bash
PY="$(bash .agents/skills/aneta-runner/scripts/ensure_env.sh "$PWD")"
```

### Execution on Final Selected Papers (Default / Recommended)
```bash
PYTHONUNBUFFERED=1 "$PY" aneta.py --bibliometry_async --stage final
```

### Execution Posterior to Abstract Screening
```bash
PYTHONUNBUFFERED=1 "$PY" aneta.py --bibliometry_async --stage post_abstract
```

### Both Stages in One Run
Runs `post_abstract` and then `final`, for a comparison of the two corpora:
```bash
PYTHONUNBUFFERED=1 "$PY" aneta.py --bibliometry_async --stage both
```

### Custom BibTeX
`--bib` replaces the stage's default input file (`relevant_abstract_papers.bib` or
`final_papers.bib`). The outputs still go to the folders of the chosen stage and replace
that stage's earlier outputs:
```bash
PYTHONUNBUFFERED=1 "$PY" aneta.py --bibliometry_async --stage final --bib CAMINHO_DO_BIBTEX
```

Without `--stage`, the command uses `bibliometry_stage` from `config/general_config.yaml`.
`--bibliometry` is an alias of `--bibliometry_async` and accepts the same modifiers.
The pipeline report (`--pipeline_report`) does not record bibliometry runs; `slr-status`
detects them from the artifacts below.

---

## 4. Generated Artifacts

| Artifact | Location | Purpose |
| :--- | :--- | :--- |
| `openalex_metadata_<stage>.json` | `.data/OUTPUTS/` | Enriched OpenAlex records (citations, concepts, institutions, co-authors) of one stage. |
| `openalex_metadata.json` | `.data/OUTPUTS/` | Copy of the records of the most recent run, whatever its stage. |
| Bibliometrix-compatible outputs | `.data/OUTPUTS/BIBLIOMETRY/<stage>/` | Collaboration networks, thematic maps, citation analyses, XLSX, RDS and interactive HTML. |
| Python Charts & Tables | `.data/OUTPUTS/BIBLIOMETRY/` | Publication trends by year, citation distributions, top authors and venues. |
| Export Package | `.data/OUTPUTS/final_results/bibliometry/` | Automatically copied into the final delivery bundle by `--export_final`. |

---

## 5. Interpreting Results for the Human Checkpoint

1. **Volume and Growth:** Report publication trajectory over time (2021–2026).
2. **Core Venues:** Surface top journals/conferences and their quartile distribution (Q1–Q4 via SJR/JCR).
3. **Citations & Impact:** Report most cited publications and average citations per year.
4. **Geographic Distribution:** Report leading countries and institutional affiliations.
