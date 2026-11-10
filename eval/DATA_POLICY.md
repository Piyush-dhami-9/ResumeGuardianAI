# Evaluation data policy

This policy covers every document, annotation, rating, adjudication record, consent record and report
used to evaluate ResumeGuardian AI. It applies from schema 2.0 onwards and is enforced in part by
`scripts/evaluate.py validate`. The automated checks support this policy but do not replace it.

## 1. Sources, in order of preference

1. **Synthetic** documents written for evaluation (`provenance: synthetic`), preferably by someone who
   does not write the extraction rules (`author_role: non_developer`).
2. **Public, licensed** documents (`public_licensed`, with `licence` recorded). Remove recruiter names,
   e-mail addresses and telephone numbers from public job postings. Copyrighted postings stay local and
   are never committed.
3. **Consented, anonymised** real resumes (`consented_anonymised`), only with explicit written consent.
   The consent must cover:
   * use limited to evaluating ResumeGuardian;
   * storage on this machine only;
   * review by the human annotators;
   * the retention period;
   * the right to withdraw.

Illustrative examples (`provenance: illustrative`) are format demonstrations and never ground truth.

## 2. What must never happen

* Uploading evaluation documents to external services: cloud OCR, translators, online annotation tools
  or LLM APIs. OCR is local Tesseract. The packet workflow is local files.
* Using an external LLM to annotate, rate or adjudicate.
* Committing real or consented documents, annotations, ratings, consent data or reports. Real data lives
  only under `eval/data/`; reports live under `eval/reports/`. Both are git-ignored, and validation fails
  for a non-illustrative dataset outside an ignored folder.
* Storing names, contact details, real employer names, photographs or other identifiers in any record.

## 3. Anonymisation checklist (version 1.0)

Apply the checklist before a document enters `eval/data/`. Record `anonymisation.status: completed`,
`checklist_version`, `completed_on` and `completed_by` (a pseudonymous id).

1. Replace the name with "Candidate (anonymised)".
2. Remove or replace with reserved placeholders:
   * e-mail → `name@example.com`;
   * telephone → `+1 555 0100` to `+1 555 0199`;
   * postal address.
3. Remove profile links: LinkedIn, GitHub, portfolio and social media.
4. Remove the photograph, date of birth, age, gender, nationality, marital status and ID numbers.
5. Replace employers and schools with placeholders ("Company A", "University B").
6. Keep month and year dates; the experience evaluation needs them.
7. Re-export the file to remove metadata: PDF *Author*, DOCX *author*/*last modified by*, image EXIF.
8. Run `scripts/evaluate.py validate` and resolve every personal-identifier error.

## 4. Automated checks (best effort)

`validate` reports these as **errors**:

* e-mail addresses outside reserved domains (`example.com/.org/.net`, `.example`, `.test`, `.invalid`);
* telephone numbers outside 555-0100 to 555-0199;
* profile URLs, "date of birth" fields and ID-number patterns, in document text and in every
  `notes`/`rationale`/`uncertainty` field;
* DOCX or PDF author metadata, and GPS data in images;
* consented documents without a `consent_id`, completed anonymisation or a retention date;
* pending anonymisation;
* an expired retention period;
* `contains_personal_data: true` on documents that are not `consented_anonymised`;
* employer names in schema 2.0 roles (only placeholder `organization_label` values are accepted).

It **warns** about embedded images (possible photographs), EXIF metadata and documents written by the
rule developer.

**Not detectable:** personal names and free-form identifying details. The human checklist is mandatory.

## 5. Consent and provenance records

* The dataset stores only an opaque `consent_id`, never a name.
* The mapping from consent id to person, and the signed consent, are kept **outside this repository
  and outside `eval/data/`**: on paper, or in a separate encrypted location the project owner controls.
* `source_ref` is an opaque reference, never a URL or name that identifies a person.

## 6. Storage

* Keep the repository outside cloud-synced folders, or exclude `eval/data/` and `eval/reports/`
  from syncing and backups that leave the machine.
* Annotators receive packets, never the dataset folder. Delete packets after import.

## 7. Retention and deletion

* Each consented document has `retention.delete_after`. **Proposed default: 12 months after
  collection or the end of the project, whichever is earlier.** This is an open decision (D11c in `DECISIONS.md`).
  Validation fails once the date has passed.
* **Deletion procedure** (on expiry or when consent is withdrawn):
  1. Delete the document, its `.meta.json`, every individual record under `annotations/*/`, its
     adjudicated record, and every rating and pair outcome involving it.
  2. Delete any packet copies and any report under `eval/reports/` that names the document.
  3. If it was in a frozen test split, reset the freeze
     (`scripts/evaluate.py reset-test-freeze --reason "consent withdrawn: <consent_id>" …`) and re-freeze.
     The reset is recorded in `audit.jsonl` and reported in every later evaluation.
  4. Ask the consent-record holder to record that the deletion is complete.

## 8. Roles

| Role | Responsibility |
| --- | --- |
| Synthetic document creator | Writes fictional documents to a written brief and the approved reference date. Never annotates, rates or adjudicates the documents they wrote, and is not the rule developer (D18). |
| Dataset steward | Collects documents, applies the checklist, assigns ids, groups and splits, exports and imports packets, freezes the test split. |
| Annotator / rater | Labels only their own packets, blind to ResumeGuardian output and to other people's labels. |
| Adjudicator | Resolves disagreements with recorded rationale. Never edits individual records. |
