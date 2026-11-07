# Decisions awaiting project-owner approval

The evaluation framework applies the defaults below so that it can be piloted. **None of them is
approved policy.** Each one stays provisional until the project owner records a decision here.
Every evaluation report built with guidelines 2.0 lists the decisions still pending.

**How to record a decision**

1. Change the status cell to `Approved YYYY-MM-DD (<owner id>)`, or to
   `Rejected YYYY-MM-DD (<owner id>): <replacement>`.
2. If the decision changes a guideline rule, or removes its "provisional" marker, release a new
   guidelines version (2.1). Records annotated under 2.0 keep their version.
3. If it changes a code default, change the constant named under "Where" in a separate,
   reviewed commit with a regression test.
4. Decide thresholds and targets **before** the data they apply to has been seen. Thresholds are
   fixed on the pilot, never on the test split.

IDs D1–D11 come from the Phase 5.2A readiness audit (§13). Letters split a decision into its
separate questions. D12 onwards were raised during Phase 5.2B.

"Needed by" says when a decision must be made:
* **pilot:** before the pilot starts, because it changes how pilot items are annotated, rated or set up;
* **real data:** before any non-synthetic document is collected, or before the first test split is
  frozen;
* **provisional OK:** the default can stay until pilot results exist. It is a reporting convention
  that changes no label.

## Register

| ID | Decision | Default currently applied | Where | Needed by | Status |
| --- | --- | --- | --- | --- | --- |
| D1 | Number of annotators, raters and adjudicators; whether the rule developer may annotate or adjudicate | Set per dataset in `manifest.requirements`; developers flagged with `is_developer` and reported | manifest | pilot | Pending |
| D2 | Document sources: synthetic only, or synthetic plus consented real documents; who writes synthetic ones | No real documents; `DATA_POLICY.md` §1 order | `DATA_POLICY.md` | real data | Pending |
| D3 | Dataset size: MVD (40/20/120) or recommended (60/30/240) | None applied in code | — | real data | Pending |
| D4 | Double annotation: full, or test double plus dev 1 + 30 % double | Set per dataset in `manifest.requirements` | manifest | pilot | Pending |
| D5 | Schema 2.0 changes S1–S13; whether to add S14 (job negation subtypes) | S1–S13 implemented; S14 not added | `eval/schemas/*-v2` | pilot | Pending |
| D6 | Skill annotation granularity: every mention, or once per (skill, context, section) | Every mention | guidelines §2 | pilot | Pending |
| D7a | Coursework and certifications count as `used` skills | `used`, with section `education` / `certifications` | guidelines §2 | pilot | Pending |
| D7b | Which roles count as experience (assistantships, volunteer work, projects) | Assistantships yes; volunteer only if professional and in domain; projects no | guidelines §4 | pilot | Pending |
| D7c | Degree mapping table (12th, polytechnic, PGDM, integrated degrees, professional certificates) | Table in guidelines §3 | guidelines §3 | pilot | Pending |
| D7d | An expected graduation date already passed, with no completion statement | `completed`, noted | guidelines §3 | pilot | Pending |
| D7e | Roles giving only years | July of the start year to June of the end year | guidelines §4 | pilot | Pending |
| D7f | A skill named only in a job's responsibilities | `required` | guidelines §5 | pilot | Pending |
| D7g | Numeric thresholds in the 0–4 rating anchors (80 % of other required items, 75 % and 40 % of minimum years) | As in guidelines §6 | guidelines §6 | pilot | Pending |
| D7h | One-point rating disagreements | Adjudicator picks one of the two scores, never an average | guidelines §7 | pilot | Pending |
| D8 | Annotation tooling | CLI packet workflow (`export-task` / `import-task`) | `workflow.py` | pilot | Pending |
| D9 | Audit mechanism | Hash-chained `audit.jsonl`, cross-anchored with run logs; MAC key and off-machine anchors optional | `audit.py` | pilot | Pending |
| D10a | Test fraction | No default: `assign-splits` requires `--test-fraction` (the audit proposed 0.4) | CLI | real data | Pending |
| D10b | Held-out test-run budget | 1 run per freeze (`manifest.test_policy.max_runs_per_freeze`); more only by a logged `authorize-test-run` grant | `heldout.py` | real data | Pending |
| D10c | Split stratification | No default. Separate keys per folder are supported (`--stratify-resumes`, `--stratify-jobs`) | `splitting.py` | real data | Pending |
| D11a | Pilot agreement targets (skill F1 ≥ 0.80, context and importance agreement ≥ 0.85, education ≥ 0.90, experience within ±3 months ≥ 80 %, pair ordinal α ≥ 0.67) | Reported, not enforced | 5.2A audit §8 | pilot | Pending |
| D11b | Near-duplicate threshold | Word 5-shingle Jaccard ≥ 0.8, warning only. **Differs from the audit proposal** (Jaccard ≥ 0.5 or TF-IDF cosine ≥ 0.8; the cosine part is not implemented) | `duplicates.NEAR_DUPLICATE_THRESHOLD` | real data | Pending |
| D11c | Retention period for consented documents | 12 months after collection or the end of the project, whichever is earlier | `DATA_POLICY.md` §7 | real data | Pending |
| D11d | Minimum sample sizes for reporting | 10 units for κ, α, agreement intervals, category tables and component correlations; 5 resumes × 3 jobs for the crossed bootstrap | `agreement.MIN_UNITS`, `harness.MIN_*` | provisional OK | Pending |
| D11e | Lenient span match in mention-level agreement | Overlap ≥ 50 % of the longer span | `agreement.SPAN_OVERLAP` | provisional OK | Pending |
| D12 | Extraction drift: a snapshot exists and the current extractor now gives different text | Validation error; `--text-source snapshot` evaluates on the pinned text and reports the drift | `dataset.py`, `snapshots.py` | real data | Pending |
| D13 | Text snapshots required before freezing | Required for every test document (schema 2.0); warned otherwise | `freeze-test` | real data | Pending |
| D14 | Who may authorize held-out test runs and grants | Anyone given the `test_authorizer` role in the manifest | `heldout.py`, manifest | real data | Pending |

## Review of every decision

Each entry gives what the decision controls, its effect, and a recommended default with the
reasoning. A recommendation is advice to the owner, not a decision.

**D1. People.** *Controls:* who labels, rates and adjudicates, and whether the developer may.
*Effect:* a developer-annotated reference is circular, because it reflects the rules being
tested; the developer's involvement is reported as a limitation. *Recommend:* at least two
annotators, one of them not the developer. The developer may annotate dev items only and never
adjudicates test items. The adjudicator should not be the developer where possible.

**D2. Sources.** *Controls:* where documents come from. *Effect:* synthetic documents limit
realism; real documents bring consent, retention and privacy duties. *Recommend:* synthetic only
for the pilot and the MVD, written by non-developers. Consented real documents only after the
acceptance criteria in 5.2A §15 are met.

**D3. Size.** *Controls:* how many resumes, jobs and pairs. *Effect:* determines interval widths;
with 40 resumes the skill-F1 interval is roughly ±0.05–0.08. *Recommend:* MVD 40/20/120 first,
then extend to 60/30/240 if the pilot timings allow.

**D4. Double-annotation design.** *Controls:* `manifest.requirements`. *Effect:* agreement can
only be measured on doubly annotated items, and single items become references without a check.
*Recommend:* fully double for the pilot. For the main set, the test split fully double and dev
single plus 30 % double.

**D5. Schema 2.0.** *Controls:* the record format. *Effect:* changing it after annotation starts
forces migration. *Recommend:* approve S1–S13 as implemented. Defer S14 until the pilot shows
whether "excluded" skills actually occur.

**D6. Skill granularity.** *Controls:* every mention, or one per (skill, context, section).
*Effect:* every mention costs about 30–40 % more resume time and enables span-level agreement.
Set-level F1, the primary measure, works either way. *Recommend:* every mention in the pilot, so
both cost and span agreement are measured, then decide on the reduced scheme using the pilot
timings.

**D7a. Coursework and certifications.** *Controls:* whether those skills count as `used`.
*Effect:* excluding them lowers recall for students and career changers. *Recommend:* keep
`used`. The section field lets both views be reported.

**D7b. Experience roles.** *Controls:* which roles add to `experience_months`. *Effect:* it changes
the experience reference directly. *Recommend:* keep the default (assistantships count;
in-domain professional volunteering counts; projects do not), which matches how a screener
counts.

**D7c. Degree mapping.** *Controls:* the `level` for regional or unusual qualifications.
*Effect:* it changes education accuracy directly. *Recommend:* keep the table and add any degree
the pilot meets, as a new guidelines version.

**D7d. Passed expected date.** *Controls:* status when "expected 2025" has passed with no
completion statement. *Effect:* a small number of education labels. *Recommend:* keep
`completed` with a note. `in_progress` would claim a fact the document no longer supports.

**D7e. Year-only roles.** *Controls:* the months counted for "2019 – 2021". *Effect:* experience
months are within ±6 months of either extreme. *Recommend:* keep July–June. It is the mid-year
convention, which minimises the expected error.

**D7f. Responsibility-only skills.** *Controls:* the importance of skills named only in duties.
*Effect:* job importance labels. *Recommend:* keep `required`; a screener reads stated duties as
expected abilities.

**D7g. Anchor percentages.** *Controls:* where 4, 3, 2 and 1 begin. *Effect:* every pair rating.
*Recommend:* keep them for the pilot and revise only from the pilot's disagreement analysis,
under a new guidelines version.

**D7h. One-point disagreements.** *Controls:* how 1-point rating splits are resolved. *Effect:*
the adjudicated rating. *Recommend:* keep adjudicator choice. Scores stay integers and the
reasoning is recorded; averaging would create half-points the anchors do not define.

**D8. Tooling.** *Controls:* how annotators receive and return work. *Effect:* time per item and
blinding. *Recommend:* the CLI packets for the pilot. Build a helper only if pilot timings
exceed the 5.2A estimates. A helper must never pre-fill labels from the application.

**D9. Audit mechanism.** *Controls:* what tampering is evident. *Effect:* trust in freeze and
test-run history. *Recommend:* the hash chain with cross-anchoring (implemented). Export an
`audit-anchor` after every freeze and test run and send it to the supervisor. Use the MAC key
only if it can be kept off the dataset machine.

**D10a. Test fraction.** *Controls:* the share of documents held out. *Effect:* test-interval
width against dev size. *Recommend:* 0.4 for sets of 60 resumes or fewer, as the audit
proposed. Smaller test splits give intervals too wide to read.

**D10b. Test-run budget.** *Controls:* how often the frozen test split can be evaluated.
*Effect:* repeated test runs turn the test split into a development set. *Recommend:* the
implemented default of 1 run per freeze, with extra runs only by logged grants giving a reason.
Raise `max_runs_per_freeze` only for a pre-registered plan, such as one run per milestone.

**D10c. Stratification.** *Controls:* which metadata the split balances. *Effect:* on a 60-resume,
30-job fictional population over 50 seeds, stratifying by job family alone cut the worst job-family
share deviation from 0.13 to 0.01 (resumes) and 0.05 (jobs), while keeping the 0.40 test
fraction. Crossing three resume keys produced cells too small to fill and undershot the fraction
(0.31), with no balance gain. *Recommend:* resumes by `job_family,seniority` and jobs by
`job_family` at MVD size; add more keys only when each cell holds at least about 5 documents.

**D11a. Pilot agreement targets.** *Controls:* the bar the pilot must clear before the guidelines
are accepted. *Effect:* a missed target triggers a guidelines revision and a fresh pilot batch.
*Recommend:* the audit values, registered before the pilot. They are not tested against
pilot-sized samples by significance.

**D11b. Near-duplicate threshold.** *Controls:* when two documents in different splits raise a
leakage warning. *Effect:* missed near-duplicates leak test content into dev without any warning.
*Evidence* (23 synthetic pairs, `tests/fixtures/near_duplicate_pairs.json`):
* the current rule found 0 false positives and missed 8 of 12 duplicates;
* the audit rule found 0 false positives and missed 1 duplicate (a posting trimmed to its
  requirements);
* the hardest distinct pairs, postings sharing company boilerplate, scored Jaccard 0.42–0.45 and
  cosine 0.70–0.75, only about 0.05 below the audit thresholds;
* the set is small and was constructed and labelled by the framework author.

*Recommend:* adopt the audit rule as the candidate, implement the cosine part (a code change
that needs this approval), and confirm it on the pilot documents. Consider removing shared
company boilerplate before comparing jobs. Keep it a warning plus manual review, not an
automatic error.

**D11c. Retention.** *Controls:* when consented documents are deleted. *Effect:* legal and ethical
exposure, and test-split resets when deletions hit test items. *Recommend:* 12 months or the
end of the project, whichever is earlier, stated in the consent form.

**D11d. Minimum sample sizes.** *Controls:* when κ, α, intervals and category tables are shown.
*Effect:* presentation only; no label changes. *Recommend:* keep 10 and revisit when the MVD
exists.

**D11e. Span overlap.** *Controls:* lenient mention matching in agreement. *Effect:* a
secondary agreement number only. *Recommend:* keep 50 %, the audit's proposal.

**D12. Drift policy.** *Controls:* what happens when OCR output changes. *Effect:* an error
blocks evaluation until someone decides, while a warning would quietly stop testing the live OCR.
*Recommend:* keep the error. Allow `--text-source snapshot` only for reproducing earlier results,
with the drift stated in the report.

**D13. Snapshots before freezing.** *Controls:* whether a test split can be frozen without
pinned text. *Effect:* without snapshots, drift is still caught through `text_sha256`, but it
cannot be diagnosed or worked around. *Recommend:* keep the requirement.

**D14. Test authorizer.** *Controls:* who may approve held-out test runs and grants. *Effect:*
the budget is only as strong as the separation between the authorizer and the developer.
*Recommend:* the project owner or supervisor, not the rule developer. If the developer must hold
the role, every report already shows who authorized each run.
