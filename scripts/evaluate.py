"""Evaluation command-line tool.

Usage::

    python scripts/evaluate.py validate eval/data/my_dataset
    python scripts/evaluate.py run eval/data/my_dataset --split dev
    python scripts/evaluate.py freeze-test eval/data/my_dataset
    python scripts/evaluate.py run eval/data/my_dataset --split test --use-test-split --purpose "5.3 baseline" --authorized-by own01
    python scripts/evaluate.py authorize-test-run eval/data/my_dataset --by own01 --reason "..."
    python scripts/evaluate.py reset-test-freeze eval/data/my_dataset --by adj01 --reason "..." --confirm-checksum <sha>
    python scripts/evaluate.py text eval/data/my_dataset resumes/r001.pdf --find "Kubernetes"
    python scripts/evaluate.py export-task eval/data/my_dataset resumes ann01 r001 r002 --out <dir>
    python scripts/evaluate.py import-task eval/data/my_dataset <dir>
    python scripts/evaluate.py adjudication-template eval/data/my_dataset resumes r001 adj01 --out <file>
    python scripts/evaluate.py pair-adjudication-template eval/data/my_dataset adj01 --out <file>
    python scripts/evaluate.py snapshot-text eval/data/my_dataset
    python scripts/evaluate.py assign-splits eval/data/my_dataset --seed 20261107 --test-fraction 0.4 --write
    python scripts/evaluate.py agreement eval/data/my_dataset --split dev
    python scripts/evaluate.py audit-anchor eval/data/my_dataset --out <file outside the dataset>
    python scripts/evaluate.py audit-key --out ~/.resumeguardian/audit.key

Reports are written to ``eval/reports/`` (git-ignored) unless ``--out`` is given.
Each run is appended to ``runs.jsonl`` in the output folder; existing reports
are never overwritten.
"""

from __future__ import annotations

import argparse
import json
import secrets
import sys
from datetime import date
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.evaluation import agreement, audit, heldout, snapshots, splitting  # noqa: E402
from scripts.evaluation.dataset import (  # noqa: E402
    TEXT_SOURCES,
    dataset_checksum,
    extract_text,
    is_git_ignored,
    load_dataset,
    test_split_checksum,
    text_sha256,
)
from scripts.evaluation.harness import EvaluationRefused, evaluate, evidence_level, git_dirty  # noqa: E402
from scripts.evaluation.report import render_markdown  # noqa: E402
from scripts.evaluation.workflow import (  # noqa: E402
    WorkflowError,
    adjudication_template,
    export_task,
    import_task,
    pair_adjudication_template,
    record_disagreements,
    record_pair_disagreements,
)

#: Minimum length of the written reason for resetting a frozen test split.
MIN_RESET_REASON = 20


def _print_report(report: object) -> None:
    for error in getattr(report, "errors", []):
        print(f"ERROR   {error}")
    for warning in getattr(report, "warnings", []):
        print(f"WARNING {warning}")


def _load(args: argparse.Namespace):  # type: ignore[no-untyped-def]
    return load_dataset(args.dataset, text_source=getattr(args, "text_source", "live"),
                        anchors=tuple(Path(a) for a in getattr(args, "anchor", None) or ()),
                        run_logs=tuple(Path(r) for r in getattr(args, "runs_log", None) or ()))


def cmd_validate(args: argparse.Namespace) -> int:
    """Validate a dataset; exit code 1 on errors."""
    dataset, report = _load(args)
    _print_report(report)
    if report.ok and dataset is not None:
        print(f"OK (schema {dataset.schema_version}): {len(dataset.documents)} documents, "
              f"{len(dataset.pairs)} pairs")
    return 0 if report.ok else 1


def _exclusive_write(path: Path, content: str) -> Path:
    """Write ``content`` to ``path`` or, if it exists, to ``path`` with a -2, -3... suffix."""
    candidate, n = path, 1
    while True:
        try:
            with candidate.open("x", encoding="utf-8") as handle:
                handle.write(content)
            return candidate
        except FileExistsError:
            n += 1
            candidate = path.with_name(f"{path.stem}-{n}{path.suffix}")


def cmd_run(args: argparse.Namespace) -> int:
    """Validate, evaluate one split, write JSON + Markdown reports and log the run.

    The run is logged in the reports folder's ``runs.jsonl`` together with the
    dataset audit-log head, and (for non-illustrative datasets) in the dataset's
    ``audit.jsonl`` together with the ``runs.jsonl`` entry. Each log anchors the
    other, so truncating either one is detected by ``validate``.
    """
    dataset, report = _load(args)
    _print_report(report)
    if not report.ok or dataset is None:
        return 1
    if args.split == "test" and args.use_test_split and not (args.purpose or "").strip():
        print("REFUSED: a held-out test run needs --purpose (the pre-registered reason for this run)")
        return 2
    out = Path(args.out or PROJECT_ROOT / "eval" / "reports" / dataset.manifest["name"]).resolve()
    if not dataset.is_illustrative and is_git_ignored(out / "report.json") is False:
        print(f"REFUSED: {out} is inside the repository but not git-ignored; reports may contain "
              "dataset details")
        return 2
    log_path = out / audit.RUN_LOG_FILE
    # The test-run policy (purpose, authorizer, budget) is applied and the run recorded in the
    # dataset log inside evaluate(), so the CLI and direct Python calls follow the same rules.
    try:
        result = evaluate(dataset, args.split, allow_test=args.use_test_split, purpose=args.purpose,
                          authorized_by=args.authorized_by, run_log=log_path)
    except EvaluationRefused as exc:
        print(f"REFUSED: {exc}")
        return 2
    held_out_run = result["meta"].pop("held_out_run", None)
    out.mkdir(parents=True, exist_ok=True)
    dataset_log = dataset.root / audit.AUDIT_FILE
    anchored = not dataset.is_illustrative
    authorization: dict[str, Any] = {k: held_out_run[k] for k in (
        "authorized_by", "run_in_freeze", "budget_for_freeze", "grants_for_freeze")} if held_out_run else {}
    run = {
        "kind": "held-out test" if args.split == "test" else "development",
        "purpose": args.purpose, "test_run_number": held_out_run["test_run_number"] if held_out_run else None,
        "code_dirty": git_dirty(),
        "dataset_checksum": dataset_checksum(dataset.root),
        "test_split_checksum": dataset.manifest["splits"]["test"].get("sha256"),
        "text_source": dataset.text_source,
        **authorization,
    }
    result["meta"]["run"] = run
    commit = (result["meta"]["commit"] or "nocommit")[:12]
    stem = f"{args.split}_{result['meta']['generated_at'][:19].replace(':', '')}_{commit}"
    json_path = _exclusive_write(out / f"{stem}.json", json.dumps(result, indent=2) + "\n")
    md_path = _exclusive_write(json_path.with_suffix(".md"), render_markdown(result))
    # The dataset log is written first and names the run; the run log then records the
    # dataset head that includes this run, so the newest entry of either log is anchored.
    # A held-out run was already written to the dataset log by evaluate().
    run_id = held_out_run["run_id"] if held_out_run else secrets.token_hex(8)
    if anchored and held_out_run is None:
        audit.append(dataset_log, audit.RUN, split=args.split, purpose=args.purpose,
                     test_run_number=run["test_run_number"], run_log=str(log_path), run_id=run_id,
                     run_seq=len(audit.read(log_path)), **authorization)
    audit.append(log_path, audit.RUN, dataset=dataset.manifest["name"],
                 dataset_version=dataset.manifest["version"], schema_version=dataset.schema_version,
                 split=args.split, commit=result["meta"]["commit"],
                 evidence_level=result["meta"]["evidence_level"], config=result["meta"]["config"],
                 reports=[json_path.name, md_path.name], run_id=run_id,
                 dataset_audit_head=audit.head(dataset_log) if anchored else None, **run)
    print(result["meta"]["banner"])
    if args.split == "test":
        print(f"HELD-OUT TEST RUN #{run['test_run_number']} for '{args.purpose}'"
              + (f" ({run['run_in_freeze']} of {run['budget_for_freeze']} for this freeze, authorized by "
                 f"{run['authorized_by']})" if run.get("budget_for_freeze") else ""))
    print(f"Wrote {json_path} and {md_path.name}; logged in {log_path.name}")
    return 0


def cmd_authorize_test_run(args: argparse.Namespace) -> int:
    """Grant extra held-out test runs for the current freeze (logged; shown in every report)."""
    dataset, report = load_dataset(args.dataset)
    _print_report(report)
    if not report.ok or dataset is None:
        return 1
    try:
        heldout.grant(dataset, args.by, args.reason or "", args.runs)
    except PermissionError as exc:
        print(f"REFUSED: {exc}")
        return 2
    current = heldout.budget(dataset)
    print(f"Granted {args.runs} more held-out test run(s); {current.used} of {current.allowed} used for this freeze")
    return 0


def cmd_freeze(args: argparse.Namespace) -> int:
    """Freeze the test split once. A frozen split is never re-frozen silently."""
    dataset, report = load_dataset(args.dataset)
    _print_report(report)
    if not report.ok or dataset is None:
        return 1
    test = dataset.manifest["splits"]["test"]
    if test.get("frozen"):
        print("REFUSED: the test split is already frozen and frozen splits are immutable. "
              "See eval/README.md ('Resetting a frozen test split') for the exceptional procedure.")
        return 2
    level, banner = evidence_level(dataset, "test")
    if level == "preliminary":
        print(f"REFUSED: only fully adjudicated test splits can be frozen. {banner}")
        return 2
    if dataset.schema_version == "2.0":
        resumes, jobs = dataset.split_ids("test")
        unpinned = [f"{f}/{i}" for f, ids in (("resumes", resumes), ("jobs", jobs)) for i in ids
                    if (f, i) not in dataset.snapshotted]
        if unpinned:
            print(f"REFUSED: snapshot the text of every test document first (snapshot-text): {unpinned}")
            return 2
    checksum = test_split_checksum(dataset)
    manifest_path = dataset.root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["splits"]["test"]["frozen"] = True
    manifest["splits"]["test"]["sha256"] = checksum
    audit.append(dataset.root / audit.AUDIT_FILE, audit.FREEZE, sha256=checksum,
                 resumes=len(test["resumes"]), jobs=len(test["jobs"]))
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Test split frozen: {checksum}")
    return 0


def cmd_reset_freeze(args: argparse.Namespace) -> int:
    """Exceptional, logged unfreeze (e.g. consent withdrawn, documented annotation error)."""
    dataset, report = load_dataset(args.dataset)
    _print_report(report)
    if dataset is None:
        return 1
    test = dataset.manifest["splits"]["test"]
    if not test.get("frozen"):
        print("REFUSED: the test split is not frozen")
        return 2
    if args.confirm_checksum != test.get("sha256"):
        print("REFUSED: --confirm-checksum must equal the current frozen checksum in manifest.json")
        return 2
    if len(args.reason.strip()) < MIN_RESET_REASON:
        print(f"REFUSED: --reason must explain the reset (at least {MIN_RESET_REASON} characters)")
        return 2
    manifest_path = dataset.root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    audit.append(dataset.root / audit.AUDIT_FILE, audit.RESET, previous_sha256=test["sha256"],
                 reason=args.reason.strip(), by=args.by)
    manifest["splits"]["test"]["frozen"] = False
    manifest["splits"]["test"]["sha256"] = None
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print("Test split unfrozen and the reset recorded in audit.jsonl. Re-freeze with freeze-test; every "
          "later report shows that a reset happened.")
    return 0


def cmd_text(args: argparse.Namespace) -> int:
    """Print a document's extracted text hash, and spans for --find strings."""
    folder, _, document = args.document.partition("/")
    text = extract_text(Path(args.dataset).resolve(), folder, document)
    print(f"text_sha256: {text_sha256(text)}  (length {len(text)})")
    for needle in args.find or []:
        start = 0
        while (index := text.find(needle, start)) != -1:
            print(f"  {needle!r}: span [{index}, {index + len(needle)}]")
            start = index + 1
    if args.show:
        print(text)
    return 0


def _workflow_dataset(path: str):  # type: ignore[no-untyped-def]
    dataset, report = load_dataset(path)
    if dataset is None:
        _print_report(report)
    return dataset


def cmd_export(args: argparse.Namespace) -> int:
    """Export a blinded annotation or rating packet."""
    dataset = _workflow_dataset(args.dataset)
    if dataset is None:
        return 1
    try:
        files = export_task(dataset, args.kind, args.person, args.ids, Path(args.out).resolve())
    except WorkflowError as exc:
        print(f"REFUSED: {exc}")
        return 2
    print(f"Packet for {args.person}: {len(files)} files in {args.out}")
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    """Import a completed packet."""
    dataset = _workflow_dataset(args.dataset)
    if dataset is None:
        return 1
    try:
        files = import_task(dataset, Path(args.packet).resolve())
    except WorkflowError as exc:
        print(f"REFUSED: {exc}")
        return 2
    print(f"Imported {len(files)} file(s); hashes recorded in audit.jsonl")
    return 0


def cmd_adjudication_template(args: argparse.Namespace) -> int:
    """Write a draft adjudicated record listing every disagreement."""
    dataset = _workflow_dataset(args.dataset)
    if dataset is None:
        return 1
    try:
        template = adjudication_template(dataset, args.kind, args.id, args.adjudicator)
    except WorkflowError as exc:
        print(f"REFUSED: {exc}")
        return 2
    out = _exclusive_write(Path(args.out), json.dumps(template, indent=2) + "\n")
    logged = record_disagreements(dataset, args.kind, args.id, template)
    print(f"{len(template['record']['decisions'])} disagreement(s) written to {out}"
          + ("; the list is recorded in audit.jsonl before adjudication" if logged else ""))
    return 0


def cmd_pair_template(args: argparse.Namespace) -> int:
    """Write draft pair outcomes plus a separate side-by-side view of the ratings."""
    dataset = _workflow_dataset(args.dataset)
    if dataset is None:
        return 1
    try:
        drafts = pair_adjudication_template(dataset, args.adjudicator)
    except WorkflowError as exc:
        print(f"REFUSED: {exc}")
        return 2
    record_pair_disagreements(dataset, drafts, args.adjudicator)
    views = [{"pair": [d["resume_id"], d["job_id"]], "ratings": d.pop("_ratings_for_adjudicator")} for d in drafts]
    out = _exclusive_write(Path(args.out), json.dumps(drafts, indent=2) + "\n")
    view = _exclusive_write(out.with_name(out.stem + ".ratings-view.json"), json.dumps(views, indent=2) + "\n")
    print(f"{len(drafts)} pair(s) to adjudicate: drafts in {out}, ratings side by side in {view.name}")
    return 0


def _reason_ok(args: argparse.Namespace) -> bool:
    if not args.by or len((args.reason or "").strip()) < MIN_RESET_REASON:
        print(f"REFUSED: --by and a --reason of at least {MIN_RESET_REASON} characters are required")
        return False
    return True


def cmd_snapshot(args: argparse.Namespace) -> int:
    """Snapshot the extracted text of documents (never silently overwritten)."""
    dataset, report = load_dataset(args.dataset)
    if dataset is None:
        _print_report(report)
        return 1
    if args.update and not _reason_ok(args):
        return 2
    wanted = set(args.ids or [])
    unknown = wanted - {f"{f}/{i}" for f, i in dataset.documents}
    if unknown:
        print(f"REFUSED: unknown documents {sorted(unknown)} (use folder/id, e.g. resumes/r001)")
        return 2
    test = dataset.manifest["splits"]["test"]
    written = failed = 0
    for (folder, item_id), document in sorted(dataset.documents.items()):
        if wanted and f"{folder}/{item_id}" not in wanted:
            continue
        path = snapshots.snapshot_path(dataset.root, folder, item_id)
        if path.exists() and not args.update:
            continue
        if test.get("frozen") and dataset.split_of(folder, item_id) == "test":
            print(f"REFUSED {folder}/{item_id}: in the frozen test split (reset-test-freeze first)")
            failed += 1
            continue
        try:
            text = extract_text(dataset.root, folder, document)
        except Exception as exc:  # noqa: BLE001 - reported per document
            print(f"FAILED  {folder}/{item_id}: {type(exc).__name__}")
            failed += 1
            continue
        previous = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        if previous and previous.get("text") == text and previous.get("document_sha256") == snapshots.file_sha256(
                dataset.root / folder / document):
            continue
        snapshot = snapshots.make_snapshot(dataset.root, folder, item_id, document, text, date.today().isoformat())
        audit.append(dataset.root / audit.AUDIT_FILE, "snapshot_text", folder=folder, id=item_id,
                     text_sha256=snapshot["text_sha256"], document_sha256=snapshot["document_sha256"],
                     extractor=snapshot["extractor"],
                     previous_text_sha256=previous.get("text_sha256") if previous else None,
                     **({"reason": args.reason.strip(), "by": args.by} if previous else {}))
        snapshots.write_snapshot(path, snapshot)
        written += 1
        print(f"{'UPDATED' if previous else 'WROTE  '} {folder}/{item_id}: {snapshot['text_sha256'][:16]}")
    print(f"{written} snapshot(s) written; {failed} refused or failed")
    return 0 if not failed else 1


def cmd_assign_splits(args: argparse.Namespace) -> int:
    """Seeded, group-aware split assignment (dry run unless --write)."""
    root = Path(args.dataset).resolve()
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != "2.0":
        print("REFUSED: seeded assignment needs schema 2.0 (group ids live in the document metadata)")
        return 2
    if manifest["splits"]["test"].get("frozen"):
        print("REFUSED: the test split is frozen; splits cannot be reassigned")
        return 2
    def keys(value: str | None) -> list[str]:
        return [k for k in (value or "").split(",") if k]
    shared = keys(args.stratify)
    stratify = {"resumes": keys(args.stratify_resumes) or shared, "jobs": keys(args.stratify_jobs) or shared}
    allowed = {"job_family", "seniority", "layout", "ocr_quality"}
    unknown = sorted(set(stratify["resumes"] + stratify["jobs"]) - allowed)
    if unknown:
        print(f"REFUSED: unknown stratification keys {unknown} (use {', '.join(sorted(allowed))})")
        return 2
    try:
        documents, pairs = splitting.read_inputs(root, stratify)
        result = splitting.assign_splits(documents, pairs, args.seed, args.test_fraction, stratify)
    except (ValueError, KeyError) as exc:
        print(f"REFUSED: {exc}")
        return 2
    for split in ("dev", "test"):
        print(f"{split}: {len(result.splits[split]['resumes'])} resumes, {len(result.splits[split]['jobs'])} jobs")
    for cell, target in result.targets.items():
        print(f"  {cell}: test target {target}, achieved {result.achieved[cell]}")
    for warning in result.warnings:
        print(f"WARNING {warning}")
    if not args.write:
        print("Dry run: nothing written (add --write)")
        return 0
    assigned = any(manifest["splits"][s][f] for s in ("dev", "test") for f in ("resumes", "jobs"))
    if assigned and not args.replace:
        print("REFUSED: splits are already assigned; --replace with --by and --reason re-assigns them (logged and "
              "reported, so that trying seeds until a split looks favourable is visible)")
        return 2
    if assigned and not _reason_ok(args):
        return 2
    for split in ("dev", "test"):
        manifest["splits"][split].update(result.splits[split])
    manifest["split_procedure"] = splitting.procedure_record(result, args.seed, args.test_fraction, stratify,
                                                             date.today().isoformat())
    audit.append(root / audit.AUDIT_FILE, "assign_splits", seed=args.seed, test_fraction=args.test_fraction,
                 stratify_resumes=stratify["resumes"], stratify_jobs=stratify["jobs"],
                 inputs_sha256=result.inputs_sha256,
                 assignment_sha256=result.assignment_sha256, replaced=assigned,
                 **({"reason": args.reason.strip(), "by": args.by} if assigned else {}))
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Splits written to manifest.json and recorded in audit.jsonl ({result.assignment_sha256[:16]})")
    return 0


def cmd_agreement(args: argparse.Namespace) -> int:
    """Inter-annotator agreement (individual records only; no application output)."""
    dataset, report = load_dataset(args.dataset)
    _print_report(report)
    if dataset is None or not report.ok:
        return 1
    result = agreement.compute(dataset, None if args.split == "all" else args.split)
    text = json.dumps(result, indent=2) + "\n"
    if args.out:
        path = _exclusive_write(Path(args.out), text)
        print(f"Wrote {path}")
    else:
        print(text, end="")
    return 0


def cmd_anchor(args: argparse.Namespace) -> int:
    """Export the head of the audit log (or a run log) to keep somewhere the log cannot reach."""
    root = Path(args.dataset).resolve()
    name = json.loads((root / "manifest.json").read_text(encoding="utf-8"))["name"]
    log = Path(args.log).resolve() if args.log else root / audit.AUDIT_FILE
    out = Path(args.out).resolve()
    if root in out.parents:
        print("REFUSED: an anchor inside the dataset folder protects nothing; write it elsewhere")
        return 2
    errors = audit.verify(log)
    if errors:
        print("REFUSED: " + "; ".join(errors))
        return 2
    try:
        anchor = audit.make_anchor(log, name)
    except audit.AuditError as exc:
        print(f"REFUSED: {exc}")
        return 2
    path = _exclusive_write(out, json.dumps(anchor, indent=2) + "\n")
    print(f"Anchor for {log.name} entry {anchor['seq']} written to {path}. Keep a copy off this machine; "
          f"check it with: validate {args.dataset} --anchor {path}")
    return 0


def cmd_audit_key(args: argparse.Namespace) -> int:
    """Create a MAC key for the audit logs (stored outside the repository)."""
    try:
        identifier = audit.create_key(Path(args.out).expanduser())
    except (audit.AuditError, FileExistsError) as exc:
        print(f"REFUSED: {exc}")
        return 2
    print(f"Key {identifier} written to {args.out} (mode 600). Set {audit.KEY_ENV}={args.out} for every command "
          "that writes or validates a dataset. Losing the key means MACs can no longer be checked.")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Entry point."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("validate", help="validate a dataset")
    p.add_argument("dataset")
    p.add_argument("--text-source", choices=TEXT_SOURCES, default="live",
                   help="live (default; drift from a snapshot is an error) or snapshot (pinned text)")
    p.add_argument("--anchor", action="append", help="audit anchor file the log must still extend (repeatable)")
    p.add_argument("--runs-log", action="append", help="extra runs.jsonl to cross-check (repeatable)")
    p.set_defaults(func=cmd_validate)
    p = sub.add_parser("run", help="evaluate one split")
    p.add_argument("dataset")
    p.add_argument("--split", choices=("dev", "test"), default="dev")
    p.add_argument("--use-test-split", action="store_true", help="required to evaluate the held-out test split")
    p.add_argument("--purpose", help="pre-registered reason for a held-out test run (required for test runs)")
    p.add_argument("--authorized-by", help="test_authorizer id approving a held-out test run (non-illustrative data)")
    p.add_argument("--out", help="output folder (default eval/reports/<dataset name>)")
    p.add_argument("--text-source", choices=TEXT_SOURCES, default="live",
                   help="snapshot evaluates on pinned text even if the extractor now differs (reported)")
    p.add_argument("--anchor", action="append", help="audit anchor file to check first (repeatable)")
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("freeze-test", help="freeze the test split (once; immutable)")
    p.add_argument("dataset")
    p.set_defaults(func=cmd_freeze)
    p = sub.add_parser("authorize-test-run", help="grant extra held-out test runs for the current freeze")
    p.add_argument("dataset")
    p.add_argument("--by", required=True, help="test_authorizer id")
    p.add_argument("--reason", required=True, help="why another held-out run is justified")
    p.add_argument("--runs", type=int, default=1)
    p.set_defaults(func=cmd_authorize_test_run)
    p = sub.add_parser("reset-test-freeze", help="exceptional, logged unfreeze of the test split")
    p.add_argument("dataset")
    p.add_argument("--by", required=True, help="pseudonymous id of the person resetting")
    p.add_argument("--reason", required=True, help="why (consent withdrawn, documented annotation error)")
    p.add_argument("--confirm-checksum", required=True, help="the current frozen checksum")
    p.set_defaults(func=cmd_reset_freeze)
    p = sub.add_parser("text", help="show text hash and spans for annotation")
    p.add_argument("dataset")
    p.add_argument("document", help="e.g. resumes/r001.pdf")
    p.add_argument("--find", action="append", help="surface string to locate (repeatable)")
    p.add_argument("--show", action="store_true", help="print the full extracted text")
    p.set_defaults(func=cmd_text)
    p = sub.add_parser("export-task", help="export a blinded packet for one annotator or rater")
    p.add_argument("dataset")
    p.add_argument("kind", choices=("resumes", "jobs", "pairs"))
    p.add_argument("person")
    p.add_argument("ids", nargs="+", help="document ids, or resume_id|job_id for pairs")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_export)
    p = sub.add_parser("import-task", help="import a completed packet")
    p.add_argument("dataset")
    p.add_argument("packet")
    p.set_defaults(func=cmd_import)
    p = sub.add_parser("adjudication-template", help="draft adjudicated record with all disagreements")
    p.add_argument("dataset")
    p.add_argument("kind", choices=("resumes", "jobs"))
    p.add_argument("id")
    p.add_argument("adjudicator")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_adjudication_template)
    p = sub.add_parser("pair-adjudication-template", help="draft pair outcomes for rated pairs")
    p.add_argument("dataset")
    p.add_argument("adjudicator")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_pair_template)
    p = sub.add_parser("snapshot-text", help="pin the extracted text of documents (logged; never silent)")
    p.add_argument("dataset")
    p.add_argument("ids", nargs="*", help="folder/id to snapshot (default: every document without one)")
    p.add_argument("--update", action="store_true", help="replace existing snapshots (needs --by and --reason)")
    p.add_argument("--by", help="pseudonymous id of the person updating")
    p.add_argument("--reason", help="why the snapshot changes (e.g. approved Tesseract upgrade)")
    p.set_defaults(func=cmd_snapshot)
    p = sub.add_parser("assign-splits", help="seeded, group-aware dev/test assignment (schema 2.0)")
    p.add_argument("dataset")
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--test-fraction", type=float, required=True, help="share of documents for test (decision D10a)")
    p.add_argument("--stratify", help="keys for both folders, e.g. job_family,seniority")
    p.add_argument("--stratify-resumes", help="resume keys, e.g. job_family,seniority,layout (overrides --stratify)")
    p.add_argument("--stratify-jobs", help="job keys, e.g. job_family,seniority (overrides --stratify)")
    p.add_argument("--write", action="store_true", help="write the manifest (default: dry run)")
    p.add_argument("--replace", action="store_true", help="re-assign existing splits (needs --by and --reason)")
    p.add_argument("--by")
    p.add_argument("--reason")
    p.set_defaults(func=cmd_assign_splits)
    p = sub.add_parser("agreement", help="inter-annotator agreement on individual records")
    p.add_argument("dataset")
    p.add_argument("--split", choices=("dev", "test", "all"), default="all")
    p.add_argument("--out", help="write JSON here instead of printing (never overwrites)")
    p.set_defaults(func=cmd_agreement)
    p = sub.add_parser("audit-anchor", help="export the audit-log head for safe keeping")
    p.add_argument("dataset")
    p.add_argument("--log", help="a runs.jsonl to anchor instead of the dataset audit log")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_anchor)
    p = sub.add_parser("audit-key", help="create an optional MAC key for the audit logs")
    p.add_argument("--out", required=True, help="path outside the repository")
    p.set_defaults(func=cmd_audit_key)
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
