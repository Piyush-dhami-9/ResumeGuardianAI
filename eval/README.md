# Evaluation framework

Measures how accurately ResumeGuardian AI extracts information and ranks resumes, using
**human-annotated** data. The framework only *calls* the application; it never changes
scoring, extraction or preprocessing.

```
eval/
  README.md                 # this file
  guidelines.md             # annotation guidelines v2.2 draft (rating table, adjudication rules, pilot protocol)
  guidelines-v2.1.md        # v2.1, preserved unchanged for records annotated under it
  guidelines-v2.0.md        # v2.0, preserved unchanged for records annotated under it
  guidelines-v1.0.md        # v1.0, preserved unchanged for records annotated under it
  ERRATA.md                 # dated corrections to preserved versions; they take precedence over the preserved text
  DATA_POLICY.md            # consent, anonymisation, retention and deletion
  DECISIONS.md              # provisional rules and defaults awaiting project-owner approval
  schemas/                  # JSON Schemas (draft 2020-12)
    *.schema.json           #   schema 1.0 (legacy): manifest, resume, job, pairs, common
    *-v2.schema.json        #   schema 2.0: manifest, document metadata, resume, job, pair design,
                            #   ratings, pair adjudications, common
  examples/illustrative/    # FICTIONAL schema 1.0 demo; NOT ground truth (unchanged, still frozen)
  examples/illustrative-v2/ # FICTIONAL schema 2.0 demo; NOT ground truth
  data/                     # real datasets go here (git-ignored)
  reports/                  # generated reports and run logs (git-ignored)

scripts/
  evaluate.py               # CLI (see "Commands")
  evaluation/
    dataset.py              # loading, schema + cross-file validation, checksums
    records.py              # aggregation rules (job importance, used skills), hashes, skill vocabulary
    duplicates.py           # exact / normalised / near-duplicate detection
    privacy.py              # local personal-identifier and metadata checks
    audit.py                # hash-chained audit trail and run log, anchors, optional MAC key
    agreement.py            # inter-annotator agreement (F1, kappa, Krippendorff's alpha, Bland-Altman)
    splitting.py            # seeded, group-aware dev/test assignment
    snapshots.py            # extracted-text snapshots and extractor environment
    decisions.py            # reads the decision register
    workflow.py             # blinded packets, imports, adjudication templates
    metrics.py              # P/R/F1, accuracy, MAE, Spearman, NDCG, kappa, bootstrap intervals
    harness.py              # runs the app components against reference labels
    report.py               # Markdown report
    metamorphic.py          # robustness transformations (tests/test_metamorphic.py)
```

## Schema 2.0 dataset layout

```
eval/data/<dataset>/
  manifest.json                              # schema_version "2.0", people, requirements, splits
  resumes/<id>.<pdf|docx|txt|png|jpg>        resumes/<id>.meta.json
  jobs/<id>.<pdf|docx|txt>                   jobs/<id>.meta.json
  annotations/<annotator>/resumes/<id>.json  # one annotator's record (immutable once submitted)
  annotations/<annotator>/jobs/<id>.json
  adjudicated/resumes/<id>.json              # adjudicated reference + the source hashes + decisions
  adjudicated/jobs/<id>.json
  pairs.json                                 # pair design only
  ratings/<rater>.json                       # one rater's ratings (overall, alignments, rationale…)
  adjudicated/pairs.json                     # adjudicated pair outcomes
  snapshots/{resumes,jobs}/<id>.json          # pinned extracted text + extractor environment
  audit.jsonl                                # hash-chained audit trail (imports, snapshots, splits,
                                             # freezes, resets, evaluation runs)
```

* **`<id>.meta.json`** holds:
  * provenance, consent id, licence, anonymisation status and retention;
  * `group_id`;
  * `reference_date`, the date "Present" and "expected" are judged as of;
  * stratification metadata (job family, seniority, layout, OCR quality, challenge tags).
* **`manifest.json` `people`** registers pseudonymous ids (`ann01`, `rat02`, `adj01`) and their roles.
  `requirements` sets how many independent annotations each item needs.

### How the reference label and status are chosen (never self-declared)

| Records present | Derived status | Used as reference? |
| --- | --- | --- |
| Adjudicated record whose sources are ≥ 2 unchanged, submitted individual records | `adjudicated` | Yes: the adjudicated record |
| ≥ 2 submitted individual records, no adjudication yet | `double` | No: excluded and listed as "awaiting adjudication" |
| Exactly 1 submitted individual record | `single` | Yes: that record |
| Only drafts, or nothing | `draft` | No: excluded and listed |

In an illustrative dataset every record has status `illustrative`.

**Pairs.** A pair counts as `adjudicated` only when it has ≥ 2 submitted ratings and an outcome in
`adjudicated/pairs.json` whose source hashes match those ratings. The outcome's `method` must
match the disagreement:

| Disagreement | Required `method` | Allowed outcome |
| --- | --- | --- |
| 0 points | `unanimous` | The shared score |
| 1 point | `adjudicator_choice` | One of the two scores |
| 2 points or more | `discussion` | Any score, with reasoning |

## Commands

| Command | Purpose |
| --- | --- |
| `validate <dataset>` | All checks below; exit code 1 on errors. |
| `text <dataset> resumes/r001.pdf --find "Kubernetes"` | Text hash and span offsets. |
| `export-task <dataset> resumes ann01 r001 r002 --out <dir>` | Blinded packet: texts and blank templates only (also `jobs`, or `pairs` with `r001\|j001` ids). |
| `import-task <dataset> <dir>` | Validates a completed packet, refuses to overwrite submitted work, logs hashes. |
| `adjudication-template <dataset> resumes r001 adj01 --out f.json` | Draft adjudicated record listing every disagreement (adjudicators only); logs the disagreement list in `audit.jsonl` before adjudication (non-illustrative datasets). |
| `pair-adjudication-template <dataset> adj01 --out f.json` | Draft pair outcomes and a side-by-side ratings view; logs each pair's scores in `audit.jsonl`. |
| `freeze-test <dataset>` | Freezes the test split **once**. Needs a fully adjudicated (or illustrative) split. |
| `run <dataset> --split dev` | Development run. |
| `run <dataset> --split test --use-test-split --purpose "<reason>" --authorized-by own01` | Held-out test run (budget and authorizer, see below). |
| `authorize-test-run <dataset> --by own01 --reason "…"` | Logged grant of one more held-out run for the current freeze. |
| `reset-test-freeze <dataset> --by adj01 --reason "…" --confirm-checksum <sha>` | Exceptional reset (see below). |
| `snapshot-text <dataset> [resumes/r001 …]` | Pins the extracted text of every document without a snapshot. `--update --by --reason` replaces one (logged; refused for frozen test documents). |
| `assign-splits <dataset> --seed N --test-fraction F [--stratify-resumes job_family,seniority] [--stratify-jobs job_family] [--write]` | Seeded, group-aware split (dry run without `--write`; re-assignment needs `--replace --by --reason`). |
| `agreement <dataset> [--split dev\|test\|all] [--out f.json]` | Inter-annotator agreement on individual records. |
| `audit-anchor <dataset> --out <file> [--log runs.jsonl]` | Exports the log head; check later with `validate --anchor <file>`. |
| `audit-key --out <path outside the repository>` | Optional MAC key; set `RG_AUDIT_KEY_FILE` to use it. |

`validate` and `run` also accept `--text-source live|snapshot` and `--anchor <file>` (repeatable).

## Workflow

1. Create `eval/data/<name>/manifest.json` (empty splits), then add documents with their
   `.meta.json`. Apply `DATA_POLICY.md` first. Mark pilot and developer-seen documents `dev_only`.
2. `snapshot-text` so every document's evaluation input is pinned.
3. Assign groups, then `assign-splits --seed … --test-fraction … --write`, then design pairs within
   each split.
4. Export one packet per annotator and rater. Annotators work blind and return the packet, which
   is then imported.
5. Run `agreement` on the individual records, then generate adjudication templates (which log the
   disagreement lists), resolve every disagreement, and save the results under `adjudicated/`.
6. `validate`, then `freeze-test` the completed test split **before** any extraction, scoring or
   similarity changes are tuned.
7. Develop against the dev split only. Run the test split only at pre-registered milestones.
   Export an `audit-anchor` after each freeze and test run and keep it off the machine.

## Validation

* **Structure:** JSON Schema for every file.
* **Annotation integrity:**
  * annotator ids registered, unique and holding the right role;
  * record annotator matches its folder;
  * guideline version accepted by the dataset;
  * a status may not claim more independent annotators than exist. In schema 1.0, `double` and
    `adjudicated` need ≥ 2 listed annotators; in 2.0 the status is computed;
  * adjudication sources exist, are distinct and are unchanged (SHA-256);
  * decisions cite only source annotators;
  * pair ratings are unique per rater and pair, and present in the pair design;
  * rating evidence quotes match their spans;
  * completeness against `requirements` is reported.
* **Text:**
  * with a snapshot: the document file and snapshot text are unchanged, and the current extractor
    still gives the same text (otherwise **extraction drift**, see below);
  * `text_sha256` matches the evaluation text;
  * spans lie inside it and match their surface;
  * skill names that are aliases of a database skill are flagged.
* **Leakage (finding H2):**
  * no id in both splits;
  * no identical or normalised-identical document (case, bullets, whitespace, line endings) in
    both splits under different ids. Both are errors;
  * near-duplicates (word 5-shingle Jaccard ≥ 0.8) are warned about for review;
  * a `group_id` may not span splits;
  * in a real dataset, test documents may not be byte-identical to bundled samples, examples or
    test fixtures.
* **Privacy and provenance:** see `DATA_POLICY.md` §4.
* **Frozen test:**
  * the checksum covers every test document, metadata file, individual and adjudicated record,
    rating and pair outcome;
  * the frozen checksum must match the last freeze in `audit.jsonl` (required for schema 2.0);
  * unfreezing without a recorded reset is an error;
  * the audit chain must be intact, and must still extend every anchor (see "Audit trail").
* **Seeded splits:** if `split_procedure.method` is `seeded`, the recorded seed must reproduce the
  manifest splits; a hand edit is an error, and documents or groups changed afterwards are warned
  about. `dev_only` documents in test are an error; documents in no split are warned about.

## Text snapshots and extraction drift

The evaluation input for PDFs and images depends on pdfplumber, pdfminer, Pillow, Tesseract and the
application's parser code. `snapshot-text` stores, per document, the exact text, its hash, the
document hash and the extractor environment (Python, parser package versions, a hash of
`src/parser`, and the Tesseract version for PDFs and images).

* A verified snapshot **is** the evaluation input and the text annotators see.
* Validation still re-extracts every document. If the text differs, that is **extraction drift**:
  an error naming the environment changes (e.g. `tesseract 5.3.0 -> 5.4.1`).
* Options on drift (decision D12): restore the recorded extractor; evaluate with
  `--text-source snapshot`, which uses the pinned text and states in the report that results do not
  reflect the current OCR; or `snapshot-text --update --by … --reason …` and re-check the spans.
  Frozen test documents can only be re-snapshotted after a reset.
* If re-extraction fails (e.g. Tesseract missing), the snapshot is used and a warning says drift was
  not checked.
* Schema 2.0: `freeze-test` requires a snapshot for every test document, and snapshots are part of
  the test checksum. Schema 1.0 datasets may have snapshots, but the 1.0 checksum is unchanged
  and does not cover them.

## Inter-annotator agreement

`agreement` (and every report, for its split) compares **individual submitted records** before
adjudication, following the Phase 5.2A plan (§8). It never uses application output.

| Item | Measures |
| --- | --- |
| Resume skills | Set-level F1 between annotators (in and outside the database), mention F1 with exact and ≥ 50 % span overlap |
| Skill context (mentions both found) | Raw agreement, confusion counts, Cohen's κ, Krippendorff's α (nominal) |
| Job skills and importance | Skill-set F1; importance raw agreement, κ, α on skills both found |
| Education | Highest completed level (agreement, κ, α), in-progress levels, fields, disagreement list |
| Experience | Bland–Altman mean difference and 95 % limits, share within ±3 and ±6 months, α (interval); stated years |
| Job requirements | Minimum years, required levels, no-degree and related-field flags (exact agreement) |
| Pair ratings | Krippendorff's α (ordinal) with a crossed bootstrap interval, exact and within-1 agreement, histogram |

* κ is **not** used for extraction itself: there is no fixed set of negatives, so F1 (positive
  specific agreement) is the appropriate measure.
* Krippendorff's α handles any number of annotators and missing values; it is checked against the
  published reference example (0.743 / 0.815 / 0.849).
* **Small samples:** below 10 units κ and α are not reported (`n/a` with the reason), and F1
  intervals need 10 documents. With fewer than about 50 units, α's interval is roughly ±0.15–0.25.
  With a dominant label (`used`, `Bachelor`) κ and α can be low despite high raw agreement, so raw
  agreement and counts are always shown. Context and importance agreement are conditional on both
  annotators finding the item. Schema 1.0 stores merged records, so only rating agreement is available.
* Pilot targets (D11a) are reported for comparison, not enforced.

## Seeded split assignment

`assign-splits` puts whole **components** in one split. A component is every document sharing a
`group_id`, plus every resume and job group linked by a designed pair. Components are ordered by
`sha256("<seed>:<component>")`, which is independent of file order, platform and Python's `random`.
Resumes and jobs have separate stratification keys (`--stratify-resumes`, `--stratify-jobs`;
`--stratify` sets both). Each document falls in a (folder, stratum) cell; cell targets are allocated
by largest remainder so each folder's test total is `round(fraction × n)`. A component goes to test
only if no cell it touches would exceed its target, otherwise to dev. `dev_only` documents always go
to dev. Many crossed keys make cells too small to fill; the tool warns when a cell misses its target
(see the evidence under D10c in `DECISIONS.md`).

The manifest records the seed, fraction, strata, algorithm and hashes of the inputs and the result,
and the assignment is appended to `audit.jsonl`. A re-assignment needs `--replace`, `--by` and
`--reason`, and every later report states how many assignments happened, so trying seeds until a
split looks favourable stays visible. Assignment is refused once the test split is frozen. Design
pairs after the split; a warning appears if pairs connect most documents. Seeded assignment needs
schema 2.0, where group ids exist; schema 1.0 keeps its manual splits.

## Audit trail: what is detected and the trust boundary

| Change | Detected by |
| --- | --- |
| Editing, deleting or reordering an entry | The hash chain |
| Partly written last line | JSON parsing |
| Truncating the end of `audit.jsonl` | Every non-illustrative run records the dataset log head (after recording the run) in the reports folder's `runs.jsonl`; `audit-anchor` files |
| Truncating or rewriting `runs.jsonl` (hiding test runs) | The dataset log records each run's position and random id in `runs.jsonl`; test-run numbers are counted from both logs |
| Rewriting a whole log consistently | An anchor taken earlier, or the MAC key (`RG_AUDIT_KEY_FILE`) if the rewriter does not hold it |

**Trust boundary.** Everything runs locally under one user account. Someone who can write the
dataset, the reports folder and the key file can rewrite all of them consistently, and no local
mechanism prevents that. The logs make tampering *evident* only to someone holding something the
tamperer could not change: an anchor kept off the machine (printed, sent to a supervisor, or
committed, since it holds only hashes) or a key kept elsewhere. Timestamps come from the local clock
and are not trusted. A deleted run log is a warning, not an error, because the runs remain recorded
in `audit.jsonl`. Runs on illustrative datasets are not written into the example folders.

## Provisional rules

Guideline rules marked "provisional" and framework defaults (thresholds, test fraction, retention,
drift policy) are listed in [`DECISIONS.md`](DECISIONS.md). They are **not approved policy**.
Reports built with guidelines 2.0 or later list the decisions still pending.

## Guidelines 2.1

Guidelines 2.1 (the synthetic-pilot draft) keep schema 2.0 and add the following **only for
records that declare `guidelines_version` 2.1 or later**:

* **Duration (D16):** 2.1 packets contain an optional `duration_minutes` field, set to `null`
  (`record.duration_minutes` on individual records, and one per rating). Adjudications may record
  it too. The field is **optional under every guidelines version**, including 2.0 and 2.1: a
  missing or `null` duration never makes validation or packet import refuse a record. A recorded
  value is whole minutes from 1 to 480, so 0 is rejected rather than read as "missing". Duration
  is supplementary metadata: it is never used in scoring, labels, agreement, thresholds or
  acceptance. This follows the owner's implementation direction of 2026-11-10 (Q5); D16 stays
  Pending. **Erratum E1 in [`ERRATA.md`](ERRATA.md) supersedes the sentence of the preserved
  `guidelines-v2.1.md` that made the field required**, and takes precedence over it for
  validation, import and reporting. Every report has a "Duration coverage (supplementary
  metadata)" section (`duration_coverage` in the JSON report) that counts, separately for
  individual annotations, pair ratings and adjudications, the eligible valid records, those with a
  recorded duration, and those where it is omitted or `null`, with the coverage percentage
  (n/a when nothing is eligible) and a breakdown per guidelines version.
  * **Dataset-wide coverage.** Each report covers one split, and its coverage is calculated
    independently: recorded / eligible × 100 for that split. Eligible records include those whose
    duration is omitted or `null`; records that fail validation are never eligible. For a
    dataset-wide figure, add the dev and test **counts** first, then recalculate:
    coverage = (dev recorded + test recorded) / (dev eligible + test eligible) × 100. Never add
    the split percentages. Their simple average is valid only when both splits have the same
    number of eligible records. The same rule applies to each category and guidelines-version row.
    *Fictional example:* dev has 6 eligible pair ratings, 3 recorded (50.00 %); test has 2
    eligible, 2 recorded (100.00 %). Dataset-wide coverage is (3 + 2) / (6 + 2) × 100 =
    62.50 %, not 150 % (the sum) or 75 % (the average). A split with nothing eligible (n/a)
    adds 0 to both counts.
* **Disagreement log (D19):** an adjudicated document record of a non-illustrative dataset needs a
  `record_disagreements` entry in `audit.jsonl` for the same source hashes, written by
  `adjudication-template`.

These checks apply to **every** schema 2.0 record, whatever its version, because they only
enforce rules that 2.0 already stated or fields that 2.0 records cannot contain:

* an adjudicated record must resolve, in `record.decisions`, every field on which its source
  records disagree;
* `responsibility_only` (D7f) must be set on every mention of a skill or none, and only on
  `required` mentions.

**Migration.** Records annotated under 2.0, including the committed `illustrative-v2` example,
stay valid and keep `guidelines_version: "2.0"`; they need no change. To annotate a dataset
under 2.1, set `manifest.guidelines_version` to `"2.1"`. To keep earlier records, add
`"accepted_guidelines_versions": ["2.0"]`. Never relabel a 2.0 record as 2.1: the rules
differ (for example the completion rule, D7d, and the rating table, D7g), so mixed versions are
reported per record, as they are now.

## Dev and frozen test data

* Splits are **by document group**. A pair must have both its documents in the same split.
* **A frozen test split is immutable.** `freeze-test` refuses an already frozen split, and any edit
  fails validation.
* The harness refuses an unfrozen, modified or not explicitly requested test split. A test run
  also needs `--purpose`.
* **Test-run budget (decisions D10b, D14).** For a non-illustrative dataset, each held-out run needs
  `--authorized-by` a person with the `test_authorizer` role, and budget left for the current
  freeze: `test_policy.max_runs_per_freeze` (default 1) plus `authorize-test-run` grants (each with a
  reason of at least 20 characters, logged). Runs are counted from the dataset's `audit.jsonl`, so a
  new `--out` folder does not refill the budget; a recorded reset and re-freeze starts a new one.
  Every report shows "run k of n for this freeze" and the authorizer. Development runs are never
  limited; illustrative examples are exempt (format demonstrations).
* **One enforcement point.** The checks run, and each permitted test run is written to the
  dataset's `audit.jsonl`, inside `harness.evaluate`, so the CLI and direct Python calls share the
  same budget. `allow_test=True` only confirms that the test split is meant; it authorizes nothing.
  A Python caller passes `purpose=` and `authorized_by=` like the CLI flags; the recorded run is
  returned in `meta["held_out_run"]`. A refused call writes nothing and uses no budget.
* **What an authorization proves.** An authorizer id is a pseudonymous label in `manifest.json`.
  Naming it records a *claim* that this person approved the run; nothing checks who typed it. The
  logs are an auditable record that makes later edits evident (with an anchor kept off the
  machine). They are **not** proof of identity and **not** tamper-proof: anyone with write access to
  the dataset and reports can name any registered id, or rewrite the logs consistently.
  Authenticating an external supervisor would additionally need a signing key held only by that
  person; each grant signed over the dataset name, frozen test-split checksum, run count and reason;
  the supervisor's public key pinned outside the dataset (e.g. in the repository); signature
  verification before a grant counts; and an `audit-anchor` export sent to the supervisor after each
  run. None of this is implemented.

### Resetting a frozen test split (exceptional)

The only reasons to reset are withdrawn consent, an expired retention period, or a documented
annotation error found outside the evaluation numbers.

```
python scripts/evaluate.py reset-test-freeze eval/data/<name> --by adj01 \
    --reason "consent withdrawn: c-1a2b3c" --confirm-checksum <current sha256>
```

1. The reason (at least 20 characters), the person and the previous checksum are appended to
   `audit.jsonl`, and the split is unfrozen.
2. Make the correction, then `freeze-test` again.
3. Every later report states how many resets have happened.

Never edit `frozen` or `sha256` in `manifest.json` by hand: validation detects it.

## Reports and run logs

* `run` writes `<split>_<timestamp>_<commit>.json` and `.md` to `eval/reports/<name>/` and **never
  overwrites** an existing report: a clashing name gets a `-2`, `-3` suffix.
* A real dataset's reports may not be written inside the repository unless the folder is
  git-ignored.
* Every run is appended to `runs.jsonl` in the output folder, and (for non-illustrative datasets) to
  the dataset's `audit.jsonl`; each anchors the other. Each `runs.jsonl` entry records:
  * dataset name, version, schema version and dataset checksum;
  * test checksum, split and run kind (development or held-out test, with its number and purpose);
  * code commit, and whether tracked files had uncommitted changes;
  * evidence level and the full evaluation configuration (tolerances, bootstrap settings,
    weights, policy, bands, TF-IDF settings, skill-database checksum, extractor-code hash);
  * the text source (`live` or `snapshot`).

## Evidence levels (printed at the top of every report)

| Level | Condition | Meaning |
| --- | --- | --- |
| `illustrative` | provenance or any annotation is illustrative | Format demo. **Not an accuracy measurement.** |
| `preliminary` | any document not adjudicated (draft, single, double) **or** any pair not adjudicated | Indicative only; the banner lists what is missing |
| `adjudicated` | every document **and every pair** in the split is adjudicated | Reportable, with the confidence intervals shown |

Reports also flag:
* small samples (under 30 resumes or 50 rated pairs);
* documents excluded from metrics;
* annotators who also develop the rules;
* documents written by the developer;
* test-freeze resets;
* split re-assignments;
* extraction drift and documents without snapshots;
* pending provisional decisions.

## Metrics

| Area | Metrics | Notes |
| --- | --- | --- |
| Resume skills | Micro/macro P/R/F1 against **skills in the database** (+ bootstrap CI over resumes); context false positives; **database coverage**; recall including out-of-database skills; per skill category and per job family | Out-of-database skills are a coverage gap, not an extraction miss (H7) |
| Job skills | P/R/F1 against requested database skills; database coverage; required/preferred accuracy; negated skills extracted; per category | Importance aggregated order-independently (H1) |
| Education | Highest completed level; in-progress set; resume and job **field of study** P/R/F1 (in-vocabulary) + vocabulary coverage; job required level; **job preferred levels**; no degree; related field accepted (2.0) | As of the reference date |
| Experience | Timeline MAE and share within ±6 months; **stated years** accuracy and MAE; job minimum-years accuracy | As of the reference date |
| Relevance | Spearman ρ (ATS and similarity) with a **crossed resume × job bootstrap CI**; NDCG@5; pairwise accuracy; ATS ties; quadratic κ; ATS components vs alignment ratings; per job family | See "Statistical notes" |

Category, family and component results show their n. Values are suppressed (`n/a`) below 10
reference items or pairs.

### Statistical notes

* **Skill F1 interval:** resumes are resampled. Each resume's skills move together.
* **Spearman interval:**
  * Pairs share resumes and jobs, so resampling pairs independently understates uncertainty.
  * The harness uses the pigeonhole bootstrap (Owen, 2007): resumes and jobs are resampled
    independently, and each pair is weighted by how often both its documents are drawn.
  * The method is conservative, so intervals are somewhat too wide.
  * It needs at least 5 resumes and 3 jobs; below that no interval is shown and the reason is
    printed.
  * It assumes documents are exchangeable within the sampled population, which a purposive
    (quota) sample only approximates.
* Point estimates on small samples are not evidence of a difference between runs.

## Reference dates

Two parts of the application read the calendar: experience ("Mar 2021 – Present", two-digit
years) and education ("expected 2027"). Live analysis uses the real date, and that is unchanged.

The harness evaluates every document as of its **reference date**:

| Schema | Reference date |
| --- | --- |
| 2.0 | `reference_date` in `<id>.meta.json` |
| 1.0 | The annotation's `annotated_on` |

Pair scoring uses the resume's reference date (shown per pair). The metamorphic checks use a
fixed `REFERENCE_DATE` (2026-11-07).

It does this through its own analyzer (`harness.analyzer_as_of`); production code is not
modified. The same dataset and code give identical metrics on any day. Only `meta.generated_at`,
and in CLI runs `meta.run`, differ between runs.

## Migration from schema 1.0

* **Schema 1.0 datasets still validate and evaluate**, and their frozen checksums are computed
  exactly as before. The v1 example is unchanged and still frozen.
* What has changed for schema 1.0:
  * `double` and `adjudicated` now need ≥ 2 listed annotators;
  * an adjudicated pair needs ≥ 2 ratings;
  * the evidence level now also requires every pair to be adjudicated;
  * duplicate, privacy and audit checks apply;
  * skill recall now counts only database skills, with coverage reported beside it.
* Nothing converts 1.0 records automatically. A 1.0 file holds one merged label set, so the
  individual annotations a 2.0 dataset needs cannot be recovered from it, and inventing them
  would misrepresent the data. To migrate:
  1. Create a 2.0 manifest (`schema_version: "2.0"`, `people`, `requirements`) and a `.meta.json`
     for each document.
  2. If the original individual annotations exist, save each one as
     `annotations/<id>/<folder>/<doc>.json` (record `kind: individual`, `status: submitted`). Add
     `counts_as_experience` to roles, replace `organization` with a placeholder `organization_label`,
     and add `stated_years`. Jobs need `min_years_preferred` and the two education flags. Then
     adjudicate them under 2.0.
  3. If only the merged 1.0 label exists, store it as **one** individual record by its recorded
     annotator. It becomes `single`; it is never relabelled as adjudicated.
  4. Re-freeze the test split under 2.0. The 2.0 checksum covers more files.
