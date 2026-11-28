---
name: slr-orchestrator
description: >
  Master coordinator for running a systematic literature review with Aneta. Guides the
  full Aneta pipeline, verifies the SQL keyword prefilter before screening, detects the
  current phase for resume, and reports the funnel and checks for each phase.
  Trigger: /slr-orchestrator, "start systematic review", "run the SLR pipeline",
  "run Aneta", "continue the review", /status.
compatibility: >
  Works within Antigravity, Claude, Cursor, and other agentic environments. Uses aneta-runner
  and slr-status.
metadata:
  version: "1.0"
  project: aneta-slr
---

# SLR Orchestrator

Coordinates the Aneta systematic-review pipeline end to end. The user owns the methodology
and may delegate operational decisions within the agreed protocol.

## Operating mode and checkpoints

Use interactive checkpoints by default. When the user explicitly delegates execution,
perform the same checks and document material decisions as the pipeline runs. A failed
check stops the run and returns the decision to the user.

For each step, the orchestrator:
1. States what it is about to run and why.
2. Shows the current funnel and status (via `slr-status`).
3. Follows the user's confirmation or delegation instructions.
4. Runs the step via `aneta-runner` / `aneta.py`.
5. Reports the result, logs, and the next proposed step.

The human can adjust, skip, redo a previous phase, or stop at any point.

## Pipeline (phases → Aneta commands)

```
Phase 0    Setup            slr-setup              (authors configs + protocol.md)
Phase 1    Search           slr-search             --search → --enrich_async → --selection
                                                   → SQL scope audit (slr-search-strategy)
Phase 2    Abstract screen  slr-abstract-screening --abstract_classifier_llm_one_on_one_async
                                                   → --process_responses → --filter_relevant_papers
Phase 2.5  Bibliometry      slr-bibliometry        (optional post-abstract: --bibliometry_async --stage post_abstract)
Phase 3    Acquisition      slr-acquisition        --download_pdf_async / --download_pdf_assisted
                                                   → --read_pdfs
Phase 4    Full-text screen slr-fulltext-screening --fulltext_classifier_llm_async
                                                   → --process_responses_fulltext → --filter_final_papers
Phase 5    Bibliometry      slr-bibliometry        (parameterized final: --bibliometry_async --stage final)
Phase 6    Reporting        slr-reporting          --pipeline_report → --export_final
```

Enrichment is a required step of Phase 1: `--selection` filters on the abstracts and
keywords that `--enrich_async` fills. `aneta-runner` lists every `aneta.py` option,
including the modifiers (`--llm`, `--stage`, `--bib`) and the variant and legacy commands.

Use Aneta for every configured phase, with the review's frozen protocol and filter files.
When the comparison protocol starts from historical search exports, document their origin.
At resume, verify existing artifacts and hashes before accepting a phase as completed.

## Mid-entry / resume

On start (or `/status`), inspect the furthest completed phase from the artifacts under `.data/`:

```
Detected phase: Setup ready.
Next proposed step: Phase 1 — Multi-database search (--search).
Continue from here, re-run an earlier phase, or stop?
```

Screening and download **resume safely** (re-running skips finished work by DOI), so resuming is
the default offer.

## Checkpoints (where the human decides)

| After | The human reviews | Why it matters |
|---|---|---|
| Setup | protocol.md + configs | methodology is human-owned |
| Search and selection | Identified, enriched, retained and removed by the SQL keyword prefilter | Verify the SQL against the actual BibTeX with `slr-search-strategy` before abstract screening. Record reduction and known positives removed. |
| Abstract screening | selected vs rejected (decision sheet) | gate before spending on downloads |
| Bibliometry (Post-Abstract) | OpenAlex / Bibliometrix landscape | explore candidate literature before PDF acquisition |
| Download | coverage; resolve Cloudflare (HITL) | some sites need a human |
| Full-text screening | selected vs rejected (decision sheet) | final corpus selection gate |
| Bibliometry (Final) | definitive corpus analytics | characterize final accepted papers |
| Final Delivery | export bundle + PRISMA report | verify deliverables before publication |

## Principles

- Verify each phase and record its evidence before advancing. Continue under explicit delegation.
- Record the keyword prefilter, its scope audit, and the two vote filters for each review.
- Preserve the frozen configuration of a batch already in progress when requested.
- Never expose secrets; never commit `.data/`, `config/.env`, or `review_planning/`.
