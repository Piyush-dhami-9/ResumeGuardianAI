# Errata to the annotation guidelines

An erratum corrects a preserved guidelines version **without editing it**. Preserved versions
(`guidelines-v1.0.md`, `guidelines-v2.0.md`, `guidelines-v2.1.md`) stay byte-for-byte as they were,
so records annotated under them can always be read against the exact text. Where an erratum and a
preserved version disagree, **the erratum takes precedence** for the current implementation:
validation, packet import, submission handling and reports.

## E1. `duration_minutes` is optional (2026-11-10)

* **Dated:** 2026-11-10. **Effective:** 2026-11-10, for every record validated, imported or
  reported from that date, whenever it was annotated.
* **Authority:** the project owner's implementation direction of 2026-11-10 on Q5 ("Phase 5.2C
  owner clarifications" in [`DECISIONS.md`](DECISIONS.md)). It is **not a formal approval of
  D16**: D16 remains `Pending` in the register.
* **Superseded text.** Section 0 of [`guidelines-v2.1.md`](guidelines-v2.1.md), in the bullet
  "Record your time (provisional, D16)", says:

  > Import and validation refuse a submitted 2.1 record without it.

  That sentence no longer applies. The file itself is unchanged (SHA-256
  `13d8a259678426a14fc881cbdee231511c3021a0ff5d93f52b5d7f513a970f6b`).
* **Rule now in force:**
  1. `duration_minutes` is optional for annotations, pair ratings and adjudications under every
     guidelines version, including 2.1.
  2. An omitted field and an explicit `null` are both accepted, and both mean "not recorded".
  3. A missing duration does not invalidate an otherwise valid submission.
  4. A recorded value is whole minutes from 1 to 480, and it is preserved exactly as submitted.
  5. Zero stays invalid under the schema. It is rejected, and it never stands for a missing
     duration.
  6. Existing records are not backfilled or altered.
  7. Duration is supplementary metadata. It does not influence ATS scores, annotation decisions,
     agreement, evaluation metrics or acceptance thresholds. Reports state its coverage
     separately, as supplementary metadata (see `eval/README.md`).
* **Where it is implemented:** `scripts/evaluation/dataset.py` (validation),
  `scripts/evaluation/workflow.py` (packet import), `eval/schemas/common-v2.schema.json` (field
  description) and `scripts/evaluation/durations.py` (coverage report). The current draft,
  [`guidelines.md`](guidelines.md) (v2.2), already states the corrected rule in section 0.
