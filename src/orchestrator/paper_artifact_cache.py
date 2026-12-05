"""Reuse paper artifacts only after matching inputs, outputs, and local validation.

Receipts are local checkpoints, not scientific evidence or a replacement for
the final compilation, review, and evidence audit.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import stat
from pathlib import Path
from typing import Any

from .paper_workflow import read_object, read_text, validate_plan, verify_frozen_plan, write_object

_STAGES = {"references", "plan", "figures"}
_COMMON = ("paper_data.json", "results_readme.md", "contributions.md", "VENUE.md",
           "paper_edit_context.json", "paper_strategy.json", "posthoc_ranking.json",
           "reference_query_plan.json", "task", "edit_programs", "old_programs", "source_evidence",
           "aggregated", "extra_tasks",
           "previous_paper/paper.tex", "previous_paper/claims_grounding.json")
_PLAN_OUTPUTS = ("paper_plan.json", "paper_expanded_outline.json", "paper_outline_review.json", "paper_plan_frozen.json", "style_reference_notes.md",
                 "paper_evidence.json", "paper_evidence_sources.json", "paper_evidence_statuses.json")


def _hash_file(path: Path) -> str:
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("cache inputs must be regular files")
        data = stream.read(32 * 1024 * 1024 + 1)
    if len(data) > 32 * 1024 * 1024:
        raise ValueError("cache file exceeds size limit")
    return hashlib.sha256(data).hexdigest()


def _safe_path(root: Path, relative: str) -> Path:
    parts = Path(relative).parts
    if not parts or Path(relative).is_absolute() or any(p in {"..", "."} for p in parts):
        raise ValueError("invalid cache artifact path")
    current = root
    for part in parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("symlink cache dependency")
    return current


def _dependency(root: Path, name: str, aliases: dict[str, str]) -> tuple[Path, Path]:
    parts = Path(name).parts
    if not parts or Path(name).is_absolute() or ".." in parts:
        raise ValueError("invalid cache dependency path")
    if parts[0] not in aliases:
        return root, _safe_path(root, name)
    expected = Path(aliases[parts[0]])
    alias = root / parts[0]
    if not alias.exists() or alias.resolve(strict=True) != expected:
        raise ValueError(f"trusted workspace alias changed: {parts[0]}")
    return expected, _safe_path(expected, Path(*parts[1:]).as_posix()) if len(parts) > 1 else expected


def _snapshot(root: Path, names: list[str] | tuple[str, ...], *, required: bool = False,
              aliases: dict[str, str] | None = None) -> dict[str, str | None]:
    result: dict[str, str | None] = {}
    total_bytes = 0

    def add_file(relative: str, path: Path) -> None:
        nonlocal total_bytes
        total_bytes += path.stat().st_size
        if len(result) >= 5000 or total_bytes > 64 * 1024 * 1024:
            raise ValueError("cache dependency snapshot exceeds size/entry limit")
        result[relative] = _hash_file(path)

    for name in names:
        base, path = _dependency(root, name, aliases or {})
        if not path.exists():
            if required:
                raise ValueError(f"missing cache output: {name}")
            result[name] = None
        elif path.is_dir():
            for count, entry in enumerate(path.rglob("*")):
                if count >= 5000:
                    raise ValueError("cache dependency tree exceeds entry limit")
                rel = (Path(name) / entry.relative_to(path)).as_posix()
                _safe_path(base if base != root else root, entry.relative_to(base).as_posix())
                if not entry.is_dir():
                    add_file(rel, entry)
        else:
            add_file(name, path)
    return result


def configure(root: Path, settings: dict[str, str], instruction: Path | None = None,
              aliases: dict[str, str] | None = None) -> None:
    """Capture generation settings and code contracts without timestamps."""
    repo = Path(__file__).resolve().parents[2]
    code = [Path(__file__), repo / "src/orchestrator/paper_workflow.py",
            repo / "src/orchestrator/paper_step.py", repo / "src/scripts/lib/paper_workflow.sh",
            repo / "src/scripts/paper.sh", repo / "src/scripts/paper_edit.sh",
            repo / "src/investigation/paper_stage_skills.py", repo / "src/orchestrator/paper_data.py",
            repo / "src/orchestrator/paper_mechanical.py", repo / "src/orchestrator/figure_manifest_schema.py",
            repo / "src/scripts/lib/concept_figure.sh"]
    code.extend((repo / "src/prompts").rglob("*.md"))
    skills = settings.get("skills", "").split(",") + ["review-paper"]
    for skill in skills:
        if skill and "/" not in skill and ".." not in skill:
            directory = repo / "src/agents/skills" / skill
            code.extend(p for p in directory.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    trusted = {}
    for name, target in (aliases or {}).items():
        if name not in {"task", "aggregated", "extra_tasks", "results"} or not target:
            raise ValueError("unsupported workspace cache alias")
        canonical = Path(target).resolve(strict=True)
        if not canonical.is_dir():
            raise ValueError("workspace cache alias must target a directory")
        trusted[name] = str(canonical)
    payload = {"settings": settings, "aliases": trusted,
               "instruction_sha256": _hash_file(instruction) if instruction else None,
               "code_sha256": {p.relative_to(repo).as_posix(): _hash_file(p) for p in code}}
    write_object(root / "paper_cache_config.json", payload)


def _outputs(root: Path, stage: str) -> tuple[str, ...]:
    if stage == "references":
        return ("references.bib", "references_provenance.json")
    if stage == "plan":
        return tuple(name for name in _PLAN_OUTPUTS if (root / name).exists())
    manifest = read_object(root / "figure_manifest.json")
    paths = ["figure_manifest.json"]
    for figure in manifest.get("figures", []):
        if not isinstance(figure, dict):
            raise ValueError("invalid figure entry")
        files = figure.get("files", {})
        for value in [*(files.values() if isinstance(files, dict) else []), figure.get("path_png"), figure.get("path_pdf"), figure.get("prompt_log_path")]:
            if value:
                if not isinstance(value, str) or not value.startswith("figures/"):
                    raise ValueError("figure cache paths must be under figures/")
                paths.append(value)
                provenance = _safe_path(root, value + ".prov.json")
                if provenance.exists():
                    paths.append(value + ".prov.json")
    paths.append("figures")
    for name in (".concept_figure_complete", ".concept_figure_failed"):
        if (root / name).exists():
            paths.append(name)
    return tuple(dict.fromkeys(paths))


def _inputs(root: Path, stage: str) -> dict[str, Any]:
    names = list(_COMMON)
    if stage != "references":
        names += ["references.bib", "references_provenance.json", "paper_workflow_requirements.md",
                  ]
    if stage == "plan":
        names += ["paper.tex", "claims_grounding.json"]
    if stage == "figures":
        names += ["paper_plan.json", "paper_plan_frozen.json", "figure_manifest.json"]
    config = read_object(root / "paper_cache_config.json")
    result: dict[str, Any] = {"config": config,
                              "files": _snapshot(root, names, aliases=config.get("aliases", {}))}
    # Documentary evidence can change independently of its registry. Rehash those
    # files before any reuse instead of trusting a declared digest.
    data = read_object(root / "paper_data.json")
    external = {}
    for source in data.get("grounding_sources", {}).values():
        if isinstance(source, dict) and isinstance(source.get("path"), str):
            path = Path(source["path"])
            if not path.is_absolute():
                _, path = _dependency(root, str(path), config.get("aliases", {}))
            external[str(path)] = _hash_file(path)
    result["documentary_sources"] = external
    return result


def _validate(root: Path, stage: str) -> None:
    if stage == "plan":
        verify_frozen_plan(root)
        validate_plan(root, read_object(root / "paper_plan.json"))
        if (root / "paper_expanded_outline.json").is_file():
            from .paper_workflow import validate_expanded_outline, validate_outline_review
            validate_expanded_outline(root)
            if validate_outline_review(root)["status"] != "pass":
                raise ValueError("cached outline lacks a passing technical review")
        return
    from .paper_step import (
        concept_figure_provenance_matches, has_valid_concept_figure_fallback,
        resolve_concept_figure_request, validate_figure_manifest, validate_reference_provenance,
    )
    if stage == "references":
        import re
        keys = set(re.findall(r"@\w+\s*\{\s*([^,]+),", read_text(root / "references.bib")))
        settings = read_object(root / "paper_cache_config.json")["settings"]
        if not keys or len(keys) < int(settings.get("min_refs", 0)):
            raise ValueError("cached bibliography has insufficient entries")
        _, errors = validate_reference_provenance(references_payload=read_object(root / "references_provenance.json"), bib_keys=keys)
        if errors:
            raise ValueError("cached reference provenance failed validation")
        return
    data = read_object(root / "paper_data.json")
    request = resolve_concept_figure_request(root)
    if request and not concept_figure_provenance_matches(root, request["figure_id"]) and not has_valid_concept_figure_fallback(root, request["figure_id"]):
        raise ValueError("cached concept figure lacks matching host provenance")
    allowed = set(data["grounding_sources"])
    for ref in read_object(root / "references_provenance.json", optional=True).get("references", []):
        if isinstance(ref, dict) and isinstance(ref.get("id"), str):
            allowed.add(ref["id"])
    report = validate_figure_manifest(root, tex_text=read_text(root / "paper.tex"), allowed_source_ids=allowed)
    if report.get("hard_errors") or report.get("errors"):
        raise ValueError("cached figure artifacts failed validation")


def _receipt(root: Path, stage: str) -> Path:
    if stage not in _STAGES:
        raise ValueError("unknown cache stage")
    return root / f"paper_cache_{stage}.json"


def record(root: Path, stage: str) -> None:
    _validate(root, stage)
    write_object(_receipt(root, stage), {"version": 1, "inputs": _inputs(root, stage),
                                       "outputs": _snapshot(root, _outputs(root, stage), required=True)})


def reuse(root: Path, stage: str) -> bool:
    """A failed/missing/malformed checkpoint is a cache miss, never success."""
    try:
        receipt = read_object(_receipt(root, stage))
        if receipt.get("version") != 1 or receipt.get("inputs") != _inputs(root, stage):
            raise ValueError("inputs changed")
        if receipt.get("outputs") != _snapshot(root, _outputs(root, stage), required=True):
            raise ValueError("outputs changed")
        _validate(root, stage)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        write_object(root / f"paper_cache_{stage}_status.json", {"hit": False, "reason": str(exc)[:500]})
        return False
    write_object(root / f"paper_cache_{stage}_status.json", {"hit": True, "reason": "inputs/outputs match; local validation passed"})
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["configure", "record", "reuse"])
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--stage", choices=sorted(_STAGES))
    parser.add_argument("--setting", action="append", default=[])
    parser.add_argument("--instruction", type=Path)
    parser.add_argument("--alias", action="append", default=[])
    args = parser.parse_args()
    if args.command == "configure":
        configure(args.root, dict(item.split("=", 1) for item in args.setting), args.instruction,
                  aliases=dict(item.split("=", 1) for item in args.alias))
    elif args.stage is None:
        parser.error("--stage is required")
    elif args.command == "record":
        try:
            record(args.root, args.stage)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            parser.exit(1, f"paper artifact not reusable: {exc}\n")
    elif not reuse(args.root, args.stage):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
