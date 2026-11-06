# Skills Database

`skills_database.csv` is the local, editable vocabulary used by the rule-based
skill extractor (`src/nlp/extractor.py`). It currently holds **195 skills**
across 16 categories.

| Column | Description |
| --- | --- |
| `skill` | Canonical display name (also matched in text). |
| `category` | Group used for charts and category-specific recommendations. |
| `aliases` | Pipe-separated (`|`) synonyms and abbreviations, e.g. `k8s|eks|aks`. |
| `case_sensitive` | `yes` for ambiguous short names (`R`, `C`, `Go`, `Excel`, `Swift`) that must match their exact capitalisation, with stricter boundaries. |

To adapt the project to another domain (e.g. finance or healthcare), add rows
with new categories. A recommendation template for an unknown category falls
back to a generic one in `src/scoring/recommendation.py`.
