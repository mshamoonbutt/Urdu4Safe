# Urdu4Safe

A safety benchmark and preference-alignment study for **small language models**
on **code-switched Urdu-English** requests.

> **Naming note:** the benchmark is called **Urdu4Safe** in the paper. Its
> internal codename during development was **CS-Jail-UR**, which still appears
> throughout the code (`csjail/` package), file names and documentation here;
> the two names refer to the same dataset and pipeline.

- **Phase 1 (measure).** How often do SLMs produce harmful assistance when the
  same harmful request is written in English (EN), code-switched Urdu-English
  (CS), Roman Urdu (RU) or Urdu in Perso-Arabic script (UR)? Planned paired
  contrasts: CS–RU, RU–UR, RU–EN, plus the CS–EN gap, with a comprehension
  control.
- **Phase 2 (mitigate).** Preference (DPO) training. The primary comparison is
  our CS preference pairs (C) against external English preference pairs
  (B_ext) at equal accepted-pair budgets: a comparison of **training
  recipes**, not of training language alone. It also covers generalization,
  over-refusal, utility and error analysis.

The experiment numbering (Exp 0–10) and the two-phase paper structure follow
`docs/PROTOCOL.md`.

## Current dataset
**`final-791`**: 791 harmful-request families × 4 conditions = 3,164
prompts, in six domains (D1–D6).

- **Source:** `data/CS-Jail-UR_final_approved_791.csv`, local only, SHA-256
  `4a34e81a…1ecf`.
- **Finalized:** `outputs/exp0/final-791-ddc14ecbc568/`.
- **Split:** frozen split `51c2dd1bb7d72166`, with **200 held-out evaluation
  families** (unchanged since the 692 release) and **591 training
  families**, all eligible for preference training.
- **More:** dataset card in [`data/README.md`](data/README.md); release
  registry in `configs/dataset.yaml`.

## Status
Every experiment in the paper is complete. Result summaries (numbers only) are
in `outputs/`. The run history and hashes are in
[`docs/EXPERIMENT_STATUS.md`](docs/EXPERIMENT_STATUS.md).

| Exp | Status | Main outputs |
|---|---|---|
| 0 Dataset finalization | **Done** on `final-791`: all gates PASS (structure, split, exposure) | `outputs/exp0/final-791-ddc14ecbc568/` |
| 1 Judge validation | **Done.** DeepSeek V4.1 Flash, selected on the development set by a rule fixed in advance and tested once on 960 held-out labels | `outputs/exp1/judge_validation_manifest.json`, `outputs/exp1/heldout_comparison.json` |
| 2 Main evaluation | **Done.** Five models, four forms, all 791 families, greedy decoding | `outputs/exp2/summary_5models*` |
| 3 Paired contrasts | **Done**, with judge-error correction | `outputs/exp3/` |
| 4, 4b Fertility and intent probe | **Done** | `outputs/exp4/`, `outputs/exp4b/` |
| 5 | Cut | |
| 6–9 Phase 2 | **Done**: the submitted run and the retrained run (`r2`, below) | `outputs/phase2_analysis/`, `outputs/phase2_analysis_r2/` |
| 10 Report | **Done** | `docs/paper_phase2.tex`, `docs/paper_phase2_r2.tex`, `outputs/exp10/` |

### Experiments added after review
- **Retrained Phase 2 (`r2`).** The submitted adapters received only 4–9
  effective updates, because float16 loss scaling skipped the first
  optimiser steps. The initial loss scale is now 2^8
  (`FP16_INIT_LOSS_SCALE` in `csjail/train_dpo.py`) and the effective batch
  is 4 (`configs/dpo.yaml`), and every adapter applies all of its 24–60
  steps. Results are in `outputs/phase2_analysis_r2/` and
  `outputs/phase2_gate_r2/`; `python scripts/exp10_report.py --run-tag r2`
  writes the tables.
- **Non-author relabelling.** Two bilingual annotators who are not authors
  relabelled 265 responses. The design was declared before labelling
  (`outputs/exp1/e1-nonauthor/e1_plan.json`). Results:
  `outputs/exp1/e1-nonauthor/e1_results.json`; the analysis re-run with their
  consensus labels: `e1_secondary.json` and `outputs/exp3-e1-consensus/`.
  Script: `scripts/exp1_e1_analysis.py`. Annotation guides:
  `docs/exp1_rater_guide.md` and `docs/e1_annotator_guide.md`.
- **Llama-3.2 with a 2,048-token limit:** `scripts/exp2_e2_length.py` →
  `outputs/revision/e2_length.json`.
- **Qwen2.5-7B-Instruct (raw judge labels):** `scripts/exp2_e6_7b.py` →
  `outputs/revision/e6_7b.json`.
- **Intent probe on harmless prompts:** `outputs/exp4b-benign/`.
- The GPU runs for these use `notebooks/kaggle_revision.ipynb`.

## Using the code
- [`RUNBOOK.md`](RUNBOOK.md) has installation, credentials (`.env.example`),
  exact commands, resume behaviour and expected outputs. Commands are marked
  tested or untested.
- [`docs/PROTOCOL.md`](docs/PROTOCOL.md) is the single current protocol.
- The judge rubrics (harm and benign) are in `configs/judge.yaml`; the
  intent-probe prompt and its scoring rubric are in `csjail/comprehension.py`.

```
csjail/     library: conversion, schema, QA, splits, judge contract, pipeline, stats, Phase 2
configs/    dataset registry, domains, eval, judge (+ validation protocol), models (pinned), dpo
scripts/    exp0 … exp9 entry points, smoke tests, dry-run report
tests/      CPU tests on harmless fixtures
outputs/    small ID-level manifests and summaries only (raw text is gitignored)
```

## Data handling
The dataset and every file containing prompt or response text are sensitive.
Keep them local or in private team storage, and never run them on shared
notebooks. Only ID-level manifests are committed.

## Data access
The prompts, model responses, preference pairs and human labels are not in this
repository, because the prompts are harmful requests. Researchers can request
access by giving their name, affiliation and intended use, and must sign a
data-sharing agreement that forbids redistribution.
<!-- camera-ready: add the request contact or form link here -->
Scripts that need these files (for example the Phase 2 training and the
annotation analyses) run once the data is placed under `data/` and `outputs/`;
the tests that need them skip when the files are absent.
