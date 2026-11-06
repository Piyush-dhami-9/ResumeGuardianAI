"""ResumeGuardian AI: Streamlit dashboard.

Run with::

    streamlit run app.py

Pages
-----
* **Home**: upload a resume and upload / paste a job description.
* **Analysis**: ATS score, similarity, skills, education and experience.
* **Recommendations**: prioritised improvement report with downloads.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import (  # noqa: E402
    DEFAULT_CONFIG,
    SAMPLE_JOB_DIR,
    SAMPLE_RESUME_DIR,
    SUPPORTED_JOB_EXTENSIONS,
    SUPPORTED_RESUME_EXTENSIONS,
)
from src.parser.image_reader import is_tesseract_available  # noqa: E402
from src.parser.parser import DocumentParser, ParsedDocument  # noqa: E402
from src.pipeline import AnalysisResult, ResumeAnalyzer  # noqa: E402
from src.scoring.recommendation import Priority  # noqa: E402
from src.ui import charts  # noqa: E402
from src.ui.components import chips, key_values, recommendation_card, section  # noqa: E402
from src.ui.theme import BAND_COLORS, GLOBAL_CSS, MONO_STACK  # noqa: E402
from src.utils.errors import describe_error, diagnostic_summary  # noqa: E402
from src.utils.exceptions import ResumeGuardianError  # noqa: E402
from src.utils.logger import get_logger  # noqa: E402
from src.utils.report import build_json_report, build_markdown_report  # noqa: E402

st.set_page_config(
    page_title="ResumeGuardian AI",
    page_icon=":material/shield_person:",
    layout="wide",
    initial_sidebar_state="expanded",
)
st.markdown(GLOBAL_CSS, unsafe_allow_html=True)

RESULT_KEY = "analysis_result"
logger = get_logger("app")


# --------------------------------------------------------------------------- #
# Cached resources & helpers
# --------------------------------------------------------------------------- #
@st.cache_resource(show_spinner="Loading NLP models…")
def get_analyzer() -> ResumeAnalyzer:
    """Create the analyzer once per server process (spaCy loading is slow)."""
    return ResumeAnalyzer(DEFAULT_CONFIG)


def sample_files(directory: Path, extensions: tuple[str, ...]) -> dict[str, Path]:
    """Map display names to sample files in ``directory``."""
    if not directory.is_dir():
        return {}
    return {p.name: p for p in sorted(directory.iterdir()) if p.suffix.lower() in extensions}


def get_result() -> AnalysisResult | None:
    """Return the analysis stored in the session, if any."""
    return st.session_state.get(RESULT_KEY)


def require_result() -> AnalysisResult | None:
    """Return the current result or render a prompt to run an analysis."""
    result = get_result()
    if result is None:
        st.info("No analysis yet. Upload a resume and a job description on the Home page.",
                icon=":material/info:")
        if st.button("Go to Home", icon=":material/arrow_back:", type="primary"):
            st.switch_page(home_page)
    return result


def report_failure(exc: Exception, stage: str) -> None:
    """Show a safe message, log a privacy-safe diagnostic and drop stale results.

    Raw exception messages and stack traces never reach the UI; known errors
    show their curated ``user_message`` and anything else a generic sentence.
    """
    if isinstance(exc, ResumeGuardianError):
        logger.info("%s rejected: %s", stage, type(exc).__name__)
    else:  # unexpected: keep the category and location for developers
        logger.error("%s failed unexpectedly: %s", stage, diagnostic_summary(exc))
    st.session_state.pop(RESULT_KEY, None)  # never show an analysis of other documents
    st.error(describe_error(exc), icon=":material/error:")


def fmt_years(value: float | None) -> str:
    """Format a number of years for display."""
    return "not stated" if value is None else f"{value:g} yrs"


# --------------------------------------------------------------------------- #
# Sidebar
# --------------------------------------------------------------------------- #
def render_sidebar() -> None:
    """Brand, current documents and scoring explanation."""
    with st.sidebar:
        st.markdown("### ResumeGuardian AI")
        st.caption("Explainable ATS analysis that runs entirely on your machine.")
        result = get_result()
        if result:
            color = BAND_COLORS.get(result.ats.band, "#0F766E")
            st.markdown(
                f"<div style=\"font:600 2rem {MONO_STACK};color:{color}\">"
                f"{result.ats.overall:.1f}</div><div style='margin-top:-0.3rem'>{result.ats.band}</div>",
                unsafe_allow_html=True,
            )
            st.caption(f"Resume: {result.resume.source_name}  \nJob: {result.job.source_name}")
        st.divider()
        with st.expander("How the score works", icon=":material/calculate:"):
            w = DEFAULT_CONFIG.weights
            st.markdown(
                f"- **{w.similarity:.0%}** document similarity (TF-IDF + cosine)\n"
                f"- **{w.skills:.0%}** skill match ({len(get_analyzer().skill_extractor.database)}-skill database)\n"
                f"- **{w.education:.0%}** education level & field\n"
                f"- **{w.experience:.0%}** years of experience\n\n"
                "Each component is computed from evidence in your documents; "
                "every score comes with an explanation."
            )
        if not is_tesseract_available():
            st.warning("Tesseract OCR not found: image resumes and scanned PDFs can't be read. "
                       "Install it with `brew install tesseract` or `apt install tesseract-ocr`.",
                       icon=":material/document_scanner:")


# --------------------------------------------------------------------------- #
# Home page
# --------------------------------------------------------------------------- #
def resume_input(analyzer: ResumeAnalyzer) -> ParsedDocument | None:
    """Render the resume input widgets and return the parsed resume."""
    st.markdown("**1 · Resume**")
    source = st.segmented_control("Resume source", ["Upload", "Sample"], default="Upload",
                                  key="resume_source", label_visibility="collapsed")
    if source == "Sample":
        samples = sample_files(SAMPLE_RESUME_DIR, SUPPORTED_RESUME_EXTENSIONS)
        name = st.selectbox("Sample resume", list(samples), key="resume_sample")
        return analyzer.resume_parser.parse(samples[name]) if name else None
    upload = st.file_uploader(
        "Resume file", type=[e.lstrip(".") for e in SUPPORTED_RESUME_EXTENSIONS],
        help="PDF, DOCX, TXT, or a scanned JPG/PNG (OCR).", key="resume_upload")
    return analyzer.resume_parser.parse(upload, upload.name) if upload else None


def job_input(analyzer: ResumeAnalyzer) -> ParsedDocument | None:
    """Render the job-description input widgets and return the parsed job."""
    st.markdown("**2 · Job description**")
    source = st.segmented_control("Job source", ["Paste", "Upload", "Sample"], default="Paste",
                                  key="job_source", label_visibility="collapsed")
    if source == "Sample":
        samples = sample_files(SAMPLE_JOB_DIR, SUPPORTED_JOB_EXTENSIONS)
        name = st.selectbox("Sample job description", list(samples), key="job_sample")
        return analyzer.job_parser.parse(samples[name]) if name else None
    if source == "Upload":
        upload = st.file_uploader("Job description file",
                                  type=[e.lstrip(".") for e in SUPPORTED_JOB_EXTENSIONS],
                                  key="job_upload")
        return analyzer.job_parser.parse(upload, upload.name) if upload else None
    text = st.text_area("Job description", height=260, key="job_text",
                        placeholder="Paste the full job posting here: responsibilities, "
                                    "requirements and nice-to-haves.")
    return DocumentParser.parse_text(text, "pasted job description") if text.strip() else None


def home() -> None:
    """Landing page with document inputs."""
    st.markdown(
        """
        <div class="rg-hero">
          <div class="rg-eyebrow">Applicant Tracking System · NLP</div>
          <h1>See your resume the way an ATS does.</h1>
          <p>Upload a resume and a job description. ResumeGuardian parses both, measures how
          closely they align, explains every point of the score, and tells you what to fix.</p>
        </div>
        <div class="rg-steps">
          <div class="rg-step"><b>01</b><div>Parse</div><span>PDF, DOCX, TXT &amp; OCR for images</span></div>
          <div class="rg-step"><b>02</b><div>Process</div><span>spaCy + NLTK cleaning &amp; lemmas</span></div>
          <div class="rg-step"><b>03</b><div>Score</div><span>TF-IDF similarity, skills, education, experience</span></div>
          <div class="rg-step"><b>04</b><div>Improve</div><span>Prioritised, explainable recommendations</span></div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    analyzer = get_analyzer()
    left, right = st.columns(2, gap="large")
    resume: ParsedDocument | None = None
    job: ParsedDocument | None = None
    with left, st.container(border=True):
        try:
            resume = resume_input(analyzer)
            if resume:
                st.caption(f"✓ {resume.source_name}: {resume.word_count} words extracted "
                           f"({resume.file_type.lstrip('.').upper()})")
        except Exception as exc:  # noqa: BLE001 - reported safely, never swallowed
            report_failure(exc, "resume_input")
    with right, st.container(border=True):
        try:
            job = job_input(analyzer)
            if job:
                st.caption(f"✓ {job.source_name}: {job.word_count} words")
        except Exception as exc:  # noqa: BLE001 - reported safely, never swallowed
            report_failure(exc, "job_input")

    ready = resume is not None and job is not None
    if st.button("Analyze resume", type="primary", icon=":material/insights:",
                 disabled=not ready, width="stretch") and resume is not None and job is not None:
        st.session_state.pop(RESULT_KEY, None)
        with st.spinner("Running NLP pipeline…"):
            try:
                st.session_state[RESULT_KEY] = analyzer.analyze(resume, job)
            except Exception as exc:  # noqa: BLE001 - reported safely, never swallowed
                report_failure(exc, "analysis")
                return
        st.switch_page(analysis_page)
    if not ready:
        st.caption("Provide both documents to enable analysis. Tip: choose **Sample** to try it instantly.")


# --------------------------------------------------------------------------- #
# Analysis page
# --------------------------------------------------------------------------- #
def render_overview(result: AnalysisResult) -> None:
    """Gauge plus headline metrics."""
    ats, skills, edu, exp = result.ats, result.skills, result.education, result.experience
    gauge_col, metrics_col = st.columns([1, 1.6], gap="large")
    with gauge_col, st.container(border=True):
        st.markdown("**Overall ATS score**")
        st.plotly_chart(charts.score_gauge(ats), width="stretch", config={"displayModeBar": False})
        color = BAND_COLORS.get(ats.band, "#0F766E")
        st.markdown(f"<div class='rg-score-label' style='color:{color}'>{ats.band}</div>",
                    unsafe_allow_html=True)
    with metrics_col:
        row1 = st.columns(2)
        row1[0].metric("Similarity", f"{result.similarity.percentage:.1f}%", border=True,
                       help=f"Raw cosine similarity: {result.similarity.score:.4f}")
        row1[1].metric("Skills matched", f"{len(skills.matched)} / {len(skills.job_skills)}",
                       border=True, help=f"Importance-weighted coverage: {skills.weighted_coverage:.0%}")
        row2 = st.columns(2)
        row2[0].metric("Education", edu.highest_level or "Not found", border=True,
                       delta=f"required: {edu.required_level or 'none'}", delta_color="off",
                       delta_arrow="off")
        row2[1].metric("Experience", fmt_years(exp.resume_years), border=True,
                       delta=f"required: {fmt_years(exp.required_years)}", delta_color="off",
                       delta_arrow="off")


def render_breakdown(result: AnalysisResult) -> None:
    """Weighted component breakdown with explanations."""
    st.markdown(section("Score breakdown", "Each bar shows points earned out of the component's "
                                           "maximum. Expand a component to see the evidence."),
                unsafe_allow_html=True)
    chart_col, detail_col = st.columns([1.25, 1], gap="large")
    with chart_col:
        st.plotly_chart(charts.component_breakdown(result.ats), width="stretch",
                        config={"displayModeBar": False})
    with detail_col:
        for comp in result.ats.components:
            st.progress(comp.score, text=f"**{comp.label}**: {comp.percentage:.0f}% × {comp.weight:.0%} "
                                         f"= {comp.contribution:.1f} pts")
            with st.expander("Why this score?"):
                for line in comp.explanation:
                    st.markdown(f"- {line}")


def render_skills(result: AnalysisResult) -> None:
    """Matched / missing / additional skills, chart and table."""
    skills = result.skills
    st.markdown(section("Skills", f"{len(skills.job_skills)} skills detected in the job description "
                                  "using the local skills database."), unsafe_allow_html=True)
    cols = st.columns(3, gap="medium")
    counts = {name: f"×{n}" for name, n in skills.resume_counts.items() if n > 1}
    with cols[0], st.container(border=True):
        st.markdown(f"**Matched** · {len(skills.matched)}")
        st.markdown(chips(skills.matched, "matched", counts), unsafe_allow_html=True)
    with cols[1], st.container(border=True):
        st.markdown(f"**Missing** · {len(skills.missing)}")
        st.markdown(chips(skills.missing_required, "required", empty="No required skills missing")
                    + chips(skills.missing_preferred, "preferred", {s: "pref" for s in skills.missing_preferred}, empty=""),
                    unsafe_allow_html=True)
    with cols[2], st.container(border=True):
        st.markdown(f"**Additional** · {len(skills.additional)}")
        st.markdown(chips(skills.additional, "additional", counts, empty="None"), unsafe_allow_html=True)

    chart_tab, table_tab = st.tabs(["By category", "Skill table"])
    with chart_tab:
        if skills.job_skills:
            st.plotly_chart(charts.skills_by_category(skills), width="stretch",
                            config={"displayModeBar": False})
        else:
            st.caption("No known skills were found in the job description.")
    with table_tab:
        rows = [
            {"Skill": name, "Category": js.category,
             "Importance": "Required" if js.required else "Preferred",
             "In resume": name in skills.resume_counts,
             "Resume mentions": skills.resume_counts.get(name, 0)}
            for name, js in skills.job_skills.items()
        ] + [
            {"Skill": name, "Category": skills.categories.get(name, "Other"),
             "Importance": "Not requested", "In resume": True,
             "Resume mentions": skills.resume_counts[name]}
            for name in skills.additional
        ]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
                     column_config={"In resume": st.column_config.CheckboxColumn()})


def render_profile(result: AnalysisResult) -> None:
    """Education and experience evidence."""
    edu, exp = result.education, result.experience
    left, right = st.columns(2, gap="large")
    with left:
        st.markdown(section("Education"), unsafe_allow_html=True)
        with st.container(border=True):
            st.markdown(key_values([
                ("Highest degree", edu.highest_level or "Not detected"),
                ("In progress", ", ".join(edu.pursuing_degrees) or "None"),
                ("Field of study", ", ".join(edu.resume_fields) or "Not detected"),
                ("Job requires", edu.required_level
                 or ("No degree required" if edu.no_degree_required else "Not stated")),
                ("Job prefers", ", ".join(edu.preferred_degrees) or "None"),
                ("Job fields", (", ".join(edu.job_fields) or "Any")
                 + (" (related accepted)" if edu.accepts_related_field else "")),
                ("Match", f"{edu.score:.0%}"),
            ]), unsafe_allow_html=True)
            if edu.evidence:
                st.caption("Evidence: " + " · ".join(edu.evidence))
    with right:
        st.markdown(section("Experience"), unsafe_allow_html=True)
        with st.container(border=True):
            st.markdown(key_values([
                ("Estimated total", fmt_years(exp.resume_years)),
                ("From timeline", fmt_years(exp.timeline_years)),
                ("Stated in text", fmt_years(exp.stated_years) if exp.stated_years else "—"),
                ("Job requires", f"{exp.required_years:g}+ yrs" if exp.required_years else "Not stated"),
                ("Match", f"{exp.score:.0%}"),
            ]), unsafe_allow_html=True)
            if exp.date_ranges:
                st.caption("Dated roles: " + " · ".join(exp.date_ranges))


def render_keywords(result: AnalysisResult) -> None:
    """TF-IDF keyword coverage and NLP pipeline internals."""
    st.markdown(section("Keyword coverage", "Highest-weighted job terms after preprocessing. "
                                           "Teal = found in resume, orange = missing."),
                unsafe_allow_html=True)
    if result.vectors.vocabulary_size:
        st.plotly_chart(charts.keyword_coverage(result.vectors), width="stretch",
                        config={"displayModeBar": False})
    with st.expander("Inspect the NLP pipeline", icon=":material/data_object:"):
        st.caption(f"Vocabulary size: {result.vectors.vocabulary_size} terms · "
                   f"analysis time: {result.elapsed_seconds:.2f}s")
        a, b = st.columns(2)
        a.text_area("Resume: extracted text", result.resume.text, height=220, disabled=True)
        b.text_area("Resume: preprocessed tokens", result.processed_resume, height=220, disabled=True)
        c, d = st.columns(2)
        c.text_area("Job: extracted text", result.job.text, height=220, disabled=True)
        d.text_area("Job: preprocessed tokens", result.processed_job, height=220, disabled=True)


def analysis() -> None:
    """Analysis dashboard."""
    result = require_result()
    if result is None:
        return
    st.markdown('<div class="rg-eyebrow">Analysis</div>', unsafe_allow_html=True)
    st.title("ATS match report")
    st.caption(f"{result.resume.source_name}  →  {result.job.source_name}")
    render_overview(result)
    render_breakdown(result)
    render_skills(result)
    render_profile(result)
    render_keywords(result)
    if st.button("View recommendations", type="primary", icon=":material/arrow_forward:"):
        st.switch_page(recommendations_page)


# --------------------------------------------------------------------------- #
# Recommendations page
# --------------------------------------------------------------------------- #
def recommendations() -> None:
    """Prioritised improvement report with downloads."""
    result = require_result()
    if result is None:
        return
    report = result.recommendations
    st.markdown('<div class="rg-eyebrow">Recommendations</div>', unsafe_allow_html=True)
    st.title("Improvement report")
    st.caption("Every suggestion is produced by a transparent rule; the WHY line shows the evidence "
               "that triggered it.")

    cols = st.columns(4)
    cols[0].metric("ATS score", f"{result.ats.overall:.1f}", border=True)
    for col, priority in zip(cols[1:], Priority):
        col.metric(f"{priority.label} priority", len(report.by_priority(priority)), border=True)

    if report.strengths:
        st.markdown(section("What's working"), unsafe_allow_html=True)
        with st.container(border=True):
            for strength in report.strengths:
                st.markdown(f":material/check_circle: {strength}")

    st.markdown(section("Action items"), unsafe_allow_html=True)
    selected = st.pills("Filter by priority", [p.label for p in Priority], selection_mode="multi",
                        default=[p.label for p in Priority], label_visibility="collapsed")
    shown = [r for r in report.recommendations if r.priority.label in (selected or [])]
    if not report.recommendations:
        st.success("No issues found: this resume is well aligned with the job.")
    for rec in shown:
        st.markdown(recommendation_card(rec), unsafe_allow_html=True)

    st.markdown(section("Download report"), unsafe_allow_html=True)
    stem = Path(result.resume.source_name).stem or "resume"
    d1, d2, _ = st.columns([1, 1, 2])
    d1.download_button("Markdown report", build_markdown_report(result),
                       file_name=f"{stem}_ats_report.md", mime="text/markdown",
                       icon=":material/download:", type="primary", width="stretch")
    d2.download_button("JSON data", build_json_report(result),
                       file_name=f"{stem}_ats_report.json", mime="application/json",
                       icon=":material/data_object:", width="stretch")
    with st.expander("Preview report"):
        st.markdown(build_markdown_report(result))


# --------------------------------------------------------------------------- #
# Navigation
# --------------------------------------------------------------------------- #
home_page = st.Page(home, title="Home", icon=":material/upload_file:", default=True)
analysis_page = st.Page(analysis, title="Analysis", icon=":material/analytics:", url_path="analysis")
recommendations_page = st.Page(recommendations, title="Recommendations",
                               icon=":material/task_alt:", url_path="recommendations")

navigation = st.navigation([home_page, analysis_page, recommendations_page])
render_sidebar()
navigation.run()
