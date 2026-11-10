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

**Owner approval of D23.** On 2026-11-09 the project owner approved D23, independent annotator
reference accuracy, as a new decision. On 2026-11-10 the owner approved an amendment adding D23's
eligibility and missing-value policy; the 2026-11-10 amendment governs the current decision as a
whole. D17 and D23 are the only `Approved` decisions. D20 is unchanged.

**Phase 5.2C owner clarifications.** On 2026-11-09 the project owner answered the 20 questions of the
Phase 5.2C policy reconciliation and resolved further review issues. They are recorded under
"Phase 5.2C owner clarifications (2026-11-09)" below. Each is an *Owner direction — Pending*, **not
an approval**: no status changes because of them, and none is yet drafted into the guidelines,
schemas or code. The exception is the D23 eligibility and missing-value policy at the end of that
section, which the owner approved on 2026-11-10 as an amendment to D23. Q5 (duration) was also
implemented on 2026-11-10, under a separate owner implementation direction; it stays an *Owner
direction — Pending*, and D16 stays `Pending`.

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
Phase 5.2C decision review and the owner's pilot requirements. D23 was added on 2026-11-09 by
the project owner and amended by the owner on 2026-11-10.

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
| D16 | Recording annotation time | *Owner proposal:* `duration_minutes` per annotator and item, required on submitted records and ratings under guidelines 2.1. As implemented since 2026-11-10 (owner implementation direction, Q5): optional under every guidelines version; a missing value is `null` or absent, never 0, and invalidates nothing | `common-v2`, `ratings-v2`, `dataset.py`, `workflow.py` | pilot | D5 | Pending |
| D17 | Pilot reference date | **Decision: `2026-11-08`**, one fixed reference date for every synthetic pilot document and annotation. Basis: explicit project-owner approval | document `reference_date`, guidelines §1, §8 | pilot | — | Approved 2026-11-08 (owner) |
| D18 | Synthetic document creator independence | *Owner proposal:* a creator who is not the developer and does not annotate, rate or adjudicate the documents they write, working to a written brief | guidelines §0, §8 | pilot | D1, D2 | Pending |
| D19 | Recording disagreements before adjudication | *Owner proposal:* `adjudication-template` and `pair-adjudication-template` log the disagreement list in `audit.jsonl`; under 2.1 an adjudicated document needs that log entry; every adjudicated record must resolve every disagreement between its sources | `workflow.py`, `dataset.py` | pilot | D9 | Pending |
| D20 | Evaluation tolerances for the application | `EXPERIENCE_TOLERANCE_MONTHS = 6`, `NDCG_K = 5` | `harness.py` | real data | D7e | Pending |
| D21 | Pseudonym mapping and retention of non-document records | Not defined: who `ann01` is; how long packets, reports and audit logs are kept | `DATA_POLICY.md` | real data | D11c | Pending |
| D22 | Consent template | None exists; `DATA_POLICY.md` §1 lists what consent must cover | — | real data | D2, D11c | Pending |
| D23 | Independent annotator reference accuracy | **Decision:** each annotator must independently achieve at least 80 % accuracy within ±3 months of the adjudicated experience reference. Accuracy is calculated and reported separately for each annotator; pooling annotators is prohibited. The eligible denominator is reported. The measure evaluates annotation accuracy; it does not alter the production ATS scoring system or D20's application tolerance. Eligibility and missing values: every experience item with a valid numeric adjudicated reference is included; missing, omitted or non-numeric annotator estimates count as incorrect when the adjudicated reference is valid; cases without a reliable adjudicated reference are excluded; excluded and unadjudicable cases are reported separately, alongside each annotator's eligible denominator; accuracy is calculated independently for each annotator and results are never pooled. Basis: explicit project-owner approval. Core wording first approved 2026-11-09; eligibility and missing-value policy approved by the project owner on 2026-11-10, and the 2026-11-10 amendment governs the current decision as a whole. Not in guidelines 2.2, and no code computes it yet | — | pilot | D7e, D17 | Approved 2026-11-10 (owner) |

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

## Phase 5.2C owner clarifications (2026-11-09)

**Status of this section.** Every item below is an *Owner direction — Pending*, except the final
subsection, the D23 eligibility and missing-value policy, which the owner approved on 2026-11-10 as
an amendment to D23. Each pending item records the
policy the project owner intends; it is **not an approval**, and it authorizes no change to the
guidelines, schemas, code, tests or data. No decision status changes because of it. The only
approval given on 2026-11-09 is D23 (see its review). Where a direction differs from the "Default in
guidelines 2.2 (draft)" column of the register (for example D1, D7d, D7i, D11a, D11d, and the
deletion procedure in `DATA_POLICY.md` §7), that column still describes guidelines 2.2 until the
direction is drafted into a new guidelines version and approved. Q5 is the exception: on
2026-11-10 the owner directed that it be implemented, so the code, the schema description, the
guidelines 2.2 draft and the D16 entries already follow it. That is not an approval of D16.

### Q1. Ongoing-month experience (D17, D7e)

* D17 remains limited to its already-approved reference date, `2026-11-08`. Its scope is not
  expanded.
* The ongoing-month rule is a separate pending rule: experience is counted through the last
  complete calendar month before the reference date.

### Q2. Application tolerance and annotator reference accuracy (D20, D23)

* D20 is unchanged: the application's experience tolerance stays ±6 months.
* D23 (approved) separately governs annotator reference accuracy: at least 80 % within ±3 months
  of the adjudicated reference, assessed independently for each annotator.

### Q3. Blind two-stage adjudication

* Applies to every item formally referred for adjudication: resume documents, job descriptions,
  pair ratings, and unanimous pair ratings referred for another reason.
* Stage 1: a blind, independent assessment by the adjudicator, stored immutably.
* Stage 2: both original submissions are revealed, and the final decision, rationale and evidence
  are recorded.
* Original assessments are never overwritten.

### Q4. Order of D19 logging and adjudication (D19)

1. Both annotators submit, and their records are locked.
2. D19 records the disagreements, affected fields, source hashes and timestamps, without exposing
   the submissions.
3. The adjudicator performs the blind Stage 1.
4. Stage 2 reveals both submissions and records the final determination, rationale and evidence.

For a unanimous item referred for another reason, D19 records the referral reason, not a fabricated
disagreement.

### Q5. Duration (D16)

* `duration_minutes` is optional under every guidelines version, including 2.1, for annotations,
  pair ratings and adjudications.
* A missing duration is `null`, never zero, and does not invalidate a submission.
* Historical values are not invented and existing records are not altered.
* Duration is supplementary metadata. It cannot affect scores, labels or thresholds.
* Reports state the duration coverage.

*Implemented 2026-11-10* under the owner's implementation direction: validation and packet import
no longer require `duration_minutes` under any guidelines version, and the schema description,
the guidelines 2.2 draft and `eval/README.md` say so. A recorded value stays whole minutes from 1
to 480, so 0 is rejected rather than read as missing. Erratum E1 in [`ERRATA.md`](ERRATA.md)
supersedes the sentence of the preserved `guidelines-v2.1.md` that made the field required, and
every evaluation report now states the duration coverage of individual annotations, pair ratings
and adjudications as supplementary metadata. This is not an approval: D16 stays `Pending`.

### Q6. Developer adjudication (D1)

* Developer adjudication is prohibited for every dataset, including illustrative and pilot
  datasets.
* The developer may annotate when identified as a participant.
* The CLI and the direct Python API must both reject a developer acting as adjudicator.
* An independent adjudicator is mandatory.

### Q7. Preferred and responsibility-only skills (D7f, D7g)

* Explicit preferred classification takes precedence unless the skill is separately required.
* Preferred list plus responsibilities, without separate required evidence: preferred.
* Required list plus preferred list plus responsibilities: required.
* Responsibilities only: responsibility-only required.
* Required list plus responsibilities: required.
* Responsibility-only skills count once per distinct canonical skill in the non-core denominator.
  Preferred, negated and core skills are excluded from that denominator.
* `responsibility_only` is true only when the skill appears exclusively in the responsibilities,
  not in required, preferred or core evidence.

### Q8. Negation representation (D5)

* The existing schema is kept. No separate polarity field is added, and S14 is not introduced.
* `negated` stays the existing annotation value for polarity or context, not a positive importance.
* Negated skills are excluded from positive importance agreement and positive skill F1.
* Resume negation is evaluated through resume-context agreement.

### Q9. Legacy importance agreement

* Binary required-versus-preferred agreement is the primary importance metric.
* The legacy three-way required/preferred/negated metric is kept as a supplementary diagnostic
  only. It has no acceptance threshold and no pass/fail effect.
* Negation is evaluated separately.

### Q10. Recognition by authorities other than AICTE (D7i)

* Both annotators independently verify recognition and relevance using authoritative evidence.
* They record the authority, the source URL or document reference, the date checked, the
  institution and programme covered, and what the evidence establishes.
* Unverified, ambiguous, conflicting or insufficient evidence stays uncertain and is referred for
  adjudication.
* The independent adjudicator reviews the evidence and records the determination and rationale.
* An institution's marketing claims alone are insufficient.

### Q11. Referral of unanimous pair ratings (D7i, D19)

* Unanimous pair ratings may be referred for adjudication, with the referral reason recorded (for
  example D7i, PGDM equivalence).
* D19 records the referral before the blind assessment, without revealing the original ratings.
* Both original ratings are preserved immutably.
* The adjudicator may confirm or change the score, with documented evidence and rationale.

### Q12. Education status and institution placeholders (D7d)

* `in_progress`: the candidate is pursuing the qualification, or completion has not been
  established although the expected date has passed.
* `unknown`: the available evidence cannot establish either status.
* Graduation is never inferred from a calendar date.
* Institutions use the existing placeholder convention (for example `University B`). The form
  `organization_label_001` is not introduced.
* A data steward assigns stable institution placeholders before annotation, so both annotators
  receive identical pseudonymized documents. For synthetic documents, the independent creator puts
  the placeholder directly in the source document.
* Real-name mappings are kept outside evaluation records, with access restricted to the data
  steward. The data steward does not annotate, rate or adjudicate.
* Missing institution information stays absent.

### Q13. Education record matching

* Qualification labels are normalized with a frozen, versioned normalization table plus basic text
  normalization. Approved equivalents (for example B.Tech and Bachelor of Technology) map to one
  canonical label. Similar-sounding qualifications are not automatically equivalent.
* Mandatory targets, as matched-record micro agreement: qualification level, normalized
  qualification label and completion status.
* Unmatched records are reported separately through directional precision and recall. They are not
  automatically disagreements.
* A qualification missed entirely by one annotator is excluded from the matched-record attribute
  denominator, and is reflected in the coverage and directional precision and recall diagnostics.
* Macro agreement is supplementary. Resumes without matched records are reported separately.

### Q14. Candidate-stated experience targets

* Exact and bounded-range candidate-stated claims have separate targets, assessed separately and
  never pooled. Each applicable target requires at least 80 % within ±3 months.
* A category with zero eligible cases is reported as `Not Applicable — no eligible cases`. It is not
  a failure, and it does not make the overall result Not Evaluable.
* Each category's denominator and coverage are reported.
* The creator's brief may ask for examples of both claim types without revealing expected labels.
  The dataset is not forced to manufacture cases.

### Q15. Experience units and discrepancy

* Stated years are converted to months by multiplying by 12.
* Discrepancy = calculated experience − candidate-stated experience.
* The original wording and the normalized values are both preserved.

### Q16. Resume skill F1

* Annotator-agreement F1 includes positive, non-negated mentions in the `used`, `aspirational` and
  `incidental` contexts.
* The application-accuracy calculation is unchanged and uses `used` only.
* Lexical coincidences that are not skill mentions are not annotated as skills: "Go getter" is not
  evidence of Go programming ability.

### Q17. Mention matching (D11e)

* A valid match overlaps by at least 50 % of the longer span.
* Matching is one-to-one: first maximize the number of valid matches, then the total overlap.
* Remaining ties are broken deterministically by earliest start, then earliest end.

### Q18. Confidence intervals and minimum sample sizes (D11d)

* Point estimates of Cohen's κ and Krippendorff's α need at least 10 eligible units. Below 10 they
  are reported as N/A, with the reason.
* Confidence intervals may be reported below 10 units when a metric-specific method supports a
  defensible interval. Small samples and wide or unstable intervals are flagged.
* Confidence-interval bounds are not acceptance gates.
* Other metrics use method-specific validity criteria; there is no universal minimum sample size.
* Exact interval methods stay provisional until they are validated and documented.

### Q19. Withdrawal and privacy (D9, D11c)

* Privacy deletion takes precedence over preserving the audit chain.
* Delete the source document and every identifiable or reconstructive per-document record:
  extracted text, annotations, ratings, adjudications, packets, document-specific audit entries,
  identifiable reports and document-specific hashes.
* Consent ids are never kept in reset reasons; use a generic reason such as `consent withdrawn`.
* No identifying tombstones are kept.
* Off-machine audit anchoring is disabled under the current local-only storage policy.
* The active local audit chain is rebuilt from the remaining eligible records. Run-log references
  and reports containing withdrawn document identifiers or retired chain hashes are purged. Only a
  non-identifying maintenance event is recorded.
* After a withdrawal, a new dataset version and a new frozen test-split checksum are created.
  Remaining split assignments are kept: the withdrawn item is removed without automatically
  re-stratifying the remaining documents.
* The consumed test-run budget is carried forward. A withdrawal-driven re-freeze does not grant a
  fresh test run.
* Only genuinely anonymized aggregates that cannot reasonably reconstruct the withdrawn document are
  kept.
* This direction supersedes the earlier instruction to mark identifiable reports as superseded.
* Limitation to document: a local-only hash chain does not give independent tamper evidence
  equivalent to an external anchor.

### Q20. Access control

* Access controls apply from the synthetic pilot onwards.
* Individual authenticated application accounts, with pseudonymous evaluation ids.
* Server-side role-based access control and authorization on every protected operation.
* No cross-annotator visibility before the permitted stage.
* Access and submission logs are kept.
* The independent creator is excluded from evaluation access.
* A local, self-hosted application server on the designated evaluation machine, with documents and
  annotations stored locally. No cloud hosting, external identity provider, hosted database,
  external analytics, telemetry or external API dependency.
* The server binds to localhost by default. Access from other machines or an on-premises network
  needs a separate architecture and consent decision.
* OS-level accounts alone are insufficient.

### Additional review issues

The reconciliation review raised eight further issues.

Five are resolved inside the answers above:
* issue 1, institution placeholders: Q12;
* issue 2, withdrawal against the audit chain: Q19;
* issue 3, the local server: Q20;
* issue 5, resume F1 against application accuracy: Q16;
* issue 6, stated-experience categories with no cases: Q14.

Issue 8 is resolved partly in Q13 (education records missed by one annotator) and partly below.
Issues 4, 7 and 8 are recorded here:
* **Job-description negation agreement (issue 4).**
  * A separate mandatory reporting metric: binary polarity, negated versus non-negated.
  * It reports raw agreement, confusion counts and the denominator, per job description and in
    aggregate. No pass/fail threshold is approved for it.
  * Positive importance agreement stays restricted to non-negated skills. The legacy three-way
    metric stays supplementary. No schema field and no S14.
* **Referral authority and mandatory referral (issue 7).** *Owner direction — Pending.*
  1. Every disagreement on an evaluation-relevant document or pair field is automatically referred
     for adjudication.
  2. Either annotator may request referral of a unanimous item.
  3. The data steward may initiate referral of a unanimous item when there is a documented policy
     reason.
  4. The data steward records and routes referrals but must not act as the adjudicator.
  5. D19 records the referral before blind Stage 1 assessment, without exposing original
     submissions or ratings.
  6. No referral may be silently suppressed.

  These rules apply alongside the existing two-stage blind adjudication procedure (Q3, Q4, Q11).
  The original annotator submissions are preserved immutably. This direction does not authorize
  implementing the referral workflow.
* **General experience cutoff (issue 8).** The ongoing-month rule counts through the last complete
  calendar month before the reference date. For the 2026-11-08 reference date this is October 2026.
  That is an example for that date, not a permanently hard-coded cutoff.

### D23 — Eligibility and missing-value policy

*Approved 2026-11-10 by the project owner* as an amendment to D23 (see its review). It was first
recorded here as an *Owner direction — Pending*. It clarifies how D23 is applied and leaves D23's
80 % threshold, ±3-month tolerance, independent per-annotator calculation and no-pooling
requirement unchanged.

1. Include every experience item with a valid numeric adjudicated reference.
2. Missing, omitted or non-numeric annotator estimates count as incorrect when the adjudicated
   reference is valid.
3. Exclude cases without a reliable adjudicated reference.
4. Report excluded and unadjudicable cases separately, alongside each annotator's eligible
   denominator.
5. Calculate accuracy independently for each annotator. Never pool results.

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
optionally on adjudications. Guidelines 2.1 as drafted made packet import and validation refuse a
submitted 2.1 record or rating without it. Since 2026-11-10, under the owner's implementation
direction (Q5), the field is optional under every guidelines version: a missing or `null` value
never invalidates a record or rating, and it is never stored as 0. Duration is supplementary
metadata and affects no score, label, agreement figure or threshold. This is not an approval of
D16. Records under 2.0 are unaffected. *Owner proposal:* record annotation duration per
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

**D23. Independent annotator reference accuracy.** *Controls:* how closely each annotator's
experience figure must match the adjudicated experience reference. *Effect:* it adds an
annotation-accuracy measure that is separate from inter-annotator agreement (D11a), which compares
annotators with each other, and from the application's ±6-month tolerance (D20), which it leaves
unchanged. Each annotator is assessed on their own, so a pooled figure cannot hide one annotator's
shortfall. It changes no production scoring, extraction behaviour or application threshold. The
months it compares are counted under D7e as of the D17 reference date. **Decision: core wording
first approved 2026-11-09; eligibility and missing-value policy approved by the project owner on
2026-11-10. The 2026-11-10 amendment governs the current decision as a whole.** Core wording
approved 2026-11-09: "Each annotator must
independently achieve at least 80% accuracy within ±3 months of the adjudicated experience
reference. Calculate and report accuracy separately for each annotator; pooling annotators is
prohibited. Report the eligible denominator. This measure evaluates annotation accuracy and does
not alter the production ATS scoring system or D20's application tolerance." Amendment approved
2026-11-10: (1) include every experience item with a valid numeric adjudicated reference;
(2) missing, omitted or non-numeric annotator estimates count as incorrect when the adjudicated
reference is valid; (3) exclude cases without a reliable adjudicated reference; (4) report excluded
and unadjudicable cases separately, alongside each annotator's eligible denominator; (5) calculate
accuracy independently for each annotator and never pool results. The amendment leaves the 80 %
threshold, the ±3-month tolerance, the independent calculation and the no-pooling requirement
unchanged. Neither approval adds any other acceptance rule or sample-size requirement beyond this
wording and the existing applicable decisions. *Recommend:* no further owner decision is needed on the approved wording. No code
computes the measure yet; computing and reporting it is an evaluation change that needs separate
authorization. The related pending owner directions (Q2–Q4 under "Phase 5.2C owner clarifications")
are not part of this approval. *Depends on:* D7e, D17.
