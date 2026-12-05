#!/bin/bash
# Shared staged writing workflow. Existing validators/reviewers remain authoritative.

paper_workflow_python() {
  PYTHONPATH="$REPO_ROOT${PYTHONPATH:+:$PYTHONPATH}" \
    "$PYTHON_BIN" -m src.orchestrator.paper_workflow "$@" --root "$OUTPUT_DIR"
}

paper_workflow_usage() {
  PYTHONPATH="$REPO_ROOT${PYTHONPATH:+:$PYTHONPATH}" \
    "$PYTHON_BIN" -m src.investigation.paper_usage --root "${AGENTIC_COST_ROOT:-$OUTPUT_DIR}"
}

paper_outline_technical_gate() {
  local review_round=1 repair_round=0 status_rc=0 prompt="" stage="" feedback_json="" feedback_md=""
  rm -f "$OUTPUT_DIR/paper_outline_review.json" "$OUTPUT_DIR/paper_outline_repair_context.json"
  while true; do
    prompt="$(paper_workflow_python prompt --stage outline-review)" || return $?
    stage="paper_outline_review_round_${review_round}"
    feedback_json="$OUTPUT_DIR/${stage}_stage_feedback.json"
    feedback_md="$OUTPUT_DIR/${stage}_stage_feedback.md"
    run_prompt_stage_with_feedback \
      "$stage" "$prompt" \
      "$OUTPUT_DIR/${stage}_prompt.md" \
      "$OUTPUT_DIR/${stage}_agent_${AGENT}_${TIMESTAMP}.log" \
      "$feedback_json" "$feedback_md" paper_outline_review.json || return $?
    if paper_workflow_python validate-outline-review; then
      paper_workflow_python freeze --require-expanded-outline --require-outline-review || return $?
      record_paper_artifact plan
      return 0
    else
      status_rc=$?
    fi
    if [ "$status_rc" -ne 2 ] || [ "$repair_round" -ge 2 ]; then
      echo "[paper] technical outline review failed its contract or repair limit" >&2
      return 1
    fi
    prompt="$(paper_workflow_python prompt --stage outline-repair)" || return $?
    stage="paper_outline_repair_round_$((repair_round + 1))"
    run_prompt_stage_with_feedback \
      "$stage" "$prompt" \
      "$OUTPUT_DIR/${stage}_prompt.md" \
      "$OUTPUT_DIR/${stage}_agent_${AGENT}_${TIMESTAMP}.log" \
      "$OUTPUT_DIR/${stage}_stage_feedback.json" \
      "$OUTPUT_DIR/${stage}_stage_feedback.md" paper_expanded_outline.json || return $?
    paper_workflow_python validate-outline || return $?
    repair_round=$((repair_round + 1))
    review_round=$((review_round + 1))
  done
}

prepare_compact_paper_workflow() {
  [ "$PAPER_WORKFLOW_MODE" = compact ] || return 0
  local requirements=""
  requirements="$(render_prompt "$CURRENT_PAPER_INSTRUCT_PATH" "$CURRENT_PAPER_INSTRUCT_PATH")" || return $?
  write_agent_prompt_file "$OUTPUT_DIR/paper_workflow_requirements.md" "$requirements" || return $?
  initialize_paper_artifact_cache
  if reuse_paper_artifact plan; then
    echo "[paper] reusing validated plan and evidence packet"
    return 0
  fi
  paper_workflow_python prepare --min-refs "$PAPER_MIN_REFS" --max-refs "$PAPER_MAX_REFS" || return $?
  local plan_round=0
  local prompt=""
  local plan_stage="paper_plan"
  local plan_validation=""
  # An old plan is not evidence that this invocation planned successfully.
  rm -f "$OUTPUT_DIR/paper_plan.json" "$OUTPUT_DIR/paper_expanded_outline.json" "$OUTPUT_DIR/paper_plan_frozen.json" \
    "$OUTPUT_DIR/paper_plan_validation.txt"
  while true; do
    prompt="$(paper_workflow_python prompt --stage plan)" || return $?
    prompt+=$'\nRead paper_plan_validation.txt if present and correct every listed contract error.\n'
    run_prompt_stage_with_feedback \
      "$plan_stage" "$prompt" \
      "$OUTPUT_DIR/paper_plan_prompt_round_${plan_round}.md" \
      "$OUTPUT_DIR/paper_plan_agent_${AGENT}_${TIMESTAMP}_round_${plan_round}.log" \
      "$OUTPUT_DIR/paper_plan_stage_feedback.json" \
      "$OUTPUT_DIR/paper_plan_stage_feedback.md" \
      paper_plan.json paper_expanded_outline.json style_reference_notes.md || return $?
    if plan_validation="$(paper_workflow_python validate 2>&1)"; then
      write_agent_prompt_file "$OUTPUT_DIR/paper_plan_validation.txt" "$plan_validation" || return $?
      break
    fi
    write_agent_prompt_file "$OUTPUT_DIR/paper_plan_validation.txt" "$plan_validation" || return $?
    if [ "$plan_round" -ge 2 ]; then
      echo "Paper plan contract failed after three passes; see paper_plan_validation.txt" >&2
      return 1
    fi
    plan_round=$((plan_round + 1))
    plan_stage="paper_plan_repair_round_${plan_round}"
  done
  paper_outline_technical_gate || return $?
}

compact_paper_prompt() {
  local stage="$1"
  paper_workflow_python prompt --stage "$stage"
}

verify_compact_paper_inputs() {
  [ "$PAPER_WORKFLOW_MODE" = compact ] || return 0
  paper_workflow_python verify
}

paper_cache_python() {
  PYTHONPATH="$REPO_ROOT${PYTHONPATH:+:$PYTHONPATH}" \
    "$PYTHON_BIN" -m src.orchestrator.paper_artifact_cache "$@" --root "$OUTPUT_DIR"
}

initialize_paper_artifact_cache() {
  PAPER_CACHE_ENABLED=0
  [ "${PAPER_WORKFLOW_MODE:-legacy}" = compact ] || return 0
  local -a aliases=()
  if [ -n "${TASK_DIR:-}" ]; then aliases+=(--alias "task=$TASK_DIR"); fi
  if [ -n "${SOURCE_RESULTS_DIR:-}" ]; then aliases+=(--alias "results=$SOURCE_RESULTS_DIR"); fi
  if [ -n "${PAPER_AGGREGATED_DIR:-}" ]; then aliases+=(--alias "aggregated=$PAPER_AGGREGATED_DIR"); fi
  if [ -n "${PAPER_EXTRA_TASKS_DIR:-}" ]; then aliases+=(--alias "extra_tasks=$PAPER_EXTRA_TASKS_DIR"); fi
  if paper_cache_python configure --instruction "$CURRENT_PAPER_INSTRUCT_PATH" \
      --setting "format=${PAPER_FORMAT:-unknown}" --setting "min_refs=$PAPER_MIN_REFS" \
      --setting "max_refs=$PAPER_MAX_REFS" --setting "skills=${CURRENT_SELECTED_PAPER_SKILLS:-}" \
      --setting "agent=$AGENT" --setting "model=${AGENT_MODEL:-}" \
      --setting "reasoning_effort=${AGENT_REASONING_EFFORT:-}" "${aliases[@]}"; then
    PAPER_CACHE_ENABLED=1
  else
    echo "[paper] artifact reuse unavailable; running normal stages" >&2
  fi
}

reuse_paper_artifact() {
  [ "${PAPER_WORKFLOW_MODE:-legacy}" = compact ] && [ "${PAPER_CACHE_ENABLED:-0}" -eq 1 ] || return 1
  if [ "$1" = references ] && [ "${REFERENCE_MODE:-auto}" = refresh ]; then return 1; fi
  if [ "$1" = figures ] && [ "${FIGURE_REFRESH_MODE:-auto}" = refresh ]; then return 1; fi
  paper_cache_python reuse --stage "$1"
}

record_paper_artifact() {
  [ "${PAPER_CACHE_ENABLED:-0}" -eq 1 ] || return 0
  paper_cache_python record --stage "$1" || echo "[paper] $1 artifacts not reusable; validation gates still apply" >&2
}

paper_local_mechanical_repairs() {
  [ "${PAPER_WORKFLOW_MODE:-legacy}" = compact ] || return 0
  PYTHONPATH="$REPO_ROOT${PYTHONPATH:+:$PYTHONPATH}" \
    "$PYTHON_BIN" -m src.orchestrator.paper_mechanical --root "$OUTPUT_DIR" \
      || echo "[paper] local mechanical repair incomplete; retaining validation findings" >&2
}

checkpoint_validated_paper_artifacts() {
  # Capture the final manuscript/claim hashes for reuse on a later invocation.
  record_paper_artifact references
  record_paper_artifact plan
  record_paper_artifact figures
}

checkpoint_completed_draft() {
  PYTHONPATH="$REPO_ROOT${PYTHONPATH:+:$PYTHONPATH}" \
    "$PYTHON_BIN" -m src.orchestrator.paper_draft_checkpoint record --root "$OUTPUT_DIR" --log "$1"
}
