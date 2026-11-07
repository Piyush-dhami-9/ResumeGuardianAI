# Annotation guidelines, v1.0

Annotate what the **document says**, not what the application outputs. Never copy predictions
into gold labels.

## General

* Offsets (`span`) are `[start, end)` character positions in the text printed by
  `python scripts/evaluate.py text <dataset> <folder>/<file>`. Record that command's
  `text_sha256`; if the document or extractor changes, validation will ask you to re-check spans.
* `surface` is the exact text at the span.
* Set `annotation.status` honestly: `draft` while incomplete, `single` with one annotator,
  `double` with two independent annotators, `adjudicated` once disagreements are resolved.
  `illustrative` is reserved for format demos.
* `annotated_on` is the date you annotated; "present" and "expected" are judged as of that date.

## Resume skills

Annotate **every mention** of a skill. Use the canonical name from
`data/skills/skills_database.csv` when it exists; otherwise use the common name. Skills outside the
database are wanted, because they measure coverage gaps.

| `context` | Use when | Example |
| --- | --- | --- |
| `used` | The candidate has applied the skill | "Built REST APIs in **Python**" |
| `negated` | The candidate explicitly lacks it | "No experience with **Java**" |
| `aspirational` | Learning, planning or wanting to learn it | "Currently learning **Kubernetes**" |
| `incidental` | Mentioned, but not as the candidate's skill | "Recruited for **Java** roles"; "**Go** getter"; "**Python** snake breeding" |

`section` is the resume section the mention appears in. Use `other` for unlabelled areas.

Example:
```json
{"skill": "Kubernetes", "surface": "Kubernetes", "span": [76, 86],
 "section": "summary", "context": "aspirational"}
```

## Education

One entry per qualification. `status` is `completed` if finished by `annotated_on`, otherwise
`in_progress` (e.g. "Pursuing", "expected 2027", "2024 – Present"). Use `null` dates when absent.
A field-of-study name ("M.Sc. in **Statistics**") is **not** a skill mention.

## Roles and experience

* One entry per position. `employment_type` is one of: `full_time`, `part_time`, `internship`,
  `contract`, `freelance`, `volunteer`, `other`.
* `experience_months` is total professional time in months, as of `annotated_on`:
  * count both endpoint months (Jan 2022 – Dec 2023 = 24);
  * count overlapping roles once;
  * include internships and part-time roles; exclude education and personal projects;
  * if a role gives only years, count from July of the start year to June of the end year;
  * use `null` if the document does not allow a reasonable estimate.
* `stated_years` is any figure the candidate claims in prose ("5+ years of experience" → 5).

## Job descriptions

* `importance` is `required`, `preferred` ("nice to have", "a plus", "bonus") or `negated`
  ("Java is not required", "No Kubernetes needed").
* `education_requirement.required_levels` lists **all** acceptable levels ("BS/MS" →
  `["Bachelor", "Master"]`). `no_degree_required` is true only when stated explicitly.
* `min_years` is the overall minimum ("1+ years AWS; 5+ years software" → 5); `null` if none.

## Relevance ratings (pairs)

Rate each resume for the job **independently**, before seeing the app's score.

| Score | Meaning |
| --- | --- |
| 4 | Strong fit: meets essentially all requirements |
| 3 | Good fit: meets most requirements, minor gaps |
| 2 | Partial fit: relevant background, notable gaps |
| 1 | Weak fit: little relevant overlap |
| 0 | Not a fit |

Use at least two raters per pair. Resolve disagreements of 2 or more points by discussion, and
record the final value in `adjudicated`.
