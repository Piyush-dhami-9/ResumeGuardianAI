"""Text snapshots with REAL OCR: a scanned PNG and an image-only PDF through the installed Tesseract.

Skipped when Tesseract is unavailable. Every document is generated here from
fictional lines; the annotation records are test fixtures, not ground truth.
The OCR implementation is only called, never changed.
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from typing import Any

import pytesseract
import pytest
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import evaluate as cli  # noqa: E402
from scripts.evaluation import snapshots  # noqa: E402
from scripts.evaluation import dataset as ds  # noqa: E402
from scripts.evaluation.harness import evaluate  # noqa: E402
from scripts.evaluation.records import file_sha256  # noqa: E402
from src.parser.image_reader import is_tesseract_available  # noqa: E402

pytestmark = pytest.mark.skipif(not is_tesseract_available(), reason="Tesseract not installed")

LINES = ["Candidate A (fictional) - Data Engineer", "Skills: Python, Docker, Kubernetes, SQL",
         "Built data pipelines on AWS"]
SKILLS = ("Python", "Docker", "Kubernetes", "SQL", "AWS")
DAY = "2026-11-07"


def page(extra: tuple[str, ...] = ()) -> Image.Image:
    """A clean 'scan': 64 px text, as in tests/test_ocr_real.py."""
    image = Image.new("RGB", (1700, 2200), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=64)
    for row, line in enumerate([*LINES, *extra]):
        draw.text((100, 150 + row * 115), line, fill="black", font=font)
    return image


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n")


def meta(item_id: str, kind: str, document: str) -> dict[str, Any]:
    return {"schema_version": "2.0", "id": item_id, "kind": kind, "document": document, "provenance": "synthetic",
            "author_role": "non_developer", "anonymisation": {"status": "not_applicable"},
            "contains_personal_data": False, "group_id": f"g_{item_id}", "reference_date": DAY,
            "metadata": {"ocr_quality": "clean"} if kind == "resume" else {}}


def resume_record(item_id: str, document: str, text: str) -> dict[str, Any]:
    skills = []
    for name in SKILLS:
        start = text.find(name)
        if start >= 0:
            skills.append({"skill": name, "surface": name, "span": [start, start + len(name)],
                           "section": "skills", "context": "used"})
    return {"schema_version": "2.0", "id": item_id, "document": document, "text_sha256": ds.text_sha256(text),
            "record": {"kind": "individual", "annotator": "ann01", "status": "submitted",
                       "guidelines_version": "2.0", "annotated_on": DAY},
            "skills": skills, "education": [], "roles": [], "experience_months": None, "stated_years": None}


@pytest.fixture()
def ocr_dataset(tmp_path: Path) -> Path:
    root = tmp_path / "ocr"
    (root / "resumes").mkdir(parents=True)
    (root / "jobs").mkdir()
    page().save(root / "resumes" / "scan_png.png")
    buffer = io.BytesIO()
    page(("Scanned PDF copy, page 1 of 1",)).save(buffer, "PDF", resolution=200.0)
    (root / "resumes" / "scan_pdf.pdf").write_bytes(buffer.getvalue())
    (root / "jobs" / "job1.txt").write_text("Data Engineer (fictional)\nRequired: Python, SQL and Kubernetes.\n")
    write_json(root / "resumes" / "scan_png.meta.json", meta("scan_png", "resume", "scan_png.png"))
    write_json(root / "resumes" / "scan_pdf.meta.json", meta("scan_pdf", "resume", "scan_pdf.pdf"))
    write_json(root / "jobs" / "job1.meta.json", meta("job1", "job", "job1.txt"))
    write_json(root / "manifest.json", {
        "schema_version": "2.0", "name": "ocr-snapshot-test", "version": "1.0", "provenance": "synthetic",
        "contains_personal_data": False, "guidelines_version": "2.0",
        "people": [{"id": "ann01", "roles": ["resume_annotator", "job_annotator"]}, {"id": "own01", "roles": ["test_authorizer"]}],
        "requirements": {"resume_annotators": 1, "job_annotators": 1, "pair_raters": 1},
        "splits": {"dev": {"resumes": ["scan_pdf", "scan_png"], "jobs": ["job1"]},
                   "test": {"resumes": [], "jobs": [], "frozen": False, "sha256": None}}})
    write_json(root / "pairs.json", [])
    return root


def test_real_ocr_snapshots(ocr_dataset: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = ocr_dataset
    assert cli.main(["snapshot-text", str(root)]) == 0
    version = str(pytesseract.get_tesseract_version())
    for item_id, document in (("scan_png", "scan_png.png"), ("scan_pdf", "scan_pdf.pdf")):
        snapshot = json.loads(snapshots.snapshot_path(root, "resumes", item_id).read_text())
        text = snapshot["text"]
        # stored text, hashes and metadata
        assert snapshot["text_sha256"] == ds.text_sha256(text) and snapshot["length"] == len(text)
        assert snapshot["document_sha256"] == file_sha256(root / "resumes" / document)
        assert snapshot["extractor"]["tesseract"] == version
        assert snapshot["extractor"]["packages"]["pytesseract"] and snapshot["extractor"]["packages"]["pdfplumber"]
        assert snapshot["extractor"]["extractor_code_sha256"] == snapshots.extractor_code_sha256()
        assert {s for s in SKILLS if s in text} >= {"Python", "Docker", "Kubernetes"}, text
        # real OCR is repeatable in this environment: a fresh extraction equals the snapshot
        assert ds.extract_text(root, "resumes", document) == text
        with capsys.disabled():
            print(f"\n[{item_id}] tesseract {version}, {len(text)} chars, text_sha256 {snapshot['text_sha256'][:16]}, "
                  f"skills found: {[s for s in SKILLS if s in text]}")
    job = json.loads(snapshots.snapshot_path(root, "jobs", "job1").read_text())
    assert job["extractor"]["tesseract"] == "not used"

    # annotate against the snapshot text, then validate and evaluate
    for item_id, document in (("scan_png", "scan_png.png"), ("scan_pdf", "scan_pdf.pdf")):
        text = json.loads(snapshots.snapshot_path(root, "resumes", item_id).read_text())["text"]
        write_json(root / "annotations" / "ann01" / "resumes" / f"{item_id}.json", resume_record(item_id, document, text))
    job_text = job["text"]
    start = job_text.find("Python")
    write_json(root / "annotations" / "ann01" / "jobs" / "job1.json", {
        "schema_version": "2.0", "id": "job1", "document": "job1.txt", "text_sha256": ds.text_sha256(job_text),
        "record": {"kind": "individual", "annotator": "ann01", "status": "submitted", "guidelines_version": "2.0",
                   "annotated_on": DAY},
        "skills": [{"skill": "Python", "surface": "Python", "span": [start, start + 6], "importance": "required"}],
        "education_requirement": {"required_levels": [], "preferred_levels": [], "no_degree_required": False,
                                  "fields": [], "related_field_accepted": False,
                                  "equivalent_experience_accepted": False},
        "min_years": None, "min_years_preferred": None})
    dataset, report = ds.load_dataset(root)
    assert report.ok, report.errors
    assert dataset is not None and dataset.snapshotted == set(dataset.documents) and not dataset.drift

    # Simulate a snapshot taken under an older Tesseract whose output differed
    # ("Kubernetes" misread). Annotations were made against that older text.
    path = snapshots.snapshot_path(root, "resumes", "scan_png")
    old = json.loads(path.read_text())
    old_text = old["text"].replace("Kubernetes", "Kubernetcs")
    old.update(text=old_text, text_sha256=ds.text_sha256(old_text), length=len(old_text))
    old["extractor"]["tesseract"] = "4.1.1"
    write_json(path, old)
    record = root / "annotations" / "ann01" / "resumes" / "scan_png.json"
    write_json(record, resume_record("scan_png", "scan_png.png", old_text))

    errors = ds.load_dataset(root)[1].errors
    drift = [e for e in errors if "extraction drift" in e]
    assert len(drift) == 1 and "scan_png.png" in drift[0] and f"tesseract 4.1.1 -> {version}" in drift[0]
    with capsys.disabled():
        print(f"\n[drift] {drift[0]}")

    dataset, report = ds.load_dataset(root, text_source="snapshot")
    assert report.ok, report.errors
    assert dataset is not None and dataset.texts[("resumes", "scan_png")] == old_text  # pinned input used
    result = evaluate(dataset, "dev")
    assert result["meta"]["text"]["extraction_drift"] == ["resumes/scan_png"]
    assert result["meta"]["text"]["from_snapshot"] == 3
    # The pinned (older) text has no "Kubernetes", so the extractor must not report it. Had the
    # live OCR text been used, Kubernetes would appear as a false positive for scan_png.
    png_errors = [e for e in result["errors"]["resume_skills"] if e["id"] == "scan_png"]
    assert all("Kubernetes" not in e["false_positives"] for e in png_errors)
    with capsys.disabled():
        print(f"\n[snapshot evaluation] text={result['meta']['text']}, skill F1={result['resume_skills']['f1']}")
