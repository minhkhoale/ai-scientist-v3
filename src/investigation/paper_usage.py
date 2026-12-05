"""Offline paper-stage usage reports from the cost ledger and referenced logs.

Run ``python -m src.investigation.paper_usage --root DIR`` after recording a
stage. Tokens come exclusively from the reconciled ledger; native log records
supply activity counts only. Null counters mean unobservable, never zero usage.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

from .cost_storage import (
    CostTrackingError, _metrics_dir, _read_json_objects, _summary, _validated_event,
)
from .cost_tracking import _MAX_SOURCE_BYTES, _read_bounded_bytes

_TOKEN_FIELDS = (
    "uncached_input_tokens", "cached_input_tokens", "cache_creation_input_tokens",
    "output_tokens", "reasoning_output_tokens",
)
_TOOL_TYPES = {
    "command", "tool", "command_execution", "mcp_tool_call", "tool_call",
    "function_call", "web_search",
}
_REPAIR = re.compile(r"(?:^|_)repair(?:_round_\d+)?(?:_|$)")


def _log_activity(root: Path, artifact: object, agent: str) -> dict[str, Any]:
    """Read a complete, bounded in-root log; never retain command/response text."""
    if not isinstance(artifact, str) or not artifact:
        return {"error": "missing_log"}
    path = Path(artifact)
    if not path.is_absolute():
        path = root / path
    # Reject traversal and symlinks in every artifact component, including parents.
    try:
        relative = path.relative_to(root)
        if ".." in relative.parts:
            raise ValueError
        current = root
        for part in relative.parts:
            current = current / part
            if current.is_symlink():
                raise ValueError
        content = _read_bounded_bytes(path, max_bytes=_MAX_SOURCE_BYTES, tail=False)
    except (ValueError, CostTrackingError, OSError):
        return {"error": "unreadable_log"}
    records = []
    malformed = False
    for line in content.decode("utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except (ValueError, RecursionError):
            malformed = True
            continue
        if isinstance(record, dict):
            records.append(record)
    tools: set[object] = set()
    calls: dict[object, tuple[str | None, str | None]] = {}
    tool_stream = False
    thread: object = None
    for index, record in enumerate(records):
        kind = record.get("type")
        if kind == "thread.started":
            thread_id = record.get("thread_id")
            thread = thread_id if isinstance(thread_id, str) else ("thread", index)
        if kind in {"thread.started", "turn.started", "turn.completed", "item.completed"}:
            tool_stream = True
        if kind == "item.completed":
            item = record.get("item")
            if isinstance(item, dict) and item.get("type") in _TOOL_TYPES:
                item_id = item.get("id")
                tools.add((thread, item_id) if isinstance(item_id, str) else ("line", index))
        # Claude streams the same assistant message more than once. Its id is
        # one observable provider response; aggregate normalized usage is not a call.
        message = record.get("message")
        if kind == "assistant" and isinstance(message, dict):
            message_id = message.get("id")
            model = message.get("model")
            if isinstance(message_id, str) and message_id:
                calls[message_id] = (
                    "anthropic" if agent == "claude" else None,
                    model if isinstance(model, str) and len(model) <= 240
                    and all(ord(c) >= 32 for c in model) else None,
                )
    model_calls = Counter(calls.values()) if calls else None
    if model_calls is None and agent in {"gemini", "antigravity"}:
        final = next((row for row in reversed(records) if row.get("type") == "result"), {})
        stats = final.get("stats")
        models = stats.get("models") if isinstance(stats, dict) else None
        if isinstance(models, dict) and models:
            counts: Counter[tuple[str | None, str | None]] = Counter()
            for model, details in models.items():
                api = details.get("api") if isinstance(details, dict) else None
                count = api.get("totalRequests") if isinstance(api, dict) else None
                if (not isinstance(count, int) or isinstance(count, bool)
                        or not 0 <= count <= 10**15 or len(model) > 240
                        or any(ord(c) < 32 for c in model)):
                    break
                counts[("google" if agent == "gemini" else None, model)] = count
            else:
                model_calls = counts
    return {
        "tool_call_count": len(tools) if tool_stream else None,
        "calls": model_calls,
        "error": "malformed_log" if malformed else None,
    }


def build_report(root: Path, events: list[dict[str, Any]]) -> dict[str, Any]:
    """Build a paper-only report from already validated and deduplicated events."""
    events = [event for event in events if event["phase"] == "paper"]
    summary = _summary(events)
    groups = summary["by_stage"]
    invocations: dict[tuple[object, ...], list[dict[str, Any]]] = {}
    for event in events:
        key = tuple(event.get(field) for field in (
            "stage", "invocation_id", "source", "agent", "artifact",
        ))
        invocations.setdefault(key, []).append(event)
    totals: dict[str, Any] = {}
    for stage, group in groups.items():
        group["usage"] = {field: group["usage"].get(field) for field in _TOKEN_FIELDS}
        group.update(
            invocation_count=0, repair_rounds=0, observed_tool_call_count=0,
            observed_provider_model_call_count=0, missing_tool_call_invocations=0,
            missing_provider_model_call_invocations=0, incomplete_log_invocations=0,
            provider_model_calls=[],
        )
        stage_calls: Counter[tuple[str | None, str | None]] = Counter()
        for key, rows in invocations.items():
            if key[0] != stage:
                continue
            group["invocation_count"] += 1
            group["repair_rounds"] += bool(_REPAIR.search(stage))
            first = rows[0]
            if first["source"] == "headless":
                activity = _log_activity(root, first.get("artifact"), first["agent"])
            elif first["artifact"] is None and not first["source"].startswith("autoillustrate:"):
                activity = {"calls": Counter({(first.get("provider"), first["model"]): 1})}
            else:
                activity = {}
            tools, calls = activity.get("tool_call_count"), activity.get("calls")
            incomplete = bool(activity.get("error"))
            group["incomplete_log_invocations"] += incomplete
            group["observed_tool_call_count"] += tools or 0
            group["observed_provider_model_call_count"] += sum((calls or {}).values())
            group["missing_tool_call_invocations"] += tools is None or incomplete
            group["missing_provider_model_call_invocations"] += calls is None or incomplete
            stage_calls.update(calls or {})
        group["tool_call_count"] = (
            None if group["missing_tool_call_invocations"] else group["observed_tool_call_count"]
        )
        group["provider_model_call_count"] = (
            None if group["missing_provider_model_call_invocations"]
            else group["observed_provider_model_call_count"]
        )
        group["provider_model_calls"] = [
            {"provider": provider, "model": model, "call_count": count}
            for (provider, model), count in sorted(
                stage_calls.items(), key=lambda item: (item[0][0] or "", item[0][1] or "")
            )
        ]
    for field in ("invocation_count", "repair_rounds", "observed_tool_call_count",
                  "observed_provider_model_call_count", "missing_tool_call_invocations",
                  "missing_provider_model_call_invocations", "incomplete_log_invocations"):
        totals[field] = sum(group[field] for group in groups.values())
    return {
        "schema_version": 1, "by_stage": groups, "totals": totals,
        "notes": [
            "Tokens come only from the reconciled cost ledger; logs never add tokens.",
            "Reasoning tokens are a subset of output tokens; do not add them to output.",
            "Null means unobservable; numeric usage with missing fields is a partial sum.",
            "Provider calls count unique native assistant message ids, explicit native request "
            "counters, or direct API records; "
            "headless invocations and normalized summaries are not provider calls.",
            "Tool counts use item.completed command/tool events only, deduplicated by item id.",
            "Repair rounds count recorded repair-stage invocations, including failed attempts.",
        ],
    }


def _markdown(report: dict[str, Any]) -> str:
    def cell(value: object) -> str:
        return str(value if value is not None else "missing").replace("|", "\\|")

    lines = ["# Paper stage usage", "",
             f"Ledger: {report['ledger_status']}. Invalid ledger events: "
             f"{report['invalid_ledger_events']}.", "", *report["notes"], "",
             "| Stage | Uncached input | Cached input | Cache write | Output | Reasoning (subset) "
             "| Provider calls | Tool calls | Repair rounds | Missing usage fields |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |"]
    for stage, group in report["by_stage"].items():
        missing = ", ".join(f"{key}: {count}" for key, count in
                            sorted(group["unreported_usage_fields"].items())) or "none"
        row = [stage, *(group["usage"][field] for field in _TOKEN_FIELDS),
               group["provider_model_call_count"], group["tool_call_count"],
               group["repair_rounds"], missing]
        lines.append("| " + " | ".join(map(cell, row)) + " |")
    return "\n".join(lines) + "\n"


def _write_private(path: Path, content: str) -> None:
    if path.is_symlink():
        raise CostTrackingError("paper usage report must not be a symlink")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".paper-usage-", delete=False) as stream:
            temporary = stream.name
            os.chmod(temporary, 0o600)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def write_report(root: Path) -> dict[str, Any]:
    """Snapshot the authoritative ledger and write both reports under its lock."""
    root = root.expanduser().absolute()
    metrics = _metrics_dir(root)
    descriptor = os.open(metrics / ".cost.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "r+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        ledger = metrics / "cost_events.jsonl"
        if ledger.is_symlink():
            raise CostTrackingError("cost ledger must not be a symlink")
        events: dict[str, dict[str, Any]] = {}
        invalid = 0
        for raw in _read_json_objects(ledger) if ledger.exists() else []:
            try:
                event = _validated_event(raw, allow_legacy_schema=True)
            except CostTrackingError:
                invalid += 1
                continue
            events.setdefault(event["event_id"], event)
        report = build_report(root, list(events.values()))
        report["ledger_status"] = "present" if ledger.exists() else "missing"
        report["invalid_ledger_events"] = invalid
        # Validate both destinations before replacing either report.
        paths = [metrics / f"paper_stage_usage.{suffix}" for suffix in ("json", "md")]
        if any(path.is_symlink() for path in paths):
            raise CostTrackingError("paper usage report must not be a symlink")
        _write_private(paths[0], json.dumps(report, indent=2, sort_keys=True) + "\n")
        _write_private(paths[1], _markdown(report))
        return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    try:
        write_report(args.root)
    except (CostTrackingError, OSError) as exc:
        parser.exit(1, f"paper usage: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
