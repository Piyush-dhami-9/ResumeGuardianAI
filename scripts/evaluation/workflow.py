"""Blinded annotation workflow for schema 2.0 datasets.

Annotators never work inside the dataset. The dataset steward exports a
*packet* for one person; it holds only the document texts and blank templates,
never another person's labels and never ResumeGuardian's output. The completed
packet is imported back, which validates it, refuses to overwrite submitted
work, and records the file hash in the audit trail.

Adjudicators get a separate *adjudication template* that shows every
annotator's values side by side; it is generated only for people registered
with the ``adjudicator`` role.
"""

from __future__ import annotations

import hashlib
import json
import random
import shutil
from datetime import date
from pathlib import Path
from typing import Any

from scripts.evaluation import audit
from scripts.evaluation.dataset import (
    KINDS,
    Dataset,
    extract_text,
    is_git_ignored,
    schema_validators,
    text_sha256,
)
from scripts.evaluation.records import (
    DURATION_FROM,
    disputed_fields,
    document_views,
    file_sha256,
    guidelines_at_least,
    rating_sha256,
)

PACKET_FILE = "packet.json"
README = """ResumeGuardian AI annotation packet ({kind}) for {person}

* Follow eval/guidelines.md, version {version}. Annotate what the documents say.
* Do not run ResumeGuardian on these documents and do not look at its output.
* Do not discuss items with other annotators until your packet is imported.
* Spans index into the .txt files in this packet ([start, end) character offsets).
* When an item is finished, set its status to "submitted" (ratings: the file status).
  Submitted work is immutable once imported.
* Do not add names, contact details or other personal information to notes or rationales.
* If a template has a duration_minutes field, record the whole minutes you spent on that item.
"""


class WorkflowError(RuntimeError):
    """The requested workflow step would break the dataset's rules."""


def _require_v2(dataset: Dataset) -> None:
    if dataset.schema_version != "2.0":
        raise WorkflowError("annotation packets need a schema 2.0 dataset (see eval/README.md, Migration)")


def _roles(dataset: Dataset, person: str) -> set[str]:
    for entry in dataset.manifest["people"]:
        if entry["id"] == person:
            return set(entry["roles"])
    raise WorkflowError(f"'{person}' is not registered in manifest.json people")


def _check_output(dataset: Dataset, out: Path) -> None:
    if out.exists() and any(out.iterdir()):
        raise WorkflowError(f"{out} already exists and is not empty")
    if not dataset.is_illustrative and is_git_ignored(out) is False:
        raise WorkflowError(f"{out} is inside the repository but not git-ignored")


def _today() -> str:
    return date.today().isoformat()


def _timed(dataset: Dataset) -> bool:
    """Guidelines 2.1+ record the minutes each person spends on each item (D16)."""
    return guidelines_at_least(dataset.manifest["guidelines_version"], DURATION_FROM)


def _blank_document_record(dataset: Dataset, folder: str, item_id: str, person: str, text: str) -> dict[str, Any]:
    record: dict[str, Any] = {
        "schema_version": "2.0", "id": item_id, "document": dataset.documents[(folder, item_id)],
        "text_sha256": text_sha256(text),
        "record": {"kind": "individual", "annotator": person, "status": "draft",
                   "guidelines_version": dataset.manifest["guidelines_version"], "annotated_on": _today()},
        "skills": [],
    }
    if _timed(dataset):
        record["record"]["duration_minutes"] = None  # minutes spent on this item (D16)
    if folder == "resumes":
        record.update(education=[], roles=[], experience_months=None, stated_years=None)
    else:
        record.update(education_requirement={"required_levels": [], "preferred_levels": [],
                                             "no_degree_required": False, "fields": [],
                                             "related_field_accepted": False,
                                             "equivalent_experience_accepted": False},
                      min_years=None, min_years_preferred=None)
    return record


def export_task(dataset: Dataset, kind: str, person: str, item_ids: list[str], out: Path) -> list[Path]:
    """Write a blinded packet for ``person`` and return the files written.

    ``kind`` is ``resumes``, ``jobs`` or ``pairs`` (pair ids are ``resume_id|job_id``).
    """
    _require_v2(dataset)
    roles = _roles(dataset, person)
    _check_output(dataset, out)
    written: list[Path] = []
    out.mkdir(parents=True, exist_ok=True)
    items: list[dict[str, Any]] = []
    if kind in KINDS:
        role = KINDS[kind][2]
        if role not in roles:
            raise WorkflowError(f"'{person}' does not have the role '{role}'")
        for item_id in item_ids:
            key = (kind, item_id)
            if key not in dataset.documents:
                raise WorkflowError(f"unknown {kind[:-1]} '{item_id}'")
            existing = dataset.root / "annotations" / person / kind / f"{item_id}.json"
            if existing.is_file() and json.loads(existing.read_text())["record"]["status"] != "draft":
                raise WorkflowError(f"'{person}' already submitted {kind}/{item_id}; submitted records are immutable")
            text = dataset.texts.get(key) or extract_text(dataset.root, kind, dataset.documents[key])
            (out / f"{item_id}.txt").write_text(text, encoding="utf-8")
            template = out / f"{item_id}.json"
            template.write_text(json.dumps(_blank_document_record(dataset, kind, item_id, person, text),
                                           indent=2) + "\n", encoding="utf-8")
            written += [out / f"{item_id}.txt", template]
            items.append({"id": item_id, "text_sha256": text_sha256(text)})
    elif kind == "pairs":
        if "pair_rater" not in roles:
            raise WorkflowError(f"'{person}' does not have the role 'pair_rater'")
        design = {(p["resume_id"], p["job_id"]) for p in dataset.pairs}
        keys = [tuple(i.split("|", 1)) for i in item_ids]
        unknown = [k for k in keys if k not in design]
        if unknown:
            raise WorkflowError(f"pairs not in the design: {unknown}")
        existing_ratings = dataset.root / "ratings" / f"{person}.json"
        if existing_ratings.is_file():
            done = {(r["resume_id"], r["job_id"]) for r in json.loads(existing_ratings.read_text())["ratings"]}
            if overlap := sorted(set(keys) & done):
                raise WorkflowError(f"'{person}' already rated {overlap}")
        # A per-rater order, so raters do not share an order effect.
        order = random.Random(int(hashlib.sha256(person.encode()).hexdigest(), 16)).sample(keys, len(keys))
        for folder, item_id in sorted({("resumes", k[0]) for k in order} | {("jobs", k[1]) for k in order}):
            target = out / folder / f"{item_id}.txt"
            target.parent.mkdir(exist_ok=True)
            text = dataset.texts.get((folder, item_id)) or extract_text(
                dataset.root, folder, dataset.documents[(folder, item_id)])
            target.write_text(text, encoding="utf-8")
            written.append(target)
        template = out / "ratings.json"
        template.write_text(json.dumps({
            "schema_version": "2.0", "rater": person, "status": "draft",
            "guidelines_version": dataset.manifest["guidelines_version"], "rated_on": _today(),
            "blind_confirmed": False,
            "ratings": [{"resume_id": r, "job_id": j, "overall": None, "skill_alignment": None,
                         "education_alignment": None, "experience_alignment": None, "confidence": None,
                         "rationale": "", "evidence": [],
                         **({"duration_minutes": None} if _timed(dataset) else {})} for r, j in order],
        }, indent=2) + "\n", encoding="utf-8")
        written.append(template)
        items = [{"id": f"{r}|{j}"} for r, j in order]
    else:
        raise WorkflowError(f"unknown kind '{kind}' (resumes, jobs or pairs)")
    (out / "README.txt").write_text(README.format(kind=kind, person=person,
                                                  version=dataset.manifest["guidelines_version"]))
    (out / PACKET_FILE).write_text(json.dumps({"dataset": dataset.manifest["name"], "kind": kind,
                                               "person": person, "created_on": _today(),
                                               "guidelines_version": dataset.manifest["guidelines_version"],
                                               "items": items}, indent=2) + "\n")
    written += [out / "README.txt", out / PACKET_FILE]
    audit.append(dataset.root / audit.AUDIT_FILE, "export_packet", kind=kind, person=person,
                 items=[i["id"] for i in items])
    return written


def import_task(dataset: Dataset, packet: Path) -> list[Path]:
    """Validate a completed packet and copy it into the dataset. Returns the files written."""
    _require_v2(dataset)
    info = json.loads((packet / PACKET_FILE).read_text())
    if info["dataset"] != dataset.manifest["name"]:
        raise WorkflowError(f"packet belongs to dataset '{info['dataset']}'")
    kind, person = info["kind"], info["person"]
    validators = schema_validators()
    written: list[Path] = []
    if kind in KINDS:
        for item in info["items"]:
            source = packet / f"{item['id']}.json"
            data = json.loads(source.read_text())
            problems = [e.message for e in validators[KINDS[kind][1]].iter_errors(data)]
            if problems:
                raise WorkflowError(f"{source.name}: {problems[0]}")
            record = data["record"]
            if record["kind"] != "individual" or record["annotator"] != person:
                raise WorkflowError(f"{source.name}: must be an individual record by '{person}'")
            if data["id"] != item["id"] or data["text_sha256"] != item["text_sha256"]:
                raise WorkflowError(f"{source.name}: id or text hash differs from the exported packet")
            if (record["status"] == "submitted" and guidelines_at_least(record["guidelines_version"], DURATION_FROM)
                    and not record.get("duration_minutes")):
                raise WorkflowError(f"{source.name}: record.duration_minutes is required (guidelines 2.1, D16)")
            target = dataset.root / "annotations" / person / kind / f"{item['id']}.json"
            if target.is_file() and json.loads(target.read_text())["record"]["status"] != "draft":
                raise WorkflowError(f"{target.relative_to(dataset.root)} is already submitted (immutable)")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            audit.append(dataset.root / audit.AUDIT_FILE, "import_annotation", person=person,
                         file=target.relative_to(dataset.root).as_posix(), sha256=file_sha256(target),
                         status=record["status"])
            written.append(target)
    elif kind == "pairs":
        data = json.loads((packet / "ratings.json").read_text())
        problems = [e.message for e in validators["ratings-v2"].iter_errors(data)]
        if problems:
            raise WorkflowError(f"ratings.json: {problems[0]}")
        if data["rater"] != person or data["status"] != "submitted":
            raise WorkflowError(f"ratings.json: must be submitted ratings by '{person}'")
        if guidelines_at_least(data["guidelines_version"], DURATION_FROM):
            untimed = [f"{r['resume_id']}|{r['job_id']}" for r in data["ratings"] if not r.get("duration_minutes")]
            if untimed:
                raise WorkflowError(f"ratings.json: duration_minutes is required (guidelines 2.1, D16): {untimed}")
        expected = {i["id"] for i in info["items"]}
        if {f"{r['resume_id']}|{r['job_id']}" for r in data["ratings"]} != expected:
            raise WorkflowError("ratings.json: rated pairs differ from the exported packet")
        target = dataset.root / "ratings" / f"{person}.json"
        merged = json.loads(target.read_text()) if target.is_file() else {**data, "ratings": []}
        done = {(r["resume_id"], r["job_id"]) for r in merged["ratings"]}
        if overlap := sorted(done & {(r["resume_id"], r["job_id"]) for r in data["ratings"]}):
            raise WorkflowError(f"already rated (immutable): {overlap}")
        merged["ratings"] += data["ratings"]
        merged.update(status="submitted", rated_on=data["rated_on"], blind_confirmed=True,
                      guidelines_version=data["guidelines_version"])
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
        audit.append(dataset.root / audit.AUDIT_FILE, "import_ratings", person=person,
                     file=target.relative_to(dataset.root).as_posix(),
                     ratings={f"{r['resume_id']}|{r['job_id']}": rating_sha256(person, r) for r in data["ratings"]})
        written.append(target)
    else:
        raise WorkflowError(f"unknown packet kind '{kind}'")
    return written


# --------------------------------------------------------------------------- #
# Adjudication templates (adjudicators only)
# --------------------------------------------------------------------------- #
def adjudication_template(dataset: Dataset, kind: str, item_id: str, adjudicator: str) -> dict[str, Any]:
    """A draft adjudicated record listing every disagreement between submitted records."""
    _require_v2(dataset)
    if "adjudicator" not in _roles(dataset, adjudicator):
        raise WorkflowError(f"'{adjudicator}' does not have the role 'adjudicator'")
    individual = dataset.individual.get((kind, item_id), {})
    if len(individual) < 2:
        raise WorkflowError(f"{kind}/{item_id} has {len(individual)} submitted record(s); adjudication needs 2")
    views = {person: document_views(kind, record) for person, record in individual.items()}
    decisions = [{"field": name, "values": {person: view.get(name) for person, view in views.items()},
                  "resolution": None, "rationale": ""} for name in disputed_fields(views)]
    base = next(iter(individual.values()))
    template = {k: v for k, v in base.items() if k not in ("_sha256", "record")}
    template["record"] = {
        "kind": "adjudicated", "adjudicator": adjudicator, "status": "adjudicated",
        "guidelines_version": dataset.manifest["guidelines_version"], "adjudicated_on": _today(),
        "sources": [{"annotator": p, "sha256": r["_sha256"]} for p, r in sorted(individual.items())],
        "decisions": decisions,
        "notes": "TEMPLATE: labels are copied from the first annotator; resolve every decision and edit the "
                 "labels to match before saving under adjudicated/.",
    }
    return template


def pair_adjudication_template(dataset: Dataset, adjudicator: str) -> list[dict[str, Any]]:
    """Draft outcomes for every pair with ≥2 submitted ratings and no outcome yet."""
    _require_v2(dataset)
    if "adjudicator" not in _roles(dataset, adjudicator):
        raise WorkflowError(f"'{adjudicator}' does not have the role 'adjudicator'")
    ratings: dict[tuple[str, str], dict[str, dict[str, Any]]] = {}
    for path in sorted((dataset.root / "ratings").glob("*.json")):
        data = json.loads(path.read_text())
        if data.get("status") == "submitted":
            for rating in data["ratings"]:
                ratings.setdefault((rating["resume_id"], rating["job_id"]), {})[data["rater"]] = rating
    drafts = []
    for pair in dataset.pairs:
        key = (pair["resume_id"], pair["job_id"])
        rated = ratings.get(key, {})
        if pair["adjudicated"] is not None or len(rated) < 2:
            continue
        scores = [r["overall"] for r in rated.values()]
        spread = max(scores) - min(scores)
        method = "unanimous" if spread == 0 else "adjudicator_choice" if spread == 1 else "discussion"
        drafts.append({
            "resume_id": key[0], "job_id": key[1], "status": "adjudicated",
            "overall": scores[0] if spread == 0 else None,
            "skill_alignment": None, "education_alignment": None, "experience_alignment": None,
            "method": method, "rationale": "", "adjudicator": adjudicator, "adjudicated_on": _today(),
            "guidelines_version": dataset.manifest["guidelines_version"],
            "sources": [{"rater": rater, "sha256": rating_sha256(rater, r)} for rater, r in sorted(rated.items())],
            "_ratings_for_adjudicator": {rater: r for rater, r in sorted(rated.items())},
        })
    return drafts


# --------------------------------------------------------------------------- #
# Recording disagreements before adjudication (D19)
# --------------------------------------------------------------------------- #
DISAGREEMENTS = "record_disagreements"
PAIR_DISAGREEMENTS = "record_pair_disagreements"


def record_disagreements(dataset: Dataset, kind: str, item_id: str, template: dict[str, Any]) -> dict[str, Any] | None:
    """Log the disagreement list of a document in ``audit.jsonl`` before it is adjudicated.

    The entry names the source records (by hash) and the disputed fields, and holds the
    SHA-256 of the full list with each annotator's values, so the adjudicated record can
    later be checked against what was disputed. Illustrative examples are not logged.
    """
    if dataset.is_illustrative:
        return None
    decisions = template["record"]["decisions"]
    return audit.append(dataset.root / audit.AUDIT_FILE, DISAGREEMENTS, kind=kind, id=item_id,
                        adjudicator=template["record"]["adjudicator"], sources=template["record"]["sources"],
                        fields=[d["field"] for d in decisions],
                        disagreements_sha256=hashlib.sha256(json.dumps(
                            [[d["field"], d["values"]] for d in decisions], sort_keys=True).encode()).hexdigest())


def record_pair_disagreements(dataset: Dataset, drafts: list[dict[str, Any]], adjudicator: str) -> dict[str, Any] | None:
    """Log every pair's ratings (rater -> overall score) before the pairs are adjudicated."""
    if dataset.is_illustrative or not drafts:
        return None
    return audit.append(dataset.root / audit.AUDIT_FILE, PAIR_DISAGREEMENTS, adjudicator=adjudicator,
                        pairs={f"{d['resume_id']}|{d['job_id']}": {
                            s["rater"]: d["_ratings_for_adjudicator"][s["rater"]]["overall"] for s in d["sources"]}
                            for d in drafts})
