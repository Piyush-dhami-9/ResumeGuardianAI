# Annotation guidelines, v2.0

For schema 2.0 datasets. Version 1.0 is preserved unchanged in
[`guidelines-v1.0.md`](guidelines-v1.0.md). Records annotated under 1.0 keep
`guidelines_version: "1.0"`. What changed is listed at the end.

Rules marked **(provisional, D…)** apply the defaults recommended in the Phase 5.2A
audit. They are **not approved policy**: each one is listed with its decision id in
[`DECISIONS.md`](DECISIONS.md) and stays provisional until the project owner records
a decision there. The pilot informs those decisions; any change to a rule, including
removing its marker, gets a new guidelines version.

## 0. Independence and blinding (read first)

* Annotate what the **document says**. Never look at, run or ask for ResumeGuardian's
  output on a dataset document. Never copy predictions into labels.
* Work only from the packet you were given (`scripts/evaluate.py export-task`). It holds
  the document texts and blank templates, never other people's labels.
* Do not discuss items with other annotators until both packets have been imported.
* Your id (`ann01`, `rat02`, `adj01`, …) is pseudonymous. Never write names, initials,
  e-mail addresses or other personal details in `notes`, `rationale` or `uncertainty`.
* Set `record.status` to `submitted` (ratings: the file `status`) only when an item is
  finished. Submitted records are **immutable**: once imported they cannot be overwritten.
  A correction goes through adjudication.

## 1. General

* Spans are `[start, end)` character offsets into the packet's `.txt` text, which is
  what `python scripts/evaluate.py text <dataset> <folder>/<file>` prints. Keep the
  template's `text_sha256`.
* `surface` is the exact text at the span.
* `annotated_on` is the day you finished. "Present", "expected" and similar words are
  judged as of the document's **reference date**, set by the dataset steward in
  `<id>.meta.json`, not as of the day you annotate.

## 2. Resume skills

Annotate each skill mention (see the granularity note below). Use the canonical name from
`data/skills/skills_database.csv`, case exactly as written there: "PostgreSQL", not "Postgres"
or "postgresql". Validation warns when you use an alias. Skills that are not in the database
are wanted, because they measure coverage gaps. Use their common name.

**What counts as a skill:** named programming languages, frameworks, libraries, tools,
platforms, databases, cloud services, methods (e.g. "A/B Testing", "Agile") and professional
skills (e.g. "Stakeholder Management"). **Do not annotate:**

* generic nouns ("data", "software", "systems");
* spoken languages, unless the job asks for them;
* fields of study ("M.Sc. in **Statistics**" is a field, not a skill);
* skills that are only implied: "scikit-learn" does not imply "Machine Learning", and
  "PostgreSQL" does not imply "SQL", unless those words appear.

| `context` | Use when | Examples |
| --- | --- | --- |
| `used` | The candidate has applied or claims the skill | "Built REST APIs in **Python**"; a bare entry in a Skills list; "Familiar with **Git**"; "Basic **SQL**" |
| `negated` | The candidate explicitly lacks it | "No experience with **Java**" |
| `aspirational` | Learning, planning or wanting to learn it | "Currently learning **Kubernetes**"; "Keen to learn **Go**" |
| `incidental` | Mentioned, but not as the candidate's skill | "Recruited for **Java** roles"; "**Go** getter"; "**Python** snake breeding" |

* **Coursework and certifications (provisional, D7a):** "Coursework: **Machine Learning**" and
  "**AWS** Certified Cloud Practitioner" are `used`. Use the section they appear in
  (`education`, `certifications`) so they can be analysed separately.
* **Span rules:** include an attached version ("Python 3"); exclude trailing punctuation.
  Annotate abbreviations as written, with the canonical name ("JS" → `JavaScript`).
* **Several contexts:** one mention per context. A skill that is both aspirational and used
  in different places gets both. The evaluation counts a skill as used if any mention is `used`.
* **Granularity (provisional, D6):** annotate every mention. If the steward has chosen the reduced
  scheme, annotate at least one mention per (skill, context, section).
* **Sections:** use the section the reader sees, whatever its heading: "Technical Toolkit" →
  `skills`, "Volunteering" → `other`, the text above the first heading → `header`. Do not try
  to guess what the application detects.

## 3. Education

One entry per qualification.

* `level` follows this mapping table **(provisional, D7c)**. The application's own mapping is not
  the reference.

  | Written | `level` |
  | --- | --- |
  | 10th / SSC / Class X | not a level: do not record it |
  | 12th / HSC / Class XII / high school / GED | High School |
  | Polytechnic diploma, diploma | Diploma |
  | PG Diploma, PGDM | Diploma (record the wording in `qualification_label`) |
  | Associate degree | Associate |
  | B.Tech, B.E., B.Sc., BCA, BBA, B.Com, B.A., BS | Bachelor |
  | Integrated M.Tech / dual degree | Master |
  | M.Tech, M.E., M.Sc., MCA, MBA, MS | Master |
  | PhD, doctorate | Doctorate |
  | Professional certificates (CA, CPA), bootcamps, online certificates | not a level |

* `qualification_label`: the qualification as written ("B.Tech", "PGDM").
* `field`: one of the application's field names (Computer Science, Software Engineering,
  Computer Engineering, Information Technology, Information Systems, Data Science, Artificial
  Intelligence, Statistics, Mathematics, Electrical Engineering, Electronics, Mechanical
  Engineering, Physics, Economics, Business Administration). Otherwise use `Other: <name>`,
  or `null` if none is stated.
* `status`: `in_progress` when the qualification is still being studied at the reference date
  ("Pursuing", "expected 2027", "2024 – Present"). **(Provisional, D7d)** an expected date that has
  already passed, with no statement of completion, is `completed`; mention it in `notes`.
* Use `null` dates when absent.

## 4. Roles and experience

* One entry per position. `employment_type` is one of `full_time`, `part_time`, `internship`,
  `contract`, `freelance`, `volunteer`, `other`.
* `organization_label` is a placeholder such as "Company A" or `null`. **Never record a
  real employer name.**
* `counts_as_experience` **(provisional, D7b)**:
  * true for full-time, part-time, internship, contract and freelance roles, and for
    research or teaching assistantships;
  * true for volunteer roles only when the work is professional and in the target domain;
  * false for academic projects, coursework and personal projects.
* `experience_months` is the total, as of the reference date, of roles with
  `counts_as_experience: true`:
  * count both endpoint months (Jan 2022 – Dec 2023 = 24);
  * count overlapping roles once; a part-time job during a degree counts;
  * if a role gives only years, count from July of the start year to June of the end year
    **(provisional, D7e)**;
  * use `null` if the document does not allow a reasonable estimate.
* `stated_years` is the figure the candidate claims in prose ("5+ years of experience" → 5),
  or `null` if there is none. Mark it with `stated_years_span`.

## 5. Job descriptions

* Annotate **every mention** of a skill, each with its own `importance`:
  * `required`;
  * `preferred` ("nice to have", "a plus", "bonus", "preferred");
  * `negated`: the job explicitly says it is not needed ("Java is not required",
    "No Kubernetes needed"). "X is a plus" is never negated.

  A skill named only in the responsibilities ("You will build React apps") is `required`
  **(provisional, D7f)**.
* **Per-skill importance is derived, not chosen:** any `required` mention → required; otherwise
  any `preferred` → preferred; otherwise negated. This is independent of mention order and
  matches the application.
* Set `core: true` on required skills that define the role, or that the job calls mandatory
  ("must"). The rating anchors use this.
* `education_requirement`:
  * `required_levels` lists **all** acceptable levels ("BS/MS" → `["Bachelor", "Master"]`);
  * `preferred_levels` lists levels that are preferred but not required;
  * `no_degree_required` is true only when stated explicitly;
  * `fields` lists the fields named;
  * `related_field_accepted` is true for "or a related field";
  * `equivalent_experience_accepted` is true for "or equivalent experience".
* `min_years` is the overall minimum required ("1+ years AWS; 5+ years software" → 5;
  "3–5 years" → 3), or `null`; mark it with `min_years_span`. A figure stated only as preferred
  goes in `min_years_preferred`.

## 6. Relevance ratings (pairs)

Rate as a recruiter screening for **this** job, using only the two documents. Ignore names,
schools' prestige, demographics, formatting, spelling and length. Do not infer skills the
resume does not state.

**Definitions**

* A **requirement** is a required skill, the minimum experience or a required education level.
* **Core** requirements are skills marked `core`, plus anything the job calls mandatory.
* A requirement is **met** only with evidence in the resume. A clear equivalent counts (MySQL for
  "a SQL database"); a different technology does not (Java for Python).
* Preferred items can raise a score by at most one point and never lower it.

The percentages in these anchors are **provisional (D7g)**.

| Score | Anchor |
| --- | --- |
| **4: Strong fit** | All core requirements met; ≥ 80% of the other required items met; experience ≥ the stated minimum (or none stated); education meets the requirement (or no degree required, none stated, or equivalent experience accepted and shown). A screener would advance without reservation. |
| **3: Good fit** | All core requirements met, but one or two non-core required items missing, **or** experience ≥ 75% of the minimum, **or** an adjacent field where a related field is accepted. A screener would likely advance. |
| **2: Partial fit** | Same or adjacent job family with relevant background, but one core requirement missing, or several required items missing, or experience 40–75% of the minimum, or a required degree level absent. Might advance if the pool is thin. |
| **1: Weak fit** | A different but adjacent family, or the same family with most required items unmet; a few transferable skills; experience < 40% of the minimum. Would not advance. |
| **0: Not a fit** | Unrelated field; essentially no required items met; or a stated hard requirement (licence, clearance) clearly absent. |

* **Between two anchors:** choose the lower one if a core requirement is missing, otherwise the
  higher one. Set `confidence: "low"` and say why in `uncertainty`.
* **Overqualification** does not lower the score unless the job states a maximum.
* **Component alignment** (`skill_alignment`, `education_alignment`, `experience_alignment`):
  * 2 = met, 1 = partly met (e.g. 40–99% of the years, an adjacent field), 0 = not met;
  * `null` when the job states no requirement for that area.
* `rationale`: one to three sentences citing the deciding evidence. `evidence` items quote
  short spans of either document.
* Set `blind_confirmed: true` only if you saw neither ResumeGuardian's output nor anyone
  else's ratings.

## 7. Adjudication (adjudicators only)

* **Documents:**
  * items both annotators agree on are accepted;
  * every disagreement is listed in `record.decisions` with each annotator's value, the
    resolution, a rationale citing the guideline section, and an evidence span where possible;
  * changing a value both annotators agreed on needs `override: true` and a rationale;
  * `sources` records the SHA-256 of each individual file. Individual files are never edited.
    Validation fails if one changes after adjudication.
* **Pairs**, by how far the overall ratings differ (the 1-point rule is **provisional, D7h**):

  | Difference | `method` | Rule |
  | --- | --- | --- |
  | 0 points | `unanimous` | The shared score stands. |
  | 1 point | `adjudicator_choice` | The adjudicator picks one of the two scores (never an average) and records why. |
  | 2 points or more | `discussion` | A short discussion between the raters and the adjudicator. The adjudicator decides and records the reasoning. Raters do not change their own files. |

* Guideline problems found during adjudication go into a log and lead to a new guideline
  version. They are never fixed silently.

## Changes from v1.0

* Independent individual records, a blinded packet workflow and recorded adjudication (sections 0 and 7).
* Skill inclusion boundary, claimed versus demonstrated skills, coursework, span and section rules (section 2).
* Degree mapping table, `qualification_label`, field vocabulary and the expected-date rule (section 3).
* `organization_label` placeholders, `counts_as_experience` and the reference date (section 4).
* The order-independent importance rule, `core`, related-field and equivalent-experience flags,
  and preferred years (section 5).
* Operational 0–4 anchors, component alignment ratings, confidence, rationale and evidence (section 6).
* The 1-point disagreement rule (section 7; v1.0 only covered disagreements of 2 or more points).
* Every provisional rule carries the id of its pending decision in `DECISIONS.md`.
