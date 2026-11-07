# ResumeGuardian AI

**An explainable, fully local Applicant Tracking System (ATS) built with classical NLP.**

ResumeGuardian AI compares a candidate's resume with a job description and produces an
ATS score, a component-by-component explanation of that score, a skill-gap analysis, and
prioritised, rule-based recommendations. Everything runs on your machine: no paid APIs,
no OpenAI, and documents are never sent anywhere. The app loads no external fonts or
scripts (verified: a full browser session makes no requests beyond `localhost`, with
Streamlit usage statistics disabled in `.streamlit/config.toml`).

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Streamlit](https://img.shields.io/badge/UI-Streamlit-ff4b4b)
![scikit-learn](https://img.shields.io/badge/ML-scikit--learn-f7931e)
![spaCy](https://img.shields.io/badge/NLP-spaCy%20%2B%20NLTK-09a3d5)
![Tests](https://img.shields.io/badge/tests-pytest-green)

---

## Table of contents

1. [Features](#features)
2. [Screenshots](#screenshots)
3. [Quick start](#quick-start)
4. [How it works](#how-it-works)
5. [Architecture](#architecture)
6. [The ATS scoring algorithm](#the-ats-scoring-algorithm)
7. [Project structure](#project-structure)
8. [Using the library from Python](#using-the-library-from-python)
9. [Sample data](#sample-data)
10. [Testing](#testing)
11. [Configuration & extension](#configuration--extension)
12. [Limitations & future work](#limitations--future-work)

---

## Features

| Area | What it does |
| --- | --- |
| **Universal parser** | Reads PDF (`pdfplumber`), DOCX incl. tables (`python-docx`), TXT (encoding auto-detection) and scanned JPG/PNG (`Pillow` + `pytesseract`). Scanned PDF pages are OCR'd automatically. File type is detected from **magic bytes**, not just the extension. |
| **Job description input** | Paste text or upload PDF / DOCX / TXT. |
| **NLP preprocessing** | Lowercasing → tech-term protection (`C++`, `Node.js`, `CI/CD`) → spaCy tokenization → punctuation removal → NLTK + domain stopwords → context-aware spaCy lemmatization → whitespace normalisation. Graceful fallbacks if models are missing. |
| **Feature engineering** | TF-IDF (`scikit-learn`) fitted on the resume + job description. |
| **Similarity engine** | Cosine similarity, returned raw (0–1) and as a percentage. |
| **Skill extraction** | 195-skill CSV database with aliases (`k8s` → Kubernetes) across 16 categories. Names that are also English words (Go, Swift, React, Flask, C …) need technical context, so "Go to market" or "react to feedback" are ignored. Detects **matched**, **missing** (required vs. preferred) and **additional** skills. |
| **Education & experience** | Degree level + field of study; years of experience from explicit statements *and* merged employment date ranges. |
| **Explainable ATS score** | 45 % similarity · 30 % skills · 15 % education · 10 % experience, each with human-readable evidence. |
| **Recommendations** | Rule-based, prioritised (High/Medium/Low), each with the *trigger* that fired it. |
| **Dashboard** | Three-page Streamlit app with a score gauge, metric cards, progress bars, Plotly charts, tables and Markdown/JSON report downloads. |

---

## Screenshots

> Screenshots generated from the bundled sample data (`resume_data_scientist.txt` vs `job_data_scientist.txt`).
> Replace them with your own captures in `docs/screenshots/` if you customise the UI.

| Home | Analysis | Recommendations |
| --- | --- | --- |
| ![Home page](docs/screenshots/home.png) | ![Analysis page](docs/screenshots/analysis.png) | ![Recommendations page](docs/screenshots/recommendations.png) |

---

## Quick start

### 1. Prerequisites

* Python **3.10+**
* *(Optional, for scanned images/PDFs)* the **Tesseract OCR** binary:

| OS | Command |
| --- | --- |
| macOS | `brew install tesseract` |
| Ubuntu / Debian | `sudo apt install tesseract-ocr` |
| Windows | Install from the [UB-Mannheim build](https://github.com/UB-Mannheim/tesseract/wiki) and add it to `PATH` |

Without Tesseract everything else works; the app shows a notice and rejects image uploads with a clear message.

The app finds Tesseract even when it is not on the launching process's `PATH`. This happens when an IDE,
launchd or cron does not read `~/.zprofile`. Discovery order:

1. `RESUMEGUARDIAN_TESSERACT_CMD`: an explicit path, e.g.
   `RESUMEGUARDIAN_TESSERACT_CMD=/opt/homebrew/bin/tesseract streamlit run app.py`.
   If it is set but is not an executable file, a warning is logged and discovery continues.
2. `tesseract` on `PATH`.
3. `/opt/homebrew/bin/tesseract` (Homebrew on Apple Silicon).
4. `/usr/local/bin/tesseract` (Homebrew on Intel Macs, many Linux installs).

The selected executable is used for both the availability check and every OCR call. Nothing on the
machine (PATH, shell files) is modified.

### 2. Install

```bash
git clone https://github.com/<your-username>/ResumeGuardian-AI.git
cd ResumeGuardian-AI
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt    # also installs the spaCy en_core_web_sm model
python scripts/setup_nlp.py        # downloads NLTK stopwords / WordNet (one-off)
```

> **macOS SSL error?** If NLTK downloads fail with `CERTIFICATE_VERIFY_FAILED`,
> `scripts/setup_nlp.py` already uses the `certifi` bundle; alternatively run
> `/Applications/Python\ 3.x/Install\ Certificates.command`.

### 3. Run

```bash
streamlit run app.py
```

Open <http://localhost:8501>, pick **Sample** for both inputs, and click **Analyze resume**.

---

## How it works

1. **Parse.** `DocumentParser` sniffs the file type (`%PDF`, `PK..`, PNG/JPEG headers), routes it to the matching reader and normalises the text (unicode, bullets, smart quotes, whitespace).
2. **Preprocess.** `TextPreprocessor` turns each document into clean lemmas. Skill names from the database are *protected* from lemmatization so that `pandas` never becomes `panda` and `data` never becomes `datum`.
3. **Vectorize.** `TfidfFeatureExtractor` fits a TF-IDF model on the two documents and returns one vector per document.
4. **Compare.** `SimilarityEngine` computes the cosine similarity of the two vectors.
5. **Extract.** `SkillExtractor`, `EducationExtractor` and `ExperienceExtractor` pull structured evidence from the raw text.
6. **Score.** `ATSScorer` combines the four components with configurable weights.
7. **Advise.** `RecommendationEngine` runs transparent rules over all the evidence.

---

## Architecture

```mermaid
flowchart LR
    subgraph Input
        R[Resume<br/>PDF · DOCX · TXT · JPG/PNG]
        J[Job description<br/>Paste · PDF · DOCX · TXT]
    end

    subgraph Parser["src/parser"]
        DP[DocumentParser<br/>magic-byte detection]
        PDF[PdfReader<br/>+ OCR fallback]
        DOCX[DocxReader]
        TXT[TxtReader]
        IMG[ImageReader<br/>Tesseract OCR]
    end

    subgraph NLP["src/nlp"]
        PRE[TextPreprocessor<br/>spaCy + NLTK]
        VEC[TfidfFeatureExtractor]
        SIM[SimilarityEngine<br/>cosine]
        SK[SkillExtractor<br/>skills_database.csv]
        EDU[EducationExtractor]
        EXP[ExperienceExtractor]
    end

    subgraph Scoring["src/scoring"]
        ATS[ATSScorer<br/>45 / 30 / 15 / 10]
        Q[Resume quality checks]
        REC[RecommendationEngine]
    end

    UI[Streamlit dashboard<br/>app.py]
    REP[Markdown / JSON report]

    R --> DP
    J --> DP
    DP --> PDF & DOCX & TXT & IMG
    PDF & DOCX & TXT & IMG --> PRE
    PRE --> VEC --> SIM --> ATS
    DP -- raw text --> SK & EDU & EXP & Q
    SK & EDU & EXP --> ATS
    ATS --> REC
    SK & EDU & EXP & Q --> REC
    ATS & REC --> UI --> REP
```

`src/pipeline.py` (`ResumeAnalyzer`) is the facade that wires these components together;
the UI never talks to individual modules directly.

---

## The ATS scoring algorithm

```
ATS = 100 × (0.45·S + 0.30·K + 0.15·E + 0.10·X)
```

| Symbol | Component | How it is computed (0–1) |
| --- | --- | --- |
| **S** | Document similarity | Cosine similarity of the TF-IDF vectors of the preprocessed resume and job description. |
| **K** | Skill match | Importance-weighted coverage: `Σ weight(matched) / Σ weight(job skills)`. Skills under a *Preferred / Nice to have* heading (or on a line saying "a plus", "bonus", …) weigh 0.5; all others weigh 1.0. |
| **E** | Education match | `0.8 × level + 0.2 × field`. *Level* = 1 if the highest **completed** degree ≥ the minimum **required** degree, else the ratio of ordinal levels (High School 1 … Doctorate 6). Degrees in progress ("pursuing", "expected 2027") and degrees the job only *prefers* are reported but not scored; "No degree required" counts as no requirement. *Field* = 1 on an exact field match, 0.75 if the job accepts a "related field" and the candidate has a STEM field, else 0. |
| **X** | Experience match | `min(1, candidate years / required years)`. Candidate years = total months covered by **merged** dated roles in the Experience section (see the date policy below). A stated "N years of experience" is used only when no role has dates, and is labelled unverified; if it disagrees with the timeline, the explanation reports the discrepancy. Required years = largest minimum stated in an experience sentence ("3-5 years" → 3). |

**Required vs. preferred.** Every skill or degree mention is classified by its own
sentence: a sentence saying "preferred / nice to have / a plus / bonus" is preferred, one
saying "required / must" is required, otherwise it inherits the current section. Any new
heading, with or without a colon, ends a "Preferred" section.

**Experience date policy.** Durations count both endpoint months (`Jan 2019 – Jan 2021`
= 25 months). A year-only endpoint is mapped to mid-year (start → July, end → June), so
`2019 – 2021` = 24 months.

| Form | Example | Notes |
| --- | --- | --- |
| Month name + year | `Jan 2020 – Jun 2021`, `Sept 2020 – Present` | |
| Month-first numeric | `03/2019 – 06/2021`, `01.2020 – 06.2021` | |
| Year-first numeric (ISO) | `2019-03 – 2021-06`, `2019/03 – 2021/06` | |
| Two-digit year | `Jan '20 – Mar '22` | `'yy` never resolves to a future year |
| Year only | `2019 – 2021`, `2024 – Present` | mid-year rule above |
| Short year range | `2022-23`, `FY2020–21` | dash only; the end must be 13–99 and later than the start |
| Seasons | `Summer 2022`, `Fall 2021 – Spring 2022` | standalone seasons: Experience section only |
| Open-ended | `Since 2020`, `Since Mar 2021` | Experience section only |

Conservative rules (no invented experience):
- A single date (`2021`, `2021-05`, `2024/01`) is not a range and adds nothing.
- `2010-11` could mean November 2010 or 2010–2011, so short ranges whose end could be a month (01–12) are ignored. `2021/22` is also ignored, because `/` marks year-month notation.
- A range with an impossible month (`2019/13`, `13/2020`, `2019-00`) is rejected.
- Ranges starting in the future are ignored, and end dates are capped at the current month.
- Overlapping roles are merged.
- `Since …` and standalone seasons count only inside a recognised Experience section (`Experience`, `Work`, `Work Experience`, `Employment`, …), so "coding since 2010" in a summary or "Dean's list, Fall 2019" adds nothing. Without such a heading, only explicit start–end ranges outside the Education/Projects sections are counted.

When the job is silent on education or experience, a documented **policy** value is used
(`ScoringPolicy` in `src/config.py`) and stated in the explanation. Scores are never hardcoded:
every number traces back to evidence in the two documents.

**Score bands:** ≥ 80 Excellent · ≥ 65 Good · ≥ 50 Fair · < 50 Needs improvement.

### Results on the bundled samples

Each resume scores highest against the job it was written for:

| Resume ↓ / Job → | Data Scientist | Full Stack | ML Engineer |
| --- | --- | --- | --- |
| `resume_data_scientist.txt` | **66.0** | 38.2 | 36.6 |
| `resume_web_developer.docx` | 27.4 | **63.3** | 23.7 |
| `resume_ml_engineer.pdf` | 51.7 | 38.2 | **71.4** |

> **A note on similarity.** The TF-IDF model is fitted on just two documents, so raw cosine similarity
> for a genuinely good match is typically 35–55 %, not 90 %. The skill, education and experience
> components complement it with structured evidence. Unigram features are used because bigrams are
> mostly unique to one document and roughly halve the similarity of real matches.

---

## Project structure

```
ResumeGuardian-AI/
├── app.py                      # Streamlit dashboard (Home · Analysis · Recommendations)
├── requirements.txt
├── README.md
├── .gitignore
├── .streamlit/config.toml      # theme & upload limit
├── data/
│   ├── resumes/                # sample resumes (.txt, .docx, .pdf, .png)
│   ├── jobs/                   # sample job descriptions (.txt, .docx, .pdf)
│   └── skills/
│       ├── skills_database.csv # 195 skills · 16 categories · aliases
│       └── README.md
├── docs/screenshots/
├── scripts/
│   ├── generate_samples.py     # regenerates every sample file
│   ├── sample_content.py       # text of the fictional samples
│   └── setup_nlp.py            # downloads NLTK data & spaCy model
├── src/
│   ├── config.py               # weights, policies, thresholds, paths
│   ├── pipeline.py             # ResumeAnalyzer facade + AnalysisResult
│   ├── parser/
│   │   ├── base_reader.py      # abstract template-method reader
│   │   ├── pdf_reader.py
│   │   ├── docx_reader.py
│   │   ├── txt_reader.py
│   │   ├── image_reader.py
│   │   └── parser.py           # DocumentParser (type detection + dispatch)
│   ├── nlp/
│   │   ├── preprocess.py       # TextPreprocessor
│   │   ├── vectorizer.py       # TfidfFeatureExtractor
│   │   ├── similarity.py       # SimilarityEngine
│   │   ├── extractor.py        # SkillDatabase / SkillExtractor
│   │   ├── profile_extractor.py# EducationExtractor / ExperienceExtractor
│   │   ├── disambiguation.py   # context rules for ambiguous skill names
│   │   ├── job_context.py      # required vs. preferred sentence classifier
│   │   └── sections.py         # resume section detection
│   ├── scoring/
│   │   ├── ats_score.py        # ATSScorer
│   │   ├── quality.py          # metrics, action verbs, sections, contact info
│   │   └── recommendation.py   # RecommendationEngine
│   ├── ui/                     # theme, HTML components, Plotly charts
│   └── utils/                  # logging, exceptions, text helpers, reports
└── tests/                      # pytest suite (parser, NLP, scoring, end-to-end)
```

---

## Using the library from Python

```python
from src.pipeline import ResumeAnalyzer
from src.utils.report import build_markdown_report

analyzer = ResumeAnalyzer()
result = analyzer.analyze_files("data/resumes/resume_ml_engineer.pdf",
                                "data/jobs/job_ml_engineer.pdf")

print(result.ats.overall, result.ats.band)        # 71.4 Good match
for c in result.ats.components:
    print(f"{c.label}: {c.percentage}% → {c.contribution} pts")
print("Missing:", result.skills.missing_required)

for rec in result.recommendations.recommendations:
    print(f"[{rec.priority.label}] {rec.title}  (why: {rec.trigger})")

open("report.md", "w").write(build_markdown_report(result))
```

Plain strings work too: `analyzer.analyze_text(resume_text, job_text)`.

---

## Sample data

All people and companies in the samples are fictional.

| File | Format | Purpose |
| --- | --- | --- |
| `resumes/resume_data_scientist.txt` | TXT | Strong match for the data-scientist job |
| `resumes/resume_web_developer.docx` | DOCX (with a table) | Full-stack developer |
| `resumes/resume_ml_engineer.pdf` | PDF (text layer) | Senior ML engineer |
| `resumes/resume_fresher.png` | PNG | "Scanned" entry-level resume for OCR |
| `jobs/job_data_scientist.txt` | TXT | NLP data-scientist role |
| `jobs/job_full_stack.docx` | DOCX | Full-stack engineer role |
| `jobs/job_ml_engineer.pdf` | PDF | ML platform engineer role |

Regenerate them with `python scripts/generate_samples.py`.

---

## Testing

```bash
pytest -q
```

The suite covers every parser (including encoding detection and magic-byte overrides),
each preprocessing step, TF-IDF/similarity edge cases, skill false positives (`R&D`,
`C-level`, `Scrum Master`), education and experience scoring, the weighted ATS formula,
recommendation priorities, and end-to-end runs on the sample data. The OCR test runs only
when Tesseract is installed.

---

## Configuration & extension

* **Weights, policies and bands:** edit `src/config.py` (`ScoringWeights`, `ScoringPolicy`, `ScoreBands`). Weights are validated to sum to 1.
* **New skills or domains:** add rows to `data/skills/skills_database.csv`; see `data/skills/README.md`.
* **New recommendation wording:** add a `SkillTemplate` for the category in `src/scoring/recommendation.py`.
* **New file formats:** subclass `BaseReader`, implement `_extract_text`, and pass it to `DocumentParser(readers=[...])`.
* **Logging:** `RESUMEGUARDIAN_LOG_LEVEL=DEBUG streamlit run app.py`.

### Security and resource limits

All limits live in `SecurityLimits` (`src/config.py`) and can be overridden per parser,
e.g. `DocumentParser(limits=SecurityLimits(max_pdf_pages=10))`.

| Limit | Default | Behaviour |
| --- | --- | --- |
| `max_upload_bytes` | 10 MB | Matches `server.maxUploadSize` in `.streamlit/config.toml`; file objects are read with a bound |
| `max_pdf_pages` | 30 | Larger PDFs are rejected before any page is processed |
| `max_ocr_pages` | 15 | Rejected before OCR starts if more pages lack a text layer |
| `ocr_dpi` / `min_ocr_dpi` | 200 / 72 | Pages are rendered at 200 DPI, or lower if needed to fit the pixel budget; below 72 DPI the page is rejected |
| `max_render_pixels` | 12 MP per page | Also caps OCR upscaling of rendered pages |
| `max_ocr_total_pixels` | 60 MP per document | Total OCR rendering budget, checked before OCR starts |
| `max_image_pixels` / `max_image_side` | 50 MP / 12,000 px | Checked from the image header before pixels are decoded |
| `max_ocr_upscale` | 4× | Small images are never upscaled beyond this or the pixel limit |
| `ocr_timeout_seconds` | 60 | Per Tesseract call |

Other safeguards:

* **Uploads are parsed from memory.** Filesystem paths are accepted only inside
  `TRUSTED_DOCUMENT_ROOTS` (the bundled `data/` directory). Paths are resolved first, so
  `..` traversal and symlinks that point outside are rejected. Low-level readers never
  open paths.
* **Binary files renamed `.txt` are rejected.** Detection uses null bytes and the
  control-character ratio; UTF-16 files with a byte-order mark are still accepted.
* **Safe errors.** Every error has a curated `user_message`. The UI never shows raw
  library messages or stack traces, and a failed upload clears any previous analysis.
* **Privacy-conscious logs.** Filenames are replaced by a keyed, per-process identifier
  (`doc=4ca48de824e4`), and document text is never logged. Failures are logged as an
  exception type and code location without the exception message, which could quote the
  document.

---

## Limitations & future work

* Skill extraction is dictionary-based: skills not in the CSV are not detected. Context
  rules for ambiguous names are heuristics: an ambiguous word in a technical sentence
  can still be misread, and a genuine mention with no technical context can be missed.
* TF-IDF captures lexical, not semantic, similarity ("ML" ≠ "statistical learning"). A local
  sentence-embedding model (e.g. `sentence-transformers`) could be added as an extra component.
* Multi-column PDF layouts can interleave text; section detection relies on standard headings.
* Scores are heuristic guidance for candidates, **not** a hiring decision tool.
* The app has no authentication and is meant to run locally for one user. Do not expose it
  on a network without adding access control.

---

## License

MIT. Free to use for learning, portfolios and academic projects.
