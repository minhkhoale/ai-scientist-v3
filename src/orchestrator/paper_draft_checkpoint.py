"""Resume host validation from an inspectable completed Codex writing stage."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .paper_artifact_cache import _snapshot
from .paper_workflow import digest, read_object, read_text, verify_frozen_plan, write_object

_ARTIFACTS = ("paper.tex", "claims_grounding.json", "method_scope_audit.json",
              "method_scope_audit.md", "figure_manifest.json", "figures")


def _require_completed_log(root: Path, log: Path) -> None:
    if log.parent.resolve() != root.resolve() or log.is_symlink():
        raise ValueError("completed draft log must be a regular direct workspace artifact")
    records = []
    for line in read_text(log).splitlines():
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            records.append(value)
    outcomes = [r for r in records if r.get("type") in {"turn.completed", "turn.failed", "error"}]
    if not outcomes or outcomes[-1].get("type") != "turn.completed":
        raise ValueError("no completed Codex writing turn in the stage log")


def record(root: Path, log: Path, *, completed_review_log: Path | None = None) -> None:
    _require_completed_log(root, log)
    state = {
        "version": 1, "completed_log": log.name, "log_sha256": digest(log),
        "frozen_manifest_sha256": digest(root / "paper_plan_frozen.json"),
        "artifacts": _snapshot(root, _ARTIFACTS, required=True),
    }
    if completed_review_log is not None:
        _require_completed_log(root, completed_review_log)
        state["completed_review"] = {
            "log": completed_review_log.name, "sha256": digest(completed_review_log),
            "artifacts": _snapshot(root, ("paper_review.json", "paper_review_feedback.json"), required=True),
        }
    write_object(root / "paper_draft_checkpoint.json", state)


def verify(root: Path) -> None:
    state = read_object(root / "paper_draft_checkpoint.json")
    log_name = state.get("completed_log")
    if not isinstance(log_name, str) or Path(log_name).name != log_name:
        raise ValueError("invalid completed draft log")
    if state.get("version") != 1 or state.get("log_sha256") != digest(root / log_name):
        raise ValueError("completed draft log changed")
    if state.get("frozen_manifest_sha256") != digest(root / "paper_plan_frozen.json"):
        raise ValueError("frozen draft contract changed")
    if state.get("artifacts") != _snapshot(root, _ARTIFACTS, required=True):
        raise ValueError("completed draft artifacts changed")
    if "completed_review" in state:
        review = state["completed_review"]
        name = review.get("log") if isinstance(review, dict) else None
        if not isinstance(name, str) or Path(name).name != name:
            raise ValueError("invalid completed review log")
        if review.get("sha256") != digest(root / name) or review.get("artifacts") != _snapshot(
            root, ("paper_review.json", "paper_review_feedback.json"), required=True,
        ):
            raise ValueError("completed review artifacts changed")
    verify_frozen_plan(root)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["record", "verify", "review-count"])
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--log", type=Path)
    parser.add_argument("--completed-review-log", type=Path)
    args = parser.parse_args()
    if args.command == "record":
        if args.log is None:
            parser.error("record requires --log")
        record(args.root, args.log, completed_review_log=args.completed_review_log)
    else:
        verify(args.root)
        if args.command == "review-count":
            print(int("completed_review" in read_object(args.root / "paper_draft_checkpoint.json")))


if __name__ == "__main__":
    main()
