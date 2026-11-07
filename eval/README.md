# Evaluation framework

Measures how accurately ResumeGuardian AI extracts information and ranks resumes, using
**human-annotated** data. The framework only *calls* the application; it never changes
scoring, extraction or preprocessing.

```
eval/
  README.md                 # this file
  guidelines.md             # annotation guidelines (v1.0) with examples
  schemas/                  # JSON Schemas (draft 2020-12)
    manifest.schema.json    #   dataset provenance, privacy flag, dev/test split
    resume.schema.json      #   skills (span, section, context), education, roles, months
    job.schema.json         #   skills (required/preferred/negated), degree requirement, years
    pairs.schema.json       #   per-rater relevance ratings + adjudicated rating (0–4)
    common.schema.json      #   shared definitions
  examples/illustrative/    # tiny FICTIONAL format demo; NOT ground truth
  data/                     # real datasets go here (git-ignored)
  reports/                  # generated reports (git-ignored)

scripts/
  evaluate.py               # CLI: validate | run | freeze-test | text
  evaluation/
    dataset.py              # loading, JSON Schema + cross-file validation, checksums
    metrics.py              # P/R/F1, accuracy, MAE, Spearman, NDCG, kappa, bootstrap CI
    harness.py              # runs the app components against annotations
    report.py               # Markdown report
    metamorphic.py          # robustness transformations (used by tests/test_metamorphic.py)
```

## Dataset layout

```
eval/data/<dataset>/
  manifest.json
  resumes/<id>.<pdf|docx|txt|png|jpg>   resumes/<id>.json
  jobs/<id>.<pdf|docx|txt>              jobs/<id>.json
  pairs.json
```

## Workflow

1. Create `eval/data/<name>/manifest.json` and add documents.
2. For each document, get the text hash and span offsets:
   `python scripts/evaluate.py text eval/data/<name> resumes/r001.pdf --find "Kubernetes"`
3. Annotate following `guidelines.md`, with at least two independent raters for pairs.
4. `python scripts/evaluate.py validate eval/data/<name>`
5. Freeze the held-out test split once it is complete: `python scripts/evaluate.py freeze-test eval/data/<name>`
6. Develop against the dev split only: `python scripts/evaluate.py run eval/data/<name> --split dev`
7. A final, pre-registered test run: `python scripts/evaluate.py run eval/data/<name> --split test --use-test-split`

Outputs: `eval/reports/<name>/<split>_<timestamp>.json` (machine-readable) and `.md` (human-readable).

## Dev and frozen test data

* Splits are **by document**. A resume or job belongs to exactly one split, and a pair must have
  both its documents in the same split; validation rejects anything else.
* `freeze-test` records a SHA-256 over every test-split annotation, document and pair. Any later
  edit fails validation, and the harness refuses to evaluate a modified, unfrozen or not
  explicitly requested test split.
* The rules are tuned by hand, so look at the test split only for final measurements.

## Evidence levels (printed at the top of every report)

| Level | Condition | Meaning |
| --- | --- | --- |
| `illustrative` | provenance or any annotation is illustrative | Format demo. **Not an accuracy measurement.** |
| `preliminary` | any draft, single or double (unadjudicated) annotation | Indicative only |
| `adjudicated` | every annotation adjudicated | Reportable, with the confidence intervals shown |

Reports flag small samples (under 30 resumes or 50 rated pairs), and statistics that cannot be
computed are shown as `n/a`, not guessed.

## Privacy

* Real or consented documents must live in `eval/data/`, which is git-ignored; generated reports
  go to `eval/reports/`, also git-ignored.
* Validation **fails** for any non-illustrative dataset whose folder is not git-ignored, and for
  `contains_personal_data: true` unless provenance is `consented_anonymised`.
* Never use real resumes without the person's consent; anonymise names, contacts and employers.

## Metrics

| Area | Metrics | Notes |
| --- | --- | --- |
| Resume skills | Micro/macro precision, recall, F1 (+ bootstrap 95% CI); context false positives; gold skills missing from the database | Gold = mentions with context `used` |
| Job skills | Precision, recall, F1; required/preferred accuracy on matched skills; negated skills extracted | |
| Education | Highest completed level accuracy; in-progress set accuracy; job required-level and "no degree" accuracy | Evaluated as of `annotated_on` |
| Experience | Timeline MAE (months), share within ±6 months; job minimum-years accuracy | Evaluated as of `annotated_on` |
| Relevance | Spearman ρ of ATS (and similarity alone) vs adjudicated rating (+ CI); mean NDCG@5 per job; pairwise ranking accuracy; inter-rater quadratic κ | |

## Reference dates (deterministic results)

Two parts of the application read the calendar: experience ("Mar 2021 – Present", two-digit
years) and education ("expected 2027", graduation years after today). In live analysis they use
the real current date, and that behaviour is unchanged.

The harness evaluates every document **as of its annotation's `annotated_on` date**:

| Evaluation step | Reference date |
| --- | --- |
| Resume education and experience extraction | The resume's `annotated_on` |
| Job education requirement and minimum years | The job's `annotated_on` |
| Full-pipeline pair scoring (ATS, similarity) | The resume's `annotated_on` (shown per pair as `reference_date`) |
| Metamorphic checks (`scripts/evaluation/metamorphic.py`) | Fixed `REFERENCE_DATE` (2026-11-07) |

The harness does this by building its own analyzer (`harness.analyzer_as_of`) whose education
and experience extractors are given that date. Production code is not modified.

The same dataset and application version therefore produce identical metrics on any calendar
date. The only field that changes between runs is `meta.generated_at`, the run's timestamp.
Tests in `tests/test_evaluation_framework.py` simulate different system dates to check this.
