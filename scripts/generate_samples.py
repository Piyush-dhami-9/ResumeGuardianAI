"""Generate sample resumes and job descriptions in every supported format.

Usage::

    python scripts/generate_samples.py

Outputs (under ``data/``):

* ``resumes/resume_data_scientist.txt`` – plain text
* ``resumes/resume_web_developer.docx`` – Word document (paragraphs + table)
* ``resumes/resume_ml_engineer.pdf`` – digital PDF with a text layer
* ``resumes/resume_fresher.png`` – "scanned" image for OCR
* ``jobs/job_data_scientist.txt`` / ``job_full_stack.docx`` / ``job_ml_engineer.pdf``
"""

from __future__ import annotations

import sys
import textwrap
from pathlib import Path

from docx import Document
from docx.shared import Pt
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sample_content import JOBS, RESUMES  # noqa: E402

RESUME_DIR = ROOT / "data" / "resumes"
JOB_DIR = ROOT / "data" / "jobs"


def write_txt(text: str, path: Path) -> None:
    """Write ``text`` as UTF-8 plain text."""
    path.write_text(text, encoding="utf-8")


def write_docx(text: str, path: Path) -> None:
    """Write ``text`` as a .docx; ALL-CAPS/short lines become headings.

    The contact line is placed in a table to exercise the DOCX table reader.
    """
    document = Document()
    style = document.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)
    lines = text.splitlines()
    document.add_heading(lines[0], level=0)
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = lines[1]
    table.rows[0].cells[1].text = lines[2] if len(lines) > 2 else ""
    for line in lines[3:]:
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("- "):
            document.add_paragraph(stripped[2:], style="List Bullet")
        elif len(stripped.split()) <= 4 and not stripped.endswith("."):
            document.add_heading(stripped.rstrip(":"), level=2)
        else:
            document.add_paragraph(stripped)
    document.save(path)


def _pdf_escape(text: str) -> str:
    """Escape characters that are special inside PDF string literals."""
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def write_pdf(text: str, path: Path, font_size: int = 10, leading: int = 14) -> None:
    """Write a minimal, standards-compliant multi-page PDF with a real text layer.

    Implemented without third-party PDF writers so the sample generator only
    needs the project's own dependencies.
    """
    width, height, margin = 612, 792, 54
    lines: list[str] = []
    for raw in text.splitlines():
        lines.extend(textwrap.wrap(raw, 95) or [""])
    per_page = (height - 2 * margin) // leading
    pages = [lines[i:i + per_page] for i in range(0, len(lines), per_page)] or [[]]

    objects: list[bytes] = []
    font_id = 3
    page_ids = [4 + 2 * i for i in range(len(pages))]
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    for index, page_lines in enumerate(pages):
        content_id = page_ids[index] + 1
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {content_id} 0 R >>".encode())
        ops = [f"BT /F1 {font_size} Tf {leading} TL {margin} {height - margin} Td"]
        ops += [f"({_pdf_escape(line)}) Tj T*" for line in page_lines]
        ops.append("ET")
        stream = "\n".join(ops).encode("cp1252", errors="replace")
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")

    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(output)
    output += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    output += b"".join(f"{off:010d} 00000 n \n".encode() for off in offsets)
    output += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(output))


def write_png(text: str, path: Path, font_size: int = 30) -> None:
    """Render ``text`` onto a white page image to simulate a scanned resume."""
    try:
        font = ImageFont.load_default(size=font_size)
    except TypeError:  # Pillow < 10.1 has no sized default font
        font = ImageFont.load_default()
    lines = [wrapped for raw in text.splitlines() for wrapped in (textwrap.wrap(raw, 70) or [""])]
    line_height = int(font_size * 1.5)
    image = Image.new("RGB", (1700, 120 + line_height * len(lines)), "white")
    draw = ImageDraw.Draw(image)
    for i, line in enumerate(lines):
        draw.text((80, 60 + i * line_height), line, fill="black", font=font)
    image.save(path)


def main() -> None:
    """Generate every sample file."""
    RESUME_DIR.mkdir(parents=True, exist_ok=True)
    JOB_DIR.mkdir(parents=True, exist_ok=True)
    outputs = [
        (write_txt, RESUMES["resume_data_scientist"], RESUME_DIR / "resume_data_scientist.txt"),
        (write_docx, RESUMES["resume_web_developer"], RESUME_DIR / "resume_web_developer.docx"),
        (write_pdf, RESUMES["resume_ml_engineer"], RESUME_DIR / "resume_ml_engineer.pdf"),
        (write_png, RESUMES["resume_fresher"], RESUME_DIR / "resume_fresher.png"),
        (write_txt, JOBS["job_data_scientist"], JOB_DIR / "job_data_scientist.txt"),
        (write_docx, JOBS["job_full_stack"], JOB_DIR / "job_full_stack.docx"),
        (write_pdf, JOBS["job_ml_engineer"], JOB_DIR / "job_ml_engineer.pdf"),
    ]
    for writer, text, path in outputs:
        writer(text, path)
        print(f"wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
