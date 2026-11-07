"""Evaluation command-line tool.

Usage::

    python scripts/evaluate.py validate eval/data/my_dataset
    python scripts/evaluate.py run eval/data/my_dataset --split dev
    python scripts/evaluate.py freeze-test eval/data/my_dataset
    python scripts/evaluate.py run eval/data/my_dataset --split test --use-test-split
    python scripts/evaluate.py text eval/data/my_dataset resumes/r001.pdf --find "Kubernetes"

Reports are written to ``eval/reports/`` (git-ignored) unless ``--out`` is given.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.evaluation.dataset import (  # noqa: E402
    extract_text,
    load_dataset,
    test_split_checksum,
    text_sha256,
)
from scripts.evaluation.harness import EvaluationRefused, evaluate  # noqa: E402
from scripts.evaluation.report import render_markdown  # noqa: E402


def _print_report(report: object) -> None:
    for error in getattr(report, "errors", []):
        print(f"ERROR   {error}")
    for warning in getattr(report, "warnings", []):
        print(f"WARNING {warning}")


def cmd_validate(args: argparse.Namespace) -> int:
    """Validate a dataset; exit code 1 on errors."""
    dataset, report = load_dataset(args.dataset)
    _print_report(report)
    if report.ok and dataset is not None:
        print(f"OK: {len(dataset.resumes)} resumes, {len(dataset.jobs)} jobs, {len(dataset.pairs)} pairs")
    return 0 if report.ok else 1


def cmd_run(args: argparse.Namespace) -> int:
    """Validate, evaluate one split and write JSON + Markdown reports."""
    dataset, report = load_dataset(args.dataset)
    _print_report(report)
    if not report.ok or dataset is None:
        return 1
    try:
        result = evaluate(dataset, args.split, allow_test=args.use_test_split)
    except EvaluationRefused as exc:
        print(f"REFUSED: {exc}")
        return 2
    out = Path(args.out or PROJECT_ROOT / "eval" / "reports" / dataset.manifest["name"])
    out.mkdir(parents=True, exist_ok=True)
    stem = f"{args.split}_{result['meta']['generated_at'][:19].replace(':', '')}"
    (out / f"{stem}.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    (out / f"{stem}.md").write_text(render_markdown(result), encoding="utf-8")
    print(result["meta"]["banner"])
    print(f"Wrote {out / stem}.json and .md")
    return 0


def cmd_freeze(args: argparse.Namespace) -> int:
    """Record the test split's checksum and mark it frozen."""
    dataset, report = load_dataset(args.dataset)
    _print_report(report)
    if not report.ok or dataset is None:
        return 1
    manifest_path = dataset.root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["splits"]["test"]["frozen"] = True
    manifest["splits"]["test"]["sha256"] = test_split_checksum(dataset)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Test split frozen: {manifest['splits']['test']['sha256']}")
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


def main(argv: list[str] | None = None) -> int:
    """Entry point."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("validate", help="validate a dataset")
    p.add_argument("dataset")
    p.set_defaults(func=cmd_validate)
    p = sub.add_parser("run", help="evaluate one split")
    p.add_argument("dataset")
    p.add_argument("--split", choices=("dev", "test"), default="dev")
    p.add_argument("--use-test-split", action="store_true", help="required to evaluate the held-out test split")
    p.add_argument("--out", help="output folder (default eval/reports/<dataset name>)")
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("freeze-test", help="freeze the test split")
    p.add_argument("dataset")
    p.set_defaults(func=cmd_freeze)
    p = sub.add_parser("text", help="show text hash and spans for annotation")
    p.add_argument("dataset")
    p.add_argument("document", help="e.g. resumes/r001.pdf")
    p.add_argument("--find", action="append", help="surface string to locate (repeatable)")
    p.add_argument("--show", action="store_true", help="print the full extracted text")
    p.set_defaults(func=cmd_text)
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
