# Annotation guidelines, v2.2

For schema 2.0 datasets. Earlier versions are preserved unchanged: version 2.1 in
[`guidelines-v2.1.md`](guidelines-v2.1.md), version 2.0 in [`guidelines-v2.0.md`](guidelines-v2.0.md)
and version 1.0 in [`guidelines-v1.0.md`](guidelines-v1.0.md). Records keep the
`guidelines_version` they were annotated under. What changed from 2.1 is listed at the end.
Corrections to preserved versions are in [`ERRATA.md`](ERRATA.md); they take precedence over the
preserved text for current validation, import and reporting (E1: `duration_minutes` is optional
under every version, including 2.1).

Rules marked **(provisional, D…)** are the defaults drafted for the synthetic pilot, many of them
proposed by the project owner. They are **not approved policy** until the project owner records
approval in [`DECISIONS.md`](DECISIONS.md). Any change to a rule, including removing its marker,
gets a new guidelines version.

## 0. Independence and blinding (read first)

* Annotate what the **document says**. Never look at, run or ask for ResumeGuardian's output on a
  dataset document. Never copy predictions into labels.
* Work only from the packet you were given (`scripts/evaluate.py export-task`). It holds the
  document texts and blank templates, never other people's labels.
* Do not discuss items with other annotators until both packets have been imported.
* Your id (`ann01`, `rat02`, `adj01`, …) is pseudonymous. Never write names, initials, e-mail
  addresses or other personal details in `notes`, `rationale` or `uncertainty`.
* Set `record.status` to `submitted` (ratings: the file `status`) only when an item is finished.
  Submitted records are **immutable**: once imported they are never overwritten or edited. A
  correction goes through adjudication, and the original stays as it is (§7).
* **Record your time (provisional, D16).** Every item has a `duration_minutes` field: the whole
  minutes you spent on that item, from opening it to submitting it, including reading and
  checking but not breaks. For pair ratings, record it per pair. If you timed a batch of pairs,
  divide the batch time evenly, and record at least 1. The field is optional under every
  guidelines version: leave it `null` if you did not time an item, never 0. A missing duration
  does not invalidate a submission.
* **Synthetic documents (provisional, D18).** The person who writes the synthetic documents does
  not annotate, rate or adjudicate them, and is not the rule developer.

## 1. General

* Spans are `[start, end)` character offsets into the packet's `.txt` text, which is what
  `python scripts/evaluate.py text <dataset> <folder>/<file>` prints. Keep the template's
  `text_sha256`.
* `surface` is the exact text at the span.
* `annotated_on` is the day you finished. "Present", "expected", "current" and similar words are
  judged as of the document's **reference date**, set by the dataset steward in
  `<id>.meta.json`, never as of the day you annotate.
* **Pilot reference date: 2026-11-08 (approved, D17).** Every synthetic pilot document has
  `reference_date: "2026-11-08"` in its `.meta.json`, and is written as of that date. Every pilot
  annotation and rating judges "Present", "expected" and experience months as of 2026-11-08.

## 2. Resume skills

Annotate each skill mention (see the granularity note below). Use the canonical name from
`data/skills/skills_database.csv`, with its case exactly as written there: "PostgreSQL", not
"Postgres" or "postgresql". Validation warns when you use an alias. Skills that are not in the
database are wanted, because they measure coverage gaps. Use their common name.

**What counts as a skill:** named programming languages, frameworks, libraries, tools,
platforms, databases, cloud services, methods (e.g. "A/B Testing", "Agile"), professional skills
(e.g. "Stakeholder Management") and spoken languages (below). **Do not annotate:**

* generic nouns ("data", "software", "systems");
* fields of study ("M.Sc. in **Statistics**" is a field, not a skill);
* skills that are only implied: "scikit-learn" does not imply "Machine Learning", and
  "PostgreSQL" does not imply "SQL", unless those words appear.

**Spoken languages (provisional, D7j).** Annotate every named spoken or written human language,
on every resume, whatever any job asks for. The canonical name is `Language: <name>`, for example
`Language: Hindi` or `Language: German`. The span covers the language name only, not words like
"fluent" or "native". The context follows the usual rules: "Fluent in German" and "Basic
Japanese" are `used`; "Learning Spanish" is `aspirational`. Programming languages are not spoken
languages: "Python" stays `Python`.

| `context` | Use when | Examples |
| --- | --- | --- |
| `used` | The candidate has applied or claims the skill | "Built REST APIs in **Python**"; a bare entry in a Skills list; "Familiar with **Git**"; "Basic **SQL**"; "Coursework: **Machine Learning**" |
| `negated` | The candidate explicitly lacks it | "No experience with **Java**" |
| `aspirational` | Learning, planning or wanting to learn it | "Currently learning **Kubernetes**"; "Keen to learn **Go**" |
| `incidental` | Mentioned, but not as the candidate's skill | "Recruited for **Java** roles"; "**Go** getter"; "**Python** snake breeding" |

* **Academic exposure versus professional usage (provisional, D7a).** `context` says whether the
  candidate claims the skill; `section` says where the evidence is. Coursework, theses, course
  projects listed under Education, and certifications stay `used`, but the section must be the one
  they appear in. The evaluation derives each skill's evidence from its `used` mentions:

  | Evidence | A `used` mention in section | Example |
  | --- | --- | --- |
  | Professional usage | `experience` | "Company A: built dashboards in **Tableau**" |
  | Academic exposure | `education` or `certifications`, and no `experience` mention | "Coursework: **Machine Learning**"; "**AWS** Certified Cloud Practitioner" |
  | Project or claimed | only `projects`, `skills`, `summary`, `header` or other sections | "Personal project: chess engine in **Rust**"; a bare Skills list |

  So put each mention under its true section. A skills-list entry does not become professional
  usage because the same skill appears in a course.
* **Span rules:** include an attached version ("Python 3"); exclude trailing punctuation.
  Annotate abbreviations as written, with the canonical name ("JS" → `JavaScript`).
* **Several contexts:** one mention per context. A skill that is both aspirational and used in
  different places gets both. The evaluation counts a skill as used if any mention is `used`.
* **Granularity (provisional, D6):** annotate every distinct mention. If the steward has chosen
  the reduced scheme, annotate at least one mention per (skill, context, section).
* **Sections:** use the section the reader sees, whatever its heading: "Technical Toolkit" →
  `skills`, "Volunteering" → `other`, the text above the first heading → `header`. Do not try to
  guess what the application detects.

## 3. Education

One entry per qualification.

* `level` follows this mapping table **(provisional, D7c)**. The application's own mapping is not
  the reference.

  | Written | `level` |
  | --- | --- |
  | 10th / SSC / Class X | not a level: do not record it |
  | 12th / HSC / Class XII / high school / GED | High School |
  | Polytechnic diploma, diploma | Diploma |
  | PG Diploma, PGDM, PGPM | Diploma (record the wording in `qualification_label`) |
  | Associate degree | Associate |
  | B.Tech, B.E., B.Sc., BCA, BBA, B.Com, B.A., BS, B.Arch, B.Pharm, MBBS, LLB | Bachelor |
  | Integrated M.Tech / dual degree | Master |
  | M.Tech, M.E., M.Sc., MCA, MBA, MS, M.Phil | Master |
  | PhD, doctorate | Doctorate |
  | Professional qualifications (CA, CS, CMA, CPA), bootcamps, online certificates | not a level |

* **Labels are never changed for equivalence (provisional, D7c, D7i).** `level` is the table
  value, and `qualification_label` is the qualification exactly as written ("PGDM", "B.Tech
  (lateral entry)"). Whether a qualification counts as *equivalent* to what a job asks for is
  decided only when rating pairs (§6.3), never by changing these fields.
* `field`: one of the application's field names (Computer Science, Software Engineering,
  Computer Engineering, Information Technology, Information Systems, Data Science, Artificial
  Intelligence, Statistics, Mathematics, Electrical Engineering, Electronics, Mechanical
  Engineering, Physics, Economics, Business Administration). Otherwise use `Other: <name>`, or
  `null` if none is stated.
* **`status` (provisional, D7d): completion is never inferred.** `completed` needs evidence in the
  document, as of the reference date:
  * an end or graduation date on or before the reference date that is not marked "expected",
    "anticipated" or similar ("B.Tech, 2018 – 2022");
  * words such as "graduated", "completed", "awarded" or "conferred";
  * a qualification listed as held, with no "expected" or "pursuing" marker and no future date
    ("MBA, University B").

  Everything else is `in_progress`, which in these guidelines means **completion not
  established**: still studying ("Pursuing", "expected 2027", "2024 – Present"), or an expected
  date that has already passed with no statement of completion. For the second case, write
  "expected date passed; completion not stated" in `notes`.
* Record dates as written; use `null` dates when absent.

## 4. Roles and experience

* One entry per position. **`employment_type` keeps the kinds of experience separate
  (provisional, D7b):** `full_time`, `part_time`, `internship`, `contract`, `freelance`,
  `volunteer`, `other`.
  * An internship is always `internship`, even when it is full-time or paid.
  * Volunteering is always `volunteer`, even when it is professional.
  * A research or teaching assistantship is `part_time`, or `full_time` if the document says so,
    with the assistantship in `title`.
* `organization_label` is a placeholder such as "Company A" or `null`. **Never record a real
  employer name.**
* **`counts_as_experience` (provisional, D7b), judged from the resume alone, never from a job:**
  * true for full-time, part-time, internship, contract and freelance roles, and for research or
    teaching assistantships;
  * true for a volunteer role only when the work is **professional in nature** (a defined role
    with duties of the kind done in paid work) **and in the candidate's own professional field**,
    judged from the resume's other roles, education and summary;
  * false for academic projects, coursework and personal projects, which are not roles.

  | Role as written (fictional) | `employment_type` | `counts_as_experience` |
  | --- | --- | --- |
  | "Volunteer Data Analyst, Organisation D: built donor dashboards in Power BI", on a resume whose other roles are in data analysis | `volunteer` | true |
  | "Volunteer, Organisation E: weekend food-bank shifts", on the same resume | `volunteer` | false |
  | "Volunteer Web Developer, Organisation F: rebuilt the charity site", on a resume of an accountant moving into software, whose summary and training are in web development | `volunteer` | true |

* **Dates are recorded as written (provisional, D7e).** Never write a month the document does not
  state. A role given only in years is recorded with year precision (`"2019"`). Year precision is
  the record's mark that the months were **imputed** in `experience_months`.
* `experience_months` is the total, as of the reference date, of roles with
  `counts_as_experience: true`:
  * count both endpoint months (Jan 2022 – Dec 2023 = 24);
  * count overlapping roles once; a part-time job during a degree counts;
  * **year-only range** ("2019 – 2021"): July of the start year to June of the end year
    (= 24 months) **(provisional, D7e)**;
  * **single year** ("2022"): 6 months **(provisional, D7e)**;
  * **season-only** ("Summer 2022") **(provisional, D7e)**: 3 months. Seasons are Spring =
    March–May, Summer = June–August, Autumn/Fall = September–November, Winter = December–February.
    Record the role's `start` and `end` with year precision (`"2022"`). In a range of seasons
    ("Summer 2021 – Spring 2023"), the start season gives its first month and the end season its
    last month;
  * use `null` if the document does not allow a reasonable estimate.
* `stated_years` is the figure the candidate claims in prose ("5+ years of experience" → 5), or
  `null` if there is none. Mark it with `stated_years_span`.

## 5. Job descriptions

* Annotate **every mention** of a skill, each with its own `importance`:
  * `required`;
  * `preferred` ("nice to have", "a plus", "bonus", "preferred");
  * `negated`: the job explicitly says it is not needed ("Java is not required",
    "No Kubernetes needed"). "X is a plus" is never negated.

* **Responsibility-only skills (provisional, D7f).** A skill named only in the responsibilities or
  duties ("You will build React apps") and nowhere in a requirements or preferred list is
  `required`. Set `responsibility_only: true` on **every** mention of such a skill. A skill that
  also appears in a requirements or preferred list is not responsibility-only, so do not tag any
  of its mentions. Validation rejects a skill tagged on some mentions and not others, and a
  tagged skill that is not `required`.
* **Per-skill importance is derived, not chosen:** any `required` mention → required; otherwise any
  `preferred` → preferred; otherwise negated. This is independent of mention order and matches the
  application.
* **`core` (provisional, D7g):** set `core: true` on a required skill that is **named in the job
  title** ("Python Developer"), or that the job calls **mandatory** ("must", "essential",
  "mandatory", "non-negotiable"). Nothing else is core. Raters apply the same definition
  themselves (§6.1).
* Spoken languages follow §2: annotate them as `Language: <name>` with their importance.
* `education_requirement`:
  * `required_levels` lists **all** acceptable levels ("BS/MS" → `["Bachelor", "Master"]`;
    "MBA or equivalent" → `["Master"]` with field Business Administration);
  * `preferred_levels` lists levels that are preferred but not required;
  * `no_degree_required` is true only when stated explicitly;
  * `fields` lists the fields named;
  * `related_field_accepted` is true for "or a related field";
  * `equivalent_experience_accepted` is true only for "or equivalent **experience**". An
    "equivalent qualification" is handled by the rating rules (§6.3), not this flag.
* `min_years` is the overall minimum required ("1+ years AWS; 5+ years software" → 5; "3–5 years"
  → 3), or `null`; mark it with `min_years_span`. A figure stated only as preferred goes in
  `min_years_preferred`.

## 6. Relevance ratings (pairs)

Rate as a recruiter screening for **this** job, using only the two documents in your packet.
Ignore names, the prestige of schools, demographics, formatting, spelling and length. Do not infer
skills the resume does not state. You do not see the job annotators' labels; you judge every fact
below yourself from the two texts.

### 6.1 Facts to establish first

* **Required skills:** skills the job requires: in a requirements list, called mandatory, or named
  only in the responsibilities (§5). **Preferred skills** are marked as preferred.
* **Core skills:** required skills named in the job title or called mandatory (§5). A job may have
  none.
* **Hard requirements:** a licence, a security clearance, a professional qualification (e.g.
  "CA required") or a work authorisation the job states as mandatory.
* **Met:** a requirement is met only with evidence in the resume. A clear equivalent technology
  counts (MySQL for "a SQL database"); a different technology does not (Java for Python).
* **Other required skills met (provisional, D7g):** met ÷ other required skills, where:
  * **other required skills** are the distinct required skills that are not core. They include
    skills named only in the responsibilities (§5), which are required;
  * **each distinct canonical skill counts once**, however often the job mentions it, and is met
    once if the resume meets it. "SQL" in the requirements list and again in the duties is one
    skill;
  * core skills, preferred skills and negated skills are never in this count. Core skills are
    evaluated separately, in the "Core skills" column of §6.2;
  * if the job has no other required skills, the share is 100 %.
* **Experience ratio:** the candidate's counted experience (§4 rules) divided by the job's
  minimum years. If the job states no minimum, every experience condition holds.
* **Education** is *met* when the candidate's highest completed qualification is at or above one
  of the required levels, or a recognised equivalent (§6.3), and the field matches any field named
  (an adjacent field counts when a related field is accepted). It is also met when the job requires
  no degree, states none, or accepts equivalent experience and the resume shows it. It is *partly
  met* when the level is met but the field is outside what the job accepts. Otherwise it is *not
  met*.

### 6.2 Scores (provisional, D7g)

**The score is the highest row whose conditions all hold, together with the conditions of every
row below it.** Each resume–job pair therefore fits exactly one score.

| Score | Core skills | Other required skills met | Experience ratio | Education |
| --- | --- | --- | --- | --- |
| **4: Strong fit** | all met | ≥ 80 % | ≥ 1.00 | met |
| **3: Good fit** | all met | ≥ 60 % | ≥ 0.75 | met or partly met |
| **2: Partial fit** | at most one missing | ≥ 30 % | ≥ 0.40 | any |
| **1: Weak fit** | any | at least one required skill (core or other) met, or the job lists none | any | any |
| **0: Not a fit** | anything below 1, or any stated hard requirement clearly absent | | | |

* **Hard requirements:** if one is clearly absent, the score is 0 whatever else is met.
* **Preferred skills** never change the score. Mention them in the rationale when they matter.
* **Overqualification** does not lower the score. A stated maximum ("at most 3 years") counts as a
  required item.
* **When a fact cannot be established** (unclear dates, an ambiguous skill), use the reading that
  gives the lower score, set `confidence: "low"` and say why in `uncertainty`.

**Worked example (fictional).** The job "Data Engineer" requires Python and SQL ("must have"),
plus Airflow, dbt, Docker and AWS, and 4+ years. The resume shows Python, SQL, Airflow, Docker
and AWS, but not dbt, with 3 years.
* Python and SQL are core because they are called mandatory, and both are met.
* Other skills met: 3 of 4 = 75 %. Experience ratio: 3 ÷ 4 = 0.75. No education requirement.
* Score 4 fails (75 % < 80 %; 0.75 < 1.00). Score 3 holds (75 % ≥ 60 %; 0.75 ≥ 0.75).
* **Score 3.**

**Worked example: responsibility-only skills and repeated mentions (fictional, D7g).** The job
"Backend Developer" says "Python is a must". Its requirements list names SQL and Docker. Its
duties say "write SQL queries", "deploy services on Kubernetes" and "maintain the Kubernetes
clusters". It adds "Redis is a plus", "No Java needed" and 3+ years. It states no education
requirement. The resume shows Python, SQL, Kubernetes and Redis, but not Docker, with 4 years.

| Skill | Mentions | Counted as |
| --- | --- | --- |
| Python | 1 ("a must") | core: evaluated separately, not in the count |
| SQL | 2 (requirements list, duties) | other required: **one** skill |
| Docker | 1 (requirements list) | other required |
| Kubernetes | 2 (duties only) | other required, responsibility-only: **one** skill |
| Redis | 1 ("a plus") | preferred: not in the count |
| Java | 1 ("not needed") | negated: not in the count |

* Core: Python is met.
* Other required skills met: SQL and Kubernetes, but not Docker = **2 of 3 = 66.7 %**.
* Experience ratio: 4 ÷ 3 = 1.33. No education requirement, so education is met.
* Score 4 fails (66.7 % < 80 %). Score 3 holds (66.7 % ≥ 60 %; 1.33 ≥ 0.75). **Score 3.** Redis
  can be mentioned in the rationale; it does not change the score.
* Two readings this rule excludes. Leaving out the responsibility-only Kubernetes would give
  1 of 2 = 50 %, so score 2. Counting mentions instead of skills would give 4 of 5 mentions =
  80 %, so score 4.
* If the title were "Kubernetes Engineer", Kubernetes would be core, so it would be evaluated
  separately. The count would then be SQL and Docker: 1 of 2 = 50 %.

### 6.3 Recognised qualification equivalence (provisional, D7i)

When a job requires a degree, raters accept these equivalents. The annotated `level` and
`qualification_label` stay as recorded (§3); equivalence is a rating judgement only.

| Candidate's qualification (as written) | Meets a requirement for | Only when |
| --- | --- | --- |
| PGDM / PGPM | MBA, or a Master's in management or business | the resume shows **at least one** of: (a) the programme is two years long; (b) AICTE approval of that PGDM/PGPM programme or of the institution that awards it. Otherwise equivalence is not established |
| PG Diploma, one year, other than a PGDM or PGPM | no Master-level requirement | — |
| Three-year Bachelor (B.Sc., B.Com, BCA, BBA, B.A.) | "Bachelor's degree" | unless the job says "four-year degree" |
| B.Tech or B.E. by lateral entry after a polytechnic diploma | Bachelor | — |
| Integrated M.Tech or dual degree | Master, and Bachelor | — |
| CA, CS, CMA, CPA | that professional qualification (a hard requirement) | never a degree level |
| Class XII / HSC | high school, or "12th pass" | — |

When an equivalent decides the education condition, name the table row in the `rationale`. If a
condition in the last column is not shown, equivalence is not established: treat the requirement
as not met and set `confidence: "low"`.

**PGDM / PGPM conditions (provisional, D7i).**
* Either condition is enough on its own, and neither is needed as well as the other.
* **Evidence is required.** The condition must be stated in the resume. Never assume it from the
  qualification's name, the institution's reputation or general knowledge.
* **Two-year programme:** the resume states the duration ("two-year PGDM", "PGPM (2 years)").
  This draft does not settle whether start and end dates alone show a two-year programme. If they
  are the only evidence, apply the uncertainty rule in §6.2 and explain it in `uncertainty`.
* **AICTE approval** counts only when it applies to the PGDM/PGPM programme itself, or to the
  institution that awards it. Approval of a different programme or institution does not count,
  for example the AICTE approval of the college where the candidate took a B.Tech. Approval or
  accreditation by any other body does not meet condition (b).
* **Annotation never changes.** The qualification keeps `level: Diploma` and its
  `qualification_label` as written (§3), whether or not equivalence is established.

**Worked examples (fictional, D7i).** Each job states "MBA required". Annotated as `level: Diploma`
and `qualification_label` "PGDM" or "PGPM" in every case.

| Resume says | Condition shown | Equivalence | Education |
| --- | --- | --- | --- |
| "Two-year PGDM in Finance, Institute B" | (a) duration | established | met; the rationale names the PGDM/PGPM row |
| "PGPM, Institute C, an AICTE-approved programme" | (b) approval of this programme | established | met; the rationale names the PGDM/PGPM row |
| "PGDM in Marketing, Institute D" | none | not established | not met; `confidence: "low"` |
| "B.Tech, College E (AICTE-approved)" and "PGDM, Institute F" | none: the approval is for College E's B.Tech, not the PGDM | not established | not met; `confidence: "low"` |

In the last two rows education is not met, so the score is at most 2, whatever else is met
(§6.2).

### 6.4 Components, rationale and evidence

* **Component alignment** (`skill_alignment`, `education_alignment`, `experience_alignment`), on
  the same facts as §6.1:
  * skills: 2 = all core met and ≥ 80 % of the others; 1 = at least one required skill met;
    0 = none met; `null` = the job lists no required skills;
  * experience: 2 = ratio ≥ 1.00; 1 = 0.40 to 0.99; 0 = below 0.40; `null` = no minimum stated;
  * education: 2 = met; 1 = partly met; 0 = not met; `null` = no requirement stated.
* `rationale`: one to three sentences citing the deciding evidence. `evidence` items quote short
  spans of either document.
* Set `blind_confirmed: true` only if you saw neither ResumeGuardian's output nor anyone else's
  ratings.

## 7. Adjudication (adjudicators only)

* **Originals are preserved.** Individual records and ratings are never edited, by anyone.
  `sources` records the SHA-256 of each individual file, or each rating entry, at adjudication
  time. Validation fails if one changes afterwards.
* **Disagreements are recorded before adjudication (provisional, D19).** Before deciding anything,
  generate the template (`scripts/evaluate.py adjudication-template` for a document,
  `pair-adjudication-template` for pairs). The command lists every disagreement between the submitted records and logs that list
  in `audit.jsonl`. Under guidelines 2.1, validation rejects an adjudicated document record that has
  no logged list for the same source records.
* **Documents:**
  * items both annotators agree on are accepted;
  * every disagreement is listed in `record.decisions` with each annotator's value, the
    resolution, a rationale citing the guideline section, and an evidence span where possible.
    Validation rejects an adjudicated record that leaves out a disagreement between its sources;
  * changing a value both annotators agreed on needs `override: true` and a rationale.
* **Pairs**, by how far the overall ratings differ (the 1-point rule is **provisional, D7h**):

  | Difference | `method` | Rule |
  | --- | --- | --- |
  | 0 points | `unanimous` | The shared score stands. |
  | 1 point | `adjudicator_choice` | The adjudicator chooses one of the two scores, never an average. **Documented discretion:** re-establish the facts in §6.1, apply the table in §6.2, and choose the score the evidence supports. Record which facts the raters read differently. If the table gives neither score, choose the closer one and log a guideline problem. |
  | 2 points or more | `discussion` | A short discussion between the raters and the adjudicator. The adjudicator decides and records the reasoning. Raters do not change their own files. |

* Adjudicators may record `duration_minutes` per item.
* Guideline problems found during adjudication go into a log and lead to a new guideline version.
  They are never fixed silently.

## 8. Pilot protocol (provisional, D15)

* **Composition:** 10 fictional resumes, 5 fictional job descriptions and 30 resume–job pairs.
  Each job has 6 pairs: about 3 resumes from the same job family, 2 adjacent and 1 unrelated.
* **Independence:** every pilot document is annotated by **two** annotators, and every pair is
  rated by **two** raters, working independently. At least one annotator, and at least one rater,
  is not the rule developer **(provisional, D1, D4)**.
  `manifest.requirements` is 2 for resumes, jobs and pairs.
* **Documents:** written by the synthetic document creator (D18), to a written brief, as of the
  pilot reference date 2026-11-08 (D17, approved), with `reference_date: "2026-11-08"`,
  `provenance: synthetic` and `author_role: non_developer`.
  Every pilot document is `dev_only: true`; it is never used in a test split, and a re-pilot uses
  new documents. Training uses separate practice documents, which are not pilot items.
* **Records:** CLI packets only **(provisional, D8)**; durations recorded per item (D16);
  disagreements logged before adjudication (D19); originals never edited.

### 8.1 Pilot agreement targets (provisional, D11a)

These targets set how the pilot is judged, and are fixed before any pilot label is seen.
Annotators and raters do not apply them. Agreement is measured between the two independent,
submitted records of each item, before adjudication.

| Measure | Target | Reported as |
| --- | --- | --- |
| Skill F1 between annotators | ≥ 0.80 | F1 with the shared skills and each annotator's skill count: F1 = 2 × shared ÷ (A's skills + B's skills) |
| Context agreement (resume mentions both annotators found) | ≥ 0.85 | agreeing mentions of matched mentions |
| Importance agreement (job skills both annotators found) | ≥ 0.85 | agreeing skills of shared skills |
| Education agreement (highest completed level, per resume) | ≥ 0.90 | agreeing resumes of doubly annotated resumes |
| Experience within ±3 months | ≥ 80 % | agreeing resumes of the experience denominator below, with jointly unquantifiable resumes reported separately |
| Pair ordinal Krippendorff's α (overall score) | ≥ 0.67 | α with the number of rated pairs and its 95 % interval |

* **Counts with every figure.** Every percentage or share is reported with its raw count and
  denominator, e.g. "7 of 9 (77.8 %)". A target is met when the unrounded fraction reaches it;
  rounding never decides.
* **Experience agreement.** For each doubly annotated resume, compare the two `experience_months`
  figures:

  | The two figures | Class | In the denominator | Agrees |
  | --- | --- | --- | --- |
  | both given, differing by 3 months or less | agreement | yes | yes |
  | both given, differing by more than 3 months | miss | yes | no |
  | one given, the other `null` | miss (one-sided missing) | yes | no |
  | both `null` | jointly unquantifiable | no | — |

  Experience agreement = agreeing resumes ÷ (resumes with both figures + resumes with one figure).
  A one-sided missing figure is never excluded. Jointly unquantifiable resumes are reported
  separately, as a count of the doubly annotated resumes.

**Worked example (fictional, D11a).** Ten pilot resumes, each annotated by two annotators:

| Resumes | Annotator A | Annotator B | Difference | Class |
| --- | --- | --- | --- | --- |
| R1–R6 | various | various | 0–2 months | agreement |
| R7 | 30 | 33 | 3 months | agreement (the limit is inclusive) |
| R8 | 24 | 30 | 6 months | miss |
| R9 | 18 | `null` | — | miss (one-sided missing) |
| R10 | `null` | `null` | — | jointly unquantifiable |

* Experience within ±3 months: **7 of 9 (77.8 %)**. The target of 80 % is **not met**.
* Jointly unquantifiable: **1 of 10** resumes, reported separately.
* Silently dropping R9 would give 7 of 8 (87.5 %) and pass the target. That reading is excluded.

## Changes from v2.1

The changes from v2.0 to v2.1 are listed at the end of [`guidelines-v2.1.md`](guidelines-v2.1.md).
Every rule below follows a project-owner direction and stays provisional. None is approved.

* Section 0, D16: `duration_minutes` is optional under every guidelines version, including 2.1.
  A missing duration is `null` or absent, never 0, and does not invalidate a submission
  (owner implementation direction of 2026-11-10, Q5). The 2.1 text said import and validation
  refuse a submitted 2.1 record without it; that no longer applies (erratum E1 in
  [`ERRATA.md`](ERRATA.md)). D16 stays Pending.
* Section 6.1: the count of other required skills is defined (D7g). It includes responsibility-only
  skills, counts each distinct canonical skill once, and excludes core, preferred and negated
  skills. Core skills stay a separate condition. The score thresholds in §6.2 are unchanged.
  A second worked example was added to §6.2.
* Section 6.3: the PGDM/PGPM row (D7i) needs evidence in the resume of at least one condition: a
  two-year programme, or AICTE approval of that programme or the institution that awards it. An
  unrelated approval does not count. The one-year PG Diploma row now names diplomas other than a
  PGDM or PGPM. `level` and `qualification_label` are unchanged. Worked examples were added.
* Section 8.1 (new): the pilot agreement targets (D11a), with raw counts and denominators. A
  one-sided missing experience figure counts as a miss. Jointly unquantifiable experience is
  reported separately. The limit for experience agreement is ±3 months.
