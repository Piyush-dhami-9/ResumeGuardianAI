# Decisions awaiting project-owner approval

The evaluation framework applies the defaults below so that it can be piloted. **A default is not
approved policy unless its status reads `Approved`.** Each one stays provisional until the project
owner records a decision here.
Every evaluation report built with guidelines 2.x lists the decisions still pending.

**Owner proposals.** On 2026-11-08 the project owner proposed defaults for 15 policies. They are
drafted into guidelines 2.1 and marked *Owner proposal* below. A proposal is **not an approval**:
its status stays `Pending` until the owner approves the final documents.

**Owner directions.** On 2026-11-08 the project owner also gave policy directions for D11a, D7g and
D7i. They are drafted into guidelines 2.2 and marked *Owner direction* below. A direction is **not
an approval** either: the three decisions stay `Pending`, and their rules stay marked provisional.
Guidelines 2.1 is preserved unchanged in `guidelines-v2.1.md`.

**How to record a decision**

1. Change the status cell to `Approved YYYY-MM-DD (<owner id>)`, or to
   `Rejected YYYY-MM-DD (<owner id>): <replacement>`.
2. If the decision changes a guideline rule, or removes its "provisional" marker, release a new
   guidelines version. Records annotated under an earlier version keep their version.
3. If it changes a code default, change the constant named under "Where" in a separate,
   reviewed commit with a regression test.
4. Decide thresholds and targets **before** the data they apply to has been seen. Thresholds are
   fixed on the pilot, never on the test split.

IDs D1–D11 come from the Phase 5.2A readiness audit (§13). Letters split a decision into its
separate questions. D12–D14 were raised during Phase 5.2B; D7i, D7j and D15–D22 come from the
Phase 5.2C decision review and the owner's pilot requirements.

"Needed by" says when a decision must be made:
* **pilot:** before the pilot starts, because it changes how pilot items are written, annotated,
  rated or recorded;
* **real data:** before any non-synthetic document is collected, or before the first test split is
  frozen;
* **provisional OK:** the default can stay until pilot results exist. It is a reporting convention
  that changes no label.

"Depends on" names decisions that should be settled first or together.

## Register

| ID | Decision | Default in guidelines 2.2 (draft) | Where | Needed by | Depends on | Status |
| --- | --- | --- | --- | --- | --- | --- |
| D1 | Annotators, raters and adjudicators; whether the rule developer may annotate or adjudicate | *Owner proposal:* two independent annotators per item, at least one not the developer. Developers flagged with `is_developer` and reported | manifest, guidelines §8 | pilot | — | Pending |
| D2 | Document sources; who writes synthetic documents | *Owner proposal:* a separate synthetic document creator who does not annotate (see D18). No real documents; `DATA_POLICY.md` §1 order. Authorship is needed for the pilot; real sources only before real data | `DATA_POLICY.md` | pilot | D18 | Pending |
| D3 | Dataset size: MVD (40/20/120) or recommended (60/30/240) | None applied in code | — | real data | D15 | Pending |
| D4 | Double annotation | *Owner proposal:* pilot documents and pairs fully double (`manifest.requirements` = 2). Main-set design open | manifest | pilot | D1, D3, D6 | Pending |
| D5 | Schema 2.0 changes S1–S13; S14 | *Owner proposal:* approve S1–S13; defer S14. As implemented: S11 lacks `skill_years[]`; S6 lacks `format`. Guidelines 2.1 add two optional fields (D7f, D16) | `eval/schemas/*-v2` | pilot | D7f, D16 | Pending |
| D6 | Skill annotation granularity | *Owner proposal:* every distinct mention during the pilot | guidelines §2 | pilot | D16 | Pending |
| D7a | Coursework and certifications; academic versus professional evidence | *Owner proposal:* academic exposure separated from professional usage. Coursework stays `used`; the evidence class is derived from `section` | guidelines §2 | pilot | — | Pending |
| D7b | Experience types and which roles count | *Owner proposal:* employment, internships and volunteering kept as distinct types. Volunteer roles count only if professional and in the candidate's own field (no job needed) | guidelines §4 | pilot | — | Pending |
| D7c | Degree mapping table | *Owner proposal:* Indian qualification labels preserved; table extended (B.Arch, B.Pharm, MBBS, LLB, M.Phil, PGPM, CS, CMA); PGDM stays Diploma | guidelines §3 | pilot | D7i | Pending |
| D7d | Degree status when completion is not stated | *Owner proposal:* completion never inferred; a passed expected date is `in_progress` ("completion not established"), with a note | guidelines §3 | pilot | D17 | Pending |
| D7e | Dates without months | *Owner proposal:* July–June for year-only ranges, with dates recorded as written (year precision marks imputed months). Single year = 6 months; season = 3 months | guidelines §4 | pilot | D17 | Pending |
| D7f | Skills named only in job responsibilities | *Owner proposal:* tagged separately. `required`, with `responsibility_only: true` on every mention | guidelines §5, `job-v2` | pilot | — | Pending |
| D7g | 0–4 rating anchors and the `core` definition | *Owner direction:* "other required skills met" counts distinct canonical skills once each. Responsibility-only required skills are included; core, preferred and negated skills are excluded. With no other required skills the share is 100 %. Core skills are evaluated separately, and the score thresholds are unchanged. Builds on the earlier *Owner proposal:* non-overlapping anchors, where score = the highest row of one table that holds, raters establish core themselves (title or "mandatory"), and preferred skills never change the score | guidelines §5, §6.1, §6.2 | pilot | D7f, D7i | Pending |
| D7h | One-point rating disagreements | *Owner proposal:* documented adjudicator discretion. Choose one of the two scores by re-applying §6.2; never average. Enforced by validation | guidelines §7 | pilot | D1, D7g | Pending |
| D7i | Recognised qualification equivalence in pair ratings | *Owner direction:* a PGDM/PGPM meets an MBA or a Master's in management or business when the resume shows a two-year programme **or** AICTE approval. The approval must be of that programme or of the institution that awards it, never an unrelated approval. `level` and `qualification_label` are unchanged, and equivalence is a pair-rating judgement only. Builds on the earlier *Owner proposal:* a documented equivalence table used by raters only, with annotated levels and labels unchanged | guidelines §6.3 | pilot | D7c | Pending |
| D7j | Spoken languages | *Owner requirement:* independent of target jobs. Drafted as: always annotated, as `Language: <name>`, on every resume and job | guidelines §2, §5 | pilot | — | Pending |
| D8 | Annotation tooling | *Owner proposal:* CLI-generated packets (`export-task` / `import-task`) | `workflow.py` | pilot | D6, D16 | Pending |
| D9 | Audit mechanism | *Owner proposal:* preserve original annotations and the existing audit process (hash-chained `audit.jsonl`, cross-anchored run logs; MAC key and off-machine anchors optional) | `audit.py` | pilot | D14 | Pending |
| D10a | Test fraction | No default: `assign-splits` requires `--test-fraction` (the audit proposed 0.4) | CLI | real data | D3 | Pending |
| D10b | Held-out test-run budget | 1 run per freeze (`manifest.test_policy.max_runs_per_freeze`); more only by a logged `authorize-test-run` grant | `heldout.py` | real data | D14 | Pending |
| D10c | Split stratification | No default. Separate keys per folder are supported (`--stratify-resumes`, `--stratify-jobs`) | `splitting.py` | real data | D3, D10a | Pending |
| D11a | Pilot agreement targets (skill F1 ≥ 0.80, context and importance agreement ≥ 0.85, education ≥ 0.90, experience within ±3 months ≥ 80 %, pair ordinal α ≥ 0.67) | *Owner direction:* keep these targets, and report raw counts and denominators with every percentage. For experience, a one-sided missing figure is a miss and is never excluded. Both figures missing is "jointly unquantifiable", reported separately. Two figures agree when they differ by 3 months or less. Agreement is computed and reported; the targets and the one-sided rule are in no code or report yet | 5.2A audit §8, guidelines §8.1, `agreement.py` | pilot | D6, D7a–D7j, D11e, D15 | Pending |
| D11b | Near-duplicate threshold | Word 5-shingle Jaccard ≥ 0.8, warning only. **Differs from the audit proposal** (Jaccard ≥ 0.5 or TF-IDF cosine ≥ 0.8; the cosine part is not implemented) | `duplicates.NEAR_DUPLICATE_THRESHOLD` | real data | D2, D3, D15 | Pending |
| D11c | Retention period for consented documents | 12 months after collection or the end of the project, whichever is earlier | `DATA_POLICY.md` §7 | real data | D2 | Pending |
| D11d | Minimum sample sizes for reporting | 10 units for κ, α, agreement intervals, category tables and component correlations; 5 resumes × 3 jobs for the crossed bootstrap | `agreement.MIN_UNITS`, `harness.MIN_*` | provisional OK | — | Pending |
| D11e | Lenient span match in mention-level agreement | Overlap ≥ 50 % of the longer span | `agreement.SPAN_OVERLAP` | provisional OK | D6 | Pending |
| D12 | Extraction drift | Validation error; `--text-source snapshot` evaluates on the pinned text and reports the drift | `dataset.py`, `snapshots.py` | real data | D13 | Pending |
| D13 | Text snapshots required before freezing | Required for every test document (schema 2.0); warned otherwise | `freeze-test` | real data | — | Pending |
| D14 | Who may authorize held-out test runs and grants | Anyone given the `test_authorizer` role in the manifest | `heldout.py`, manifest | real data | D1 | Pending |
| D15 | Pilot composition | *Owner proposal:* 10 fictional resumes, 5 fictional job descriptions, 30 pairs (about 3 same-family, 2 adjacent, 1 unrelated per job), all `dev_only`; separate practice documents for training | guidelines §8 | pilot | D1, D4 | Pending |
| D16 | Recording annotation time | *Owner proposal:* `duration_minutes` per annotator and item, required on submitted records and ratings under guidelines 2.1 | `common-v2`, `ratings-v2`, `dataset.py`, `workflow.py` | pilot | D5 | Pending |
| D17 | Pilot reference date | **Decision: `2026-11-08`**, one fixed reference date for every synthetic pilot document and annotation. Basis: explicit project-owner approval | document `reference_date`, guidelines §1, §8 | pilot | — | Approved 2026-11-08 (owner) |
| D18 | Synthetic document creator independence | *Owner proposal:* a creator who is not the developer and does not annotate, rate or adjudicate the documents they write, working to a written brief | guidelines §0, §8 | pilot | D1, D2 | Pending |
| D19 | Recording disagreements before adjudication | *Owner proposal:* `adjudication-template` and `pair-adjudication-template` log the disagreement list in `audit.jsonl`; under 2.1 an adjudicated document needs that log entry; every adjudicated record must resolve every disagreement between its sources | `workflow.py`, `dataset.py` | pilot | D9 | Pending |
| D20 | Evaluation tolerances for the application | `EXPERIENCE_TOLERANCE_MONTHS = 6`, `NDCG_K = 5` | `harness.py` | real data | D7e | Pending |
| D21 | Pseudonym mapping and retention of non-document records | Not defined: who `ann01` is; how long packets, reports and audit logs are kept | `DATA_POLICY.md` | real data | D11c | Pending |
| D22 | Consent template | None exists; `DATA_POLICY.md` §1 lists what consent must cover | — | real data | D2, D11c | Pending |

## Dependencies of the guidelines 2.2 directions

The directions for D7g, D7i and D11a change no "Depends on" cell. The links below are why the
decisions should be approved together.

* **D7g → D7f.** The D7g count now names responsibility-only skills explicitly, so it relies on
  D7f's rule that such skills are `required`. Raters apply that rule themselves, from the job text;
  they never see the `responsibility_only` tag. If D7f were rejected (say, duty-only skills
  treated as preferred), the D7g direction would count skills that are no longer required. Approve
  D7f and D7g together, or revise D7g. The duty-plus-preferred-list case (open point under D7g)
  belongs to both.
* **D7g → D7i.** The education column of §6.2 uses the §6.3 equivalents. Under 2.2 an unrelated
  AICTE approval no longer establishes equivalence, so such a pair has education *not met* and
  scores at most 2. The thresholds are not affected.
* **D7i → D7c.** D7i assumes that PGDM and PGPM map to `Diploma`, with the wording kept in
  `qualification_label` (D7c). If D7c mapped them to `Master`, every PGDM would meet an MBA
  requirement through its level alone, and the D7i conditions would never apply. 2.2 does not
  change the §3 mapping table. It rewords only the one-year PG Diploma row of the §6.3 table.
* **D7h → D7g.** One-point adjudication re-applies §6.2, so adjudicators use the D7g count too.
* **D11a targets.** The targets measure the rules of D6, D7a–D7j and D11e on the pilot of D15, as the
  register states. The experience target depends on D7e, which says how months are counted. Its
  ±3 months applies between annotators. It is not D20's ±6-month tolerance for the application,
  which 2.2 leaves unchanged.

## Review of every decision

Each entry gives what the decision controls, its effect, and a recommendation with the reasoning.
A recommendation is advice to the owner, not a decision. *Owner proposal* repeats what the owner
proposed on 2026-11-08; it is not an approval.

**D1. People.** *Controls:* who labels, rates and adjudicates, and whether the developer may.
*Effect:* a developer-annotated reference is circular, because it reflects the rules being
tested; the developer's involvement is reported as a limitation. Validation checks roles, and warns
when an adjudicator also annotated the item. Nothing stops the developer adjudicating. *Owner
proposal:* two independent annotators, at least one not the developer. *Recommend:* approve, and
apply the same rule to raters. The developer never adjudicates test items, as a procedure. *Depends
on:* nothing.

**D2. Sources.** *Controls:* where documents come from, and who writes the synthetic ones.
*Effect:* synthetic documents limit realism; real documents bring consent, retention and privacy
duties; developer-written documents favour cases the rules already handle. *Owner proposal:* a
separate synthetic document creator who does not annotate. *Recommend:* approve the authorship
part for the pilot (D18). Admit consented real documents only after the acceptance criteria in
5.2A §15 are met. *Depends on:* D18.

**D3. Size.** *Controls:* how many resumes, jobs and pairs. *Effect:* determines interval widths;
with 40 resumes the skill-F1 interval is roughly ±0.05–0.08. *Recommend:* MVD 40/20/120 first,
then extend to 60/30/240 if the pilot timings allow. *Depends on:* D15 (timings).

**D4. Double-annotation design.** *Controls:* `manifest.requirements`. *Effect:* agreement can
only be measured on doubly annotated items, and single items become references without a check.
`manifest.requirements` is one number per folder and a shortfall only warns, so the cost-reduced
main-set design (test double, dev 1 + 30 % double) cannot be expressed without a code change.
*Owner proposal:* fully double for pilot documents and pairs. *Recommend:* approve for the pilot;
decide the main-set design from pilot timings. *Depends on:* D1, D3, D6.

**D5. Schema 2.0.** *Controls:* the record format. *Effect:* changing it after annotation starts
forces migration. As implemented, S11 has `min_years_span` and `min_years_preferred` but not
`skill_years[]` ("3 years of AWS" is not recorded); S6 has no `format` field (it is derivable from
the file extension). Guidelines 2.1 add two optional fields: `responsibility_only` (D7f) and
`duration_minutes` (D16). Both are backward compatible: every existing record stays valid.
*Owner proposal:* approve S1–S13; defer S14. *Recommend:* approve, recording that `skill_years[]`
is not collected in the pilot. *Depends on:* D7f, D16.

**D6. Skill granularity.** *Controls:* every mention, or one per (skill, context, section).
*Effect:* every mention costs about 30–40 % more resume time and enables span-level agreement.
Set-level F1, the primary measure, works either way. *Owner proposal:* every distinct mention
during the pilot. *Recommend:* approve; decide the main-set scheme from the recorded durations
(D16). *Depends on:* D16.

**D7a. Academic exposure and professional usage.** *Controls:* how coursework and certifications
are labelled, and how they are told apart from work use. *Effect:* coursework stays `used`, so
recall for students and career changers is unchanged. The derived classes (professional =
`experience` section; academic = `education` or `certifications` only; project or claimed =
other sections) allow both views to be reported. **Bias note:** the application counts every
mention, so coursework counted as `used` agrees with it by construction. **Not yet implemented:**
reports do not yet split skill F1 by evidence class; that needs an approved evaluation change.
Personal and academic projects both fall under `projects` and cannot be told apart without a
schema field. *Owner proposal:* separate academic exposure from professional usage.
*Recommend:* approve the section-based separation, and add the report split before the MVD.
*Depends on:* nothing.

**D7b. Experience types.** *Controls:* `employment_type` and which roles add to
`experience_months`. *Effect:* it changes the experience reference directly. Keeping types
distinct lets totals be recomputed under other definitions (e.g. without internships). The v2.0
volunteer rule ("in the target domain") could not be applied, because resume annotation never sees
a job. 2.1 judges it from the resume: professional in nature and in the candidate's own field.
*Owner proposal:* preserve employment, internships and volunteering as distinct experience types.
*Recommend:* approve. *Depends on:* nothing.

**D7c. Degree mapping.** *Controls:* the `level` for regional or unusual qualifications.
*Effect:* it changes education accuracy directly. PGDM stays Diploma; the label is kept in
`qualification_label`. The application does not detect "PGDM" at all, and maps SSC to High School,
which the table does not; both will show as application errors, correctly. *Owner proposal:*
preserve Indian qualification labels. *Recommend:* approve the extended table; add any degree the
pilot meets in a new version. *Depends on:* D7i.

**D7d. Degree completion.** *Controls:* `status` when the document does not establish
completion. *Effect:* `completed` now needs evidence, so a passed expected date is `in_progress`
("completion not established") and does not count towards the highest completed level. This
reverses v2.0. **Bias note:** the application reads every "expected" as in progress, so these
cases now agree with it by construction. The schema has no "unknown" status; adding one would be a
schema change. *Owner proposal:* do not infer degree completion without supporting evidence.
*Recommend:* approve. Set pilot reference dates (D17) so that the case is rare and deliberate.
*Depends on:* D17.

**D7e. Dates without months.** *Controls:* the months counted for "2019 – 2021", "2022" and
"Summer 2022". *Effect:* experience months are within ±6 months of either extreme for year-only
ranges. Recording dates as written (year precision) marks the imputed roles without a schema
change. **Bias note:** the July–June rule and the season months are the application's own
conventions, so these roles agree by construction. Report them separately (their year precision
identifies them). Single years: the application ignores them, so the 6-month rule is not circular.
*Owner proposal:* retain July–June and mark dates as imputed. *Recommend:* approve, including the
single-year and season rules added for the pilot. *Depends on:* D17.

**D7f. Responsibility-only skills.** *Controls:* the importance and tag of skills named only in
duties. *Effect:* job importance labels, and a `responsibility_only` tag on every such mention, so
their effect can be measured separately. Validation rejects partial tagging and tagged skills that
are not `required`. **Bias note:** the application treats unmarked sentences as required, so these
skills agree by construction. **Not yet implemented:** reports do not yet split by the tag.
*Owner proposal:* tag responsibility-only skill mentions separately. *Recommend:* approve, and add
the report split before the MVD. *Depends on:* nothing.

**D7g. Rating anchors.** *Controls:* every pair rating. *Effect:* v2.0's anchors overlapped (a job
listing 10 skills, with 2 missing, fitted both 3 and 4) and relied on `core` marks that raters
never see. 2.1 uses one table: the score is the highest row whose conditions hold, so each pair
fits exactly one score. Raters establish core skills themselves (named in the title or called
mandatory). Preferred skills no longer raise a score: v2.0 allowed one point, which would make the
table ambiguous again. *Owner proposal:* non-overlapping relevance anchors.

*Owner direction (2026-11-08, drafted in guidelines 2.2 §6.1, not an approval):*
* "Other required skills met" counts the distinct canonical required skills that are not core.
* It includes responsibility-only skills.
* Each skill counts once, however often it is mentioned.
* Core, preferred and negated skills are excluded.
* With no other required skills the share is 100 %.
* Core skills stay a separate condition.
* The thresholds (80 / 60 / 30 % and 1.00 / 0.75 / 0.40) are unchanged.

*Effect:* in the second worked example in §6.2, the rule gives 2 of 3 = 66.7 %, which is score 3.
Leaving out the responsibility-only skill would give 50 % (score 2). Counting mentions would give
80 % (score 4).

*Open point for the owner.* Take a skill named in the duties and also in a preferred list ("you
will use Redis"; "Redis is a plus"). It is not responsibility-only under D7f. §5 does not say
whether its duty mention is annotated `required`, so 2.2 does not say whether it enters this count.

*Recommend:* approve the direction, and settle the open point together with D7f. Revise the
thresholds only from the pilot's disagreement analysis. *Depends on:* D7f, D7i.

**D7h. One-point disagreements.** *Controls:* how 1-point rating splits are resolved. *Effect:* the
adjudicated rating on roughly a third of pairs. Validation already requires one of the two scores.
2.1 adds the documented procedure: re-establish the facts, re-apply the table, record which facts
the raters read differently. *Owner proposal:* retain documented adjudicator discretion.
*Recommend:* approve, and report how often the higher score is chosen, so a direction bias would
be visible. *Depends on:* D1, D7g.

**D7i. Recognised qualification equivalence.** *Controls:* whether a qualification meets a
differently named degree requirement in ratings (e.g. a two-year PGDM for "MBA required").
*Effect:* removes rating splits that come from policy rather than fit, without changing the
annotated `level`. Equivalence needs evidence: a PGDM is equivalent only when a two-year programme
or AICTE approval is stated. *Owner proposal:* preserve Indian qualification labels and document
recognised equivalence for pair evaluation.

*Owner direction (2026-11-08, drafted in guidelines 2.2 §6.3, not an approval):*
* A two-year programme **or** stated AICTE approval is sufficient.
* At least one of the two must be supported by evidence in the resume.
* The AICTE approval must be of that PGDM/PGPM programme, or of the institution that awards it.
  An unrelated approval, such as that of the candidate's B.Tech college, does not count.
* `level` and `qualification_label` are unchanged.
* Equivalence stays a pair-rating judgement only.

The 2.1 row already accepted either condition. What 2.2 adds is the evidence requirement and the
scope of the approval.

*Points the direction leaves open, drafted conservatively in 2.2:*
1. *Dates as evidence.* Whether start and end dates alone show a two-year programme is not
   settled. Raters apply the §6.2 uncertainty rule.
2. *Other bodies.* Approval or accreditation by a body other than AICTE does not meet the approval
   condition, because the direction names only AICTE.
3. *One-year programmes.* Either condition is enough, so a PGDM/PGPM stated to be one year long
   still qualifies if AICTE approval of it is stated. To keep the rows of §6.3 from conflicting,
   2.2 limits the one-year "PG Diploma" row to diplomas other than a PGDM or PGPM.
4. *Other Master's requirements.* A Master's requirement in another field, or one naming no field,
   is not met by a PGDM/PGPM under the table as written.

*Recommend:* approve the direction and confirm points 1–4 for the pilot. Extend the table from
pilot cases. *Depends on:* D7c.

**D7j. Spoken languages.** *Controls:* whether languages such as Hindi or German are skills.
*Effect:* v2.0 annotated them "only if the job asks", which resume annotators cannot know. 2.1
always annotates them as `Language: <name>`. The prefix keeps them apart from programming
languages and outside the skills database, so they lower `recall_including_out_of_database` but
not in-database F1. *Owner requirement:* annotate independently of target jobs. The choice of
*always* (rather than *never*) is the reviewer's, not the owner's. *Recommend:* approve "always",
so that a job asking for a language can be matched. *Depends on:* nothing.

**D8. Tooling.** *Controls:* how annotators receive and return work. *Effect:* time per item and
blinding. Packets hold texts and blank templates only, and pair order is shuffled per rater. A
helper must never pre-fill labels from the application. *Owner proposal:* CLI-generated annotation
packets. *Recommend:* approve; revisit only if recorded durations exceed the 5.2A estimates.
*Depends on:* D6, D16.

**D9. Audit mechanism.** *Controls:* what tampering is evident. *Effect:* trust in the annotation,
freeze and test-run history. Individual records are immutable after import and hash-locked by
adjudication. *Owner proposal:* preserve original annotations and the existing audit process.
*Recommend:* approve. Export an `audit-anchor` after every freeze and test run and send it to the
supervisor. Use the MAC key only if it can be kept off the dataset machine. *Depends on:* D14.

**D10a. Test fraction.** *Controls:* the share of documents held out. *Effect:* test-interval
width against dev size. *Recommend:* 0.4 for sets of 60 resumes or fewer, as the audit proposed.
Smaller test splits give intervals too wide to read. *Depends on:* D3.

**D10b. Test-run budget.** *Controls:* how often the frozen test split can be evaluated.
*Effect:* repeated test runs turn the test split into a development set. *Recommend:* the
implemented default of 1 run per freeze, with extra runs only by logged grants giving a reason.
Raise `max_runs_per_freeze` only for a pre-registered plan, such as one run per milestone.
*Depends on:* D14.

**D10c. Stratification.** *Controls:* which metadata the split balances. *Effect:* on a 60-resume,
30-job fictional population over 50 seeds, stratifying by job family alone cut the worst job-family
share deviation from 0.13 to 0.01 (resumes) and 0.05 (jobs), while keeping the 0.40 test
fraction. Crossing three resume keys produced cells too small to fill and undershot the fraction
(0.31), with no balance gain. *Recommend:* resumes by `job_family,seniority` and jobs by
`job_family` at MVD size; add more keys only when each cell holds at least about 5 documents.
*Depends on:* D3, D10a.

**D11a. Pilot agreement targets.** *Controls:* the bar the pilot must clear before the guidelines
are accepted. *Effect:* a missed target triggers a guidelines revision and a fresh pilot batch on
new items. At pilot size, education ≥ 0.90 on 10 resumes allows at most one disagreement.

*Owner direction (2026-11-08, drafted in guidelines 2.2 §8.1, not an approval):*
* The five targets are kept as proposed.
* Raw counts and denominators are shown with every percentage.
* For experience, a one-sided missing figure counts as a miss and is never silently excluded.
* Both figures missing is "jointly unquantifiable", reported separately.
* Two figures agree when they differ by no more than 3 months.

In the worked example in §8.1, this gives 7 of 9 (77.8 %), a miss. Dropping the one-sided resume
would have given 7 of 8 (87.5 %), a pass.

*Two clarifications added in drafting*, for the owner to confirm:
* a target is met on the unrounded fraction;
* context agreement and importance agreement are two separate figures, each ≥ 0.85, as in the
  5.2A audit.

*Not yet implemented.* `agreement.py` reports `experience.experience_months.within_3` over
resumes with both figures only. It reports `experience_months_missing_for_one` separately, and it
does not count jointly unquantifiable resumes. The D11a figure can be derived from these fields:
* agreeing = `within_3` × `n`;
* denominator = `n` + `experience_months_missing_for_one`;
* jointly unquantifiable = `documents` − `n` − `experience_months_missing_for_one`.

Reporting it directly, with the targets, is an evaluation change that needs approval.

*Open points for the owner:*
1. Which skill F1 the target uses. The draft reads it as both the resume used-skill set F1
   (`used_skill_set`) and the job skill set F1 (`skill_set`), over all skills, in and outside the
   database.
2. Whether a target applies to each annotator pair or to all pairs pooled. Reports are per pair,
   and this matters only if the pilot uses more than two annotators.
3. The miss procedure recommended below is not part of the direction, so 2.2 does not contain it.

*Recommend:* register the targets as directed before the pilot, and confirm open points 1–3. Add
a miss procedure: a miss leads first to reading the disagreement list, and to a revision only when
the disagreements share a cause. *Depends on:* D6, D7a–D7j, D11e, D15.

**D11b. Near-duplicate threshold.** *Controls:* when two documents in different splits raise a
leakage warning. *Effect:* missed near-duplicates leak test content into dev without any warning.
*Evidence* (23 synthetic pairs, `tests/fixtures/near_duplicate_pairs.json`):
* the current rule found 0 false positives and missed 8 of 12 duplicates;
* the audit rule found 0 false positives and missed 1 duplicate (a posting trimmed to its
  requirements);
* the hardest distinct pairs, postings sharing company boilerplate, scored Jaccard 0.42–0.45 and
  cosine 0.70–0.75, only about 0.05 below the audit thresholds;
* the set is small and was constructed and labelled by the framework author.

*Recommend:* adopt the audit rule as the candidate, implement the cosine part (a code change that
needs this approval), and confirm it on the pilot documents. Keep it a warning plus manual review,
not an automatic error. *Depends on:* D2, D3, D15.

**D11c. Retention.** *Controls:* when consented documents are deleted. *Effect:* legal and ethical
exposure, and test-split resets when deletions hit test items. *Recommend:* 12 months or the end
of the project, whichever is earlier, with the project end written as a calendar date in the
consent form. *Depends on:* D2.

**D11d. Minimum sample sizes.** *Controls:* when κ, α, intervals and category tables are shown.
*Effect:* presentation only; no label changes. At pilot size, job-level figures (5 jobs) show
"not reported". *Recommend:* keep 10 and revisit when the MVD exists. *Depends on:* nothing.

**D11e. Span overlap.** *Controls:* lenient mention matching in agreement. *Effect:* a secondary
agreement number only. *Recommend:* keep 50 %, the audit's proposal. *Depends on:* D6.

**D12. Drift policy.** *Controls:* what happens when OCR output changes. *Effect:* an error blocks
evaluation until someone decides, while a warning would quietly stop testing the live OCR.
*Recommend:* keep the error. Allow `--text-source snapshot` only for reproducing earlier results,
with the drift stated in the report. *Depends on:* D13.

**D13. Snapshots before freezing.** *Controls:* whether a test split can be frozen without pinned
text. *Effect:* without snapshots, drift is still caught through `text_sha256`, but it cannot be
diagnosed or worked around. *Recommend:* keep the requirement. *Depends on:* nothing.

**D14. Test authorizer.** *Controls:* who may approve held-out test runs and grants. *Effect:* the
budget is only as strong as the separation between the authorizer and the developer; an id
records a claim, not an identity. *Recommend:* the supervisor, or the owner if the owner is not
the developer. If owner and developer are the same person, give the role to the supervisor or
state the limitation in the pre-registration. *Depends on:* D1.

**D15. Pilot composition.** *Controls:* what the pilot contains. *Effect:* 10 resumes and 5 jobs
fully doubled give agreement estimates for the guidelines (not accuracy figures) at about 40
person-hours (5.2A §12). Pilot documents are `dev_only` and never reused for test; a re-pilot uses
new documents. *Owner proposal:* 10 fictional resumes, 5 fictional job descriptions and 30 pairs.
*Recommend:* approve, with 6 pairs per job (about 3 same-family, 2 adjacent, 1 unrelated) and
separate practice documents for training. *Depends on:* D1, D4.

**D16. Annotation time.** *Controls:* whether the time each person spends on each item is
recorded. *Effect:* D3, D4, D6 and D8, and audit §15.7, depend on pilot timings. Guidelines 2.1
records `duration_minutes` (whole minutes, 1–480) on individual records and on each rating, and
optionally on adjudications. Packet import and validation refuse a submitted 2.1 record or rating
without it. Records under 2.0 are unaffected. *Owner proposal:* record annotation duration per
annotator and item. *Recommend:* approve. *Depends on:* D5.

**D17. Pilot reference date.** *Controls:* the date against which "Present", "expected" and
experience months are judged for every pilot document. *Effect:* one fixed date removes
differences between documents and annotators, and lets the creator write the documents
consistently. *Recommend:* a date shortly after the documents will be written, so that "Present"
roles and "expected" degrees are unambiguous. **Decision: `2026-11-08` (8 November 2026),
approved 2026-11-08 by explicit project-owner approval.** Every synthetic pilot document has
`reference_date: "2026-11-08"`, and every pilot annotation and rating is judged as of that date.
*Depends on:* nothing.

**D18. Creator independence.** *Controls:* who writes the synthetic documents. *Effect:* a creator
who also annotates knows the intended answers, and a developer-creator writes towards the rules.
Validation records `author_role` and warns on developer-written documents, but cannot check that
the creator is not among the annotators: that is a procedure. *Owner proposal:* a separate
synthetic document creator who does not annotate. *Recommend:* approve, and give the creator a
written brief based on the 5.2A coverage matrix. *Depends on:* D1, D2.

**D19. Disagreements before adjudication.** *Controls:* whether the list of disagreements is fixed
before anyone resolves them. *Effect:* `adjudication-template` and `pair-adjudication-template` log the list
(disputed fields, or each rater's score, plus a hash of the full values) in `audit.jsonl`. Every
adjudicated document record must resolve every disagreement between its sources (all schema 2.0
records), and under 2.1 a non-illustrative adjudicated document must match a logged list for the
same source hashes. Pair outcomes are checked against the ratings themselves (method and score
rules), not against the log. *Owner proposal:* record disagreements before adjudication and
preserve all original annotations. *Recommend:* approve. *Depends on:* D9.

**D20. Evaluation tolerances.** *Controls:* when the application's experience estimate counts as
correct (±6 months), and the ranking cut-off (NDCG@5). *Effect:* changing either after results are
seen is tuning. *Recommend:* keep both and pre-register them with the 5.3 baseline. *Depends on:*
D7e.

**D21. Pseudonyms and non-document records.** *Controls:* where the mapping from `ann01` to a person
is kept, and how long packets, reports and audit logs are kept. *Effect:* without a rule, the
mapping may end up beside the data. *Recommend:* keep the mapping with the consent records, outside
the repository and `eval/data/`. Delete packets after import (already stated). Keep reports and
audit logs until the end of the project. *Depends on:* D11c.

**D22. Consent template.** *Controls:* the wording real participants agree to. *Effect:* audit §15.6
requires an approved template before any real collection. *Recommend:* draft one covering
`DATA_POLICY.md` §1 and the retention date (D11c). *Depends on:* D2, D11c.
