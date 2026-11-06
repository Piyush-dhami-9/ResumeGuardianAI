# Skills Database

`skills_database.csv` is the local, editable vocabulary used by the rule-based
skill extractor (`src/nlp/extractor.py`). It currently holds **195 skills**
across 16 categories.

| Column | Description |
| --- | --- |
| `skill` | Canonical display name (also matched in text). |
| `category` | Group used for charts and category-specific recommendations. |
| `aliases` | Pipe-separated (`|`) synonyms and abbreviations, e.g. `k8s|eks|aks`. |
| `case_sensitive` | `yes` for short names (`R`, `C`, `Go`, `Excel`, `Swift`) that must match their exact capitalisation, with stricter boundaries. |
| `ambiguous_terms` | *Optional.* Pipe-separated terms (the skill name and/or aliases) that are also ordinary English words, e.g. `Go`, `Swift`, `containers`, `networking`. |

## Ambiguous terms

A match on an ambiguous term only counts when it is in a technical context
(see `src/nlp/disambiguation.py`):

* inside a **Skills** section,
* on a line that contains only that term (e.g. `- Go`),
* in a delimited **list** (`Languages: Go, Rust, C++`),
* in the same sentence as another, unambiguous skill, or
* next to a technical **cue** ("programming", "APIs", "deployed", "experience with" ...).

Explicit **negative rules** run first, so "Go to market", "react to feedback",
"social networking", "shipping containers", "Grade: C" or "Ruby Patel" never
match. To add a new ambiguous skill, list the term in `ambiguous_terms` and,
if needed, add a negative rule to `NEGATIVE_RULES`.

Files without the `ambiguous_terms` column still load; every term is then
treated as unambiguous.

To adapt the project to another domain (e.g. finance or healthcare), add rows
with new categories. A recommendation template for an unknown category falls
back to a generic one in `src/scoring/recommendation.py`.
