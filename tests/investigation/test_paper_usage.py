"""Offline stage accounting: reconciled tokens, observable activity and private IO."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.investigation.cost_tracking import (
    CostTrackingError, parse_headless_log, record_api_response, record_events,
)
from src.investigation.paper_usage import write_report


def log_events(root: Path, records: list[dict], *, stage="draft", agent="codex",
               invocation="draft-1", filename="agent.jsonl") -> list[dict]:
    path = root / filename
    path.write_text("\n".join(json.dumps(record) for record in records) + "\n")
    return parse_headless_log(path, phase="paper", stage=stage, invocation_id=invocation,
                              agent=agent, status="completed")


def normalized(**usage) -> dict:
    return {"usage": {"agent": "codex", "provider": "openai", "model": "test-model",
                      "usageStatus": "reported", "costBasis": None,
                      "pricingSource": None, "pricingStatus": "missing", **usage}}


def test_normalized_native_tokens_and_completed_tools_are_counted_once(tmp_path):
    records = [
        {"type": "item.started", "item": {"id": "command-1", "type": "command_execution"}},
        {"type": "item.completed", "item": {"id": "command-1", "type": "command_execution",
                                               "command": "SECRET command"}},
        {"type": "item.completed", "item": {"id": "command-1", "type": "command_execution"}},
        {"type": "item.completed", "item": {"id": "tool-2", "type": "mcp_tool_call"}},
        {"type": "item.started", "item": {"id": "unfinished", "type": "command_execution"}},
        {"type": "item.completed", "item": {"id": "text", "type": "agent_message",
                                               "text": "SECRET response"}},
        {"type": "turn.completed", "usage": {"input_tokens": 120, "cached_input_tokens": 80,
                                                "output_tokens": 30}},
        normalized(inputTokens=40, cacheReadTokens=80, outputTokens=30, reasoningOutputTokens=10),
    ]
    events = log_events(tmp_path, records)
    summary = record_events(tmp_path, events)
    record_events(tmp_path, events)
    group = summary["by_stage"]["draft"]
    assert group["event_count"] == 1
    assert group["usage"]["uncached_input_tokens"] == 40
    assert group["usage"]["output_tokens"] == 30
    assert group["usage"]["reasoning_output_tokens"] == 10
    report = write_report(tmp_path)
    stage = report["by_stage"]["draft"]
    assert stage["tool_call_count"] == 2
    assert stage["provider_model_call_count"] is None
    assert stage["missing_provider_model_call_invocations"] == 1
    assert stage["usage"]["cache_creation_input_tokens"] is None
    assert stage["unreported_usage_fields"] == {"cache_creation_input_tokens": 1}
    assert report == write_report(tmp_path)
    for suffix in ("json", "md"):
        path = tmp_path / "metrics" / f"paper_stage_usage.{suffix}"
        assert "SECRET" not in path.read_text()
        assert os.stat(path).st_mode & 0o777 == 0o600
    assert "Reasoning (subset)" in (tmp_path / "metrics/paper_stage_usage.md").read_text()


def test_native_codex_and_api_input_include_cache_reads(tmp_path):
    events = log_events(tmp_path, [{"type": "turn.completed", "usage": {
        "input_tokens": 120, "cached_input_tokens": 80, "output_tokens": 30,
        "reasoning_output_tokens": 10,
    }}])
    summary = record_events(tmp_path, events)
    assert summary["by_stage"]["draft"]["usage"]["uncached_input_tokens"] == 40
    response = SimpleNamespace(model="api-model", usage=SimpleNamespace(
        prompt_tokens=100, completion_tokens=20,
        prompt_tokens_details=SimpleNamespace(cached_tokens=60),
        completion_tokens_details=SimpleNamespace(reasoning_tokens=5),
    ))
    record_api_response(tmp_path, response, phase="paper", stage="api-review",
                        invocation_id="api-1", source="review")
    stage = write_report(tmp_path)["by_stage"]["api-review"]
    assert stage["usage"]["uncached_input_tokens"] == 40
    assert stage["usage"]["output_tokens"] == 20
    assert stage["provider_model_call_count"] == 1
    assert stage["provider_model_calls"] == [
        {"provider": None, "model": "api-model", "call_count": 1}]


def test_split_models_and_assistant_duplicates_do_not_multiply_calls_or_repairs(tmp_path):
    records = [
        {"type": "assistant", "message": {"id": "m1", "model": "opus", "text": "SECRET"}},
        {"type": "assistant", "message": {"id": "m1", "model": "opus"}},
        {"type": "assistant", "message": {"id": "m2", "model": "haiku"}},
        {"type": "result", "modelUsage": {
            "opus": {"inputTokens": 20, "cacheReadInputTokens": 100, "outputTokens": 10},
            "haiku": {"inputTokens": 5, "cacheReadInputTokens": 10, "outputTokens": 2},
        }},
    ]
    events = log_events(tmp_path, records, agent="claude", stage="paper_repair_round_2")
    record_events(tmp_path, events)
    report = write_report(tmp_path)
    stage = report["by_stage"]["paper_repair_round_2"]
    assert stage["event_count"] == 2
    assert stage["invocation_count"] == stage["repair_rounds"] == 1
    assert stage["usage"]["uncached_input_tokens"] == 25
    assert stage["usage"]["cached_input_tokens"] == 110
    assert stage["provider_model_call_count"] == 2
    assert stage["tool_call_count"] is None
    assert report["totals"]["repair_rounds"] == 1
    assert stage["provider_model_calls"] == [
        {"provider": "anthropic", "model": "haiku", "call_count": 1},
        {"provider": "anthropic", "model": "opus", "call_count": 1},
    ]


def test_missing_and_zero_usage_are_distinct_and_nonpaper_events_excluded(tmp_path):
    missing = log_events(tmp_path, [], invocation="missing", filename="missing.log")
    zero = log_events(tmp_path, [normalized(inputTokens=0, cacheReadTokens=0, outputTokens=0,
                                          reasoningOutputTokens=0)],
                      stage="zero", invocation="zero", filename="zero.log")
    other = [{**zero[0], "phase": "run", "event_id": "nonpaper", "stage": "experiment"}]
    record_events(tmp_path, [*missing, *zero, *other])
    (tmp_path / "missing.log").unlink()
    report = write_report(tmp_path)
    assert set(report["by_stage"]) == {"draft", "zero"}
    assert report["by_stage"]["draft"]["usage"]["output_tokens"] is None
    assert report["by_stage"]["draft"]["unreported_usage_events"] == 1
    assert report["by_stage"]["draft"]["incomplete_log_invocations"] == 1
    assert report["by_stage"]["zero"]["usage"]["output_tokens"] == 0
    assert report["by_stage"]["zero"]["unreported_usage_events"] == 0


def test_truncated_log_retains_observations_but_marks_counts_partial(tmp_path):
    events = log_events(tmp_path, [
        {"type": "item.completed", "item": {"id": "cmd", "type": "command_execution"}},
        normalized(inputTokens=1, outputTokens=2),
    ])
    record_events(tmp_path, events)
    with (tmp_path / "agent.jsonl").open("a") as stream:
        stream.write('{"type":')
    stage = write_report(tmp_path)["by_stage"]["draft"]
    assert stage["observed_tool_call_count"] == 1
    assert stage["tool_call_count"] is None
    assert stage["incomplete_log_invocations"] == 1
    assert stage["usage"]["output_tokens"] == 2


@pytest.mark.parametrize("target", ["metrics", "ledger", "json", "md", "root"])
def test_symlinked_storage_is_rejected_without_changing_target(tmp_path, target):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.write_text("private")
    if target == "root":
        root.rmdir()
        root.symlink_to(tmp_path, target_is_directory=True)
    elif target == "metrics":
        (root / "metrics").symlink_to(tmp_path, target_is_directory=True)
    else:
        (root / "metrics").mkdir()
        name = "cost_events.jsonl" if target == "ledger" else f"paper_stage_usage.{target}"
        (root / "metrics" / name).symlink_to(outside)
    with pytest.raises(CostTrackingError, match="symlink"):
        write_report(root)
    assert outside.read_text() == "private"


@pytest.mark.parametrize("parent_link", [False, True])
def test_log_symlinks_are_not_read(tmp_path, parent_link):
    events = log_events(tmp_path, [normalized(inputTokens=1, outputTokens=2)])
    record_events(tmp_path, events)
    path = tmp_path / "agent.jsonl"
    path.unlink()
    if parent_link:
        actual = tmp_path / "actual"
        actual.mkdir()
        (actual / "agent.jsonl").write_text('{"type":"turn.completed"}\n')
        (tmp_path / "linked").symlink_to(actual, target_is_directory=True)
        # The ledger path is untrusted even when its final component is regular.
        ledger = tmp_path / "metrics/cost_events.jsonl"
        rows = [json.loads(line) for line in ledger.read_text().splitlines()]
        rows[0]["artifact"] = "linked/agent.jsonl"
        ledger.write_text(json.dumps(rows[0]) + "\n")
    else:
        path.symlink_to(tmp_path / "metrics/cost_events.jsonl")
    stage = write_report(tmp_path)["by_stage"]["draft"]
    assert stage["incomplete_log_invocations"] == 1
    assert stage["tool_call_count"] is None


def test_cli_empty_root_and_rebuild_ignores_stale_summary(tmp_path):
    command = [sys.executable, "-m", "src.investigation.paper_usage", "--root", str(tmp_path)]
    subprocess.run(command, check=True, capture_output=True, text=True)
    path = tmp_path / "metrics/paper_stage_usage.json"
    assert json.loads(path.read_text())["ledger_status"] == "missing"
    events = log_events(tmp_path, [normalized(inputTokens=7, cacheReadTokens=2, outputTokens=3)])
    record_events(tmp_path, events)
    (tmp_path / "metrics/cost_summary.json").write_text('{"usage":{"output_tokens":999999}}')
    subprocess.run(command, check=True, capture_output=True, text=True)
    assert json.loads(path.read_text())["by_stage"]["draft"]["usage"]["output_tokens"] == 3


def test_native_gemini_requests_and_split_cost_record_have_separate_roles(tmp_path):
    models = {
        "flash": {"input_tokens": 12, "cached": 2, "output_tokens": 2,
                  "api": {"totalRequests": 2}},
        "pro": {"input_tokens": 35, "cached": 5, "output_tokens": 8,
                "api": {"totalRequests": 3}},
    }
    native = {"type": "result", "stats": {"models": models}}
    events = log_events(tmp_path, [native], agent="gemini")
    summary = record_events(tmp_path, events)
    assert summary["by_stage"]["draft"]["usage"]["uncached_input_tokens"] == 40
    stage = write_report(tmp_path)["by_stage"]["draft"]
    assert stage["provider_model_call_count"] == 5
    assert stage["provider_model_calls"] == [
        {"provider": "google", "model": "flash", "call_count": 2},
        {"provider": "google", "model": "pro", "call_count": 3},
    ]
    normalized_usage = {"usage": {
        "agent": "gemini", "provider": "google", "model": "pro",
        "usageStatus": "reported", "inputTokens": 40, "cacheReadTokens": 7,
        "outputTokens": 10, "costBasis": "api-list-price-estimate",
        "pricingSource": "models.dev", "pricingStatus": "priced", "cost": {"total": 0.5},
    }}
    events = log_events(tmp_path, [native, normalized_usage], agent="gemini")
    summary = record_events(tmp_path, events, replace_invocations=True)
    assert summary["by_stage"]["draft"]["event_count"] == 3
    assert summary["by_stage"]["draft"]["unreported_usage_events"] == 0
    assert summary["by_stage"]["draft"]["unreported_usage_fields"] == {
        "cache_creation_input_tokens": 2, "reasoning_output_tokens": 2,
    }
    stage = write_report(tmp_path)["by_stage"]["draft"]
    assert stage["usage"]["uncached_input_tokens"] == 40
    assert stage["usage"]["output_tokens"] == 10
    assert stage["invocation_count"] == 1
    assert stage["provider_model_call_count"] == 5


def test_legacy_ledger_input_basis_is_inferred_without_rewriting_tokens(tmp_path):
    records = [{"type": "turn.completed", "usage": {
        "input_tokens": 100, "cached_input_tokens": 40, "output_tokens": 8,
    }}]
    events = log_events(tmp_path, records)
    events[0].pop("input_tokens_basis")
    summary = record_events(tmp_path, events)
    assert summary["usage"]["input_tokens"] == 100
    assert summary["by_stage"]["draft"]["usage"]["uncached_input_tokens"] == 60
    assert write_report(tmp_path)["by_stage"]["draft"]["usage"]["uncached_input_tokens"] == 60


def test_oversized_log_does_not_silently_report_tail_counts(tmp_path, monkeypatch):
    events = log_events(tmp_path, [normalized(inputTokens=1, outputTokens=2)])
    record_events(tmp_path, events)
    monkeypatch.setattr("src.investigation.paper_usage._MAX_SOURCE_BYTES", 10)
    stage = write_report(tmp_path)["by_stage"]["draft"]
    assert stage["tool_call_count"] is None
    assert stage["provider_model_call_count"] is None
    assert stage["incomplete_log_invocations"] == 1
    assert stage["usage"]["output_tokens"] == 2


@pytest.mark.parametrize("metadata", [
    {"input_tokens_basis": []}, {"input_tokens_basis": "invented"},
    {"usage_role": "cost_only"}, {"usage_role": {"secret": "text"}},
])
def test_stage_accounting_metadata_is_validated(tmp_path, metadata):
    events = log_events(tmp_path, [normalized(inputTokens=1, outputTokens=2)])
    events[0].update(metadata)
    with pytest.raises(CostTrackingError):
        record_events(tmp_path, events)


def test_tool_ids_can_restart_in_a_new_thread_without_losing_calls(tmp_path):
    completed = {"type": "item.completed", "item": {
        "id": "item_0", "type": "command_execution"}}
    events = log_events(tmp_path, [
        {"type": "thread.started", "thread_id": "first"}, completed, completed,
        {"type": "thread.started", "thread_id": "second"}, completed,
        normalized(inputTokens=1, outputTokens=2),
    ])
    record_events(tmp_path, events)
    assert write_report(tmp_path)["by_stage"]["draft"]["tool_call_count"] == 2
