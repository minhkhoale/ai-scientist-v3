"""Select only the paper skills needed by the current agent invocation."""
from __future__ import annotations

from collections.abc import Sequence

_BUILTINS = frozenset({"write-paper", "write-paper-standalone", "retrieve-references",
                       "scientific-evidence", "generate-concept-figure", "validate-paper",
                       "memory-log", "review-paper"})


def compact_writer_skill(skill_name: str, stage: str, rendered_skill: str) -> str:
    """Replace the full writer manual with the stage contract in compact mode."""
    if skill_name not in {"write-paper", "write-paper-standalone"}:
        return rendered_skill
    if stage == "paper":
        instructions = """# Compact paper drafting

Expand `paper_expanded_outline.json` into `paper.tex`, section by section. Read the frozen plan,
outline, style notes, venue brief, and `paper_workflow_requirements.md`. Read only evidence entries
referenced by the outline. Preserve its claims, qualifications, values, and citations; add no
technical claims or unnecessary notation. Follow the requested venue, template, author block, and
required sections; keep notation minimal. Use only planned figures and available evidence. Write
`claims_grounding.json` and `figure_manifest.json` when figures are used. In edit mode, preserve
required author and scope artifacts. Do not run experiments, compile, validate, or start repair
loops; the host handles those steps.
"""
    elif stage.startswith("paper_figure_quality"):
        instructions = """# Compact figure repair

Use the current figure feedback and approved outline. Change only the implicated figure or its
caption/placement. Do not add claims or alter unrelated manuscript sections. Preserve provenance
and required artifacts. The host recompiles and validates the result.
"""
    elif stage.startswith("paper_repair"):
        instructions = """# Compact paper repair

Read `paper_repair_context.json` and fix only its listed findings in the implicated sections or
artifacts. Use the matching approved outline bullets and evidence included in that packet. Preserve
scientific meaning, citations, author metadata, and unrelated content. Do not redo technical review,
read the full evidence bundle, run experiments, compile, or validate; the host owns those checks.
"""
    else:
        return rendered_skill
    header, separator, _ = rendered_skill.partition("\n---\n")
    if not separator:
        return instructions
    return f"{header}{separator}\n{instructions}"


def compact_evidence_skill(skill_name: str, stage: str, rendered_skill: str) -> str:
    """Keep evidence guidance relevant to the current compact paper stage."""
    if skill_name != "scientific-evidence":
        return rendered_skill
    if not (
        stage.startswith(("paper_plan", "paper_strategy", "paper_outline"))
        or stage == "paper"
        or stage.startswith(("paper_repair", "paper_figure_quality", "posthoc_ranking"))
    ):
        return rendered_skill
    if stage.startswith("paper_outline_repair"):
        instructions = """# Compact outline repair evidence guidance

Use the listed review findings and only their linked evidence entries. Preserve the plan's claims,
source IDs, and citations outside the reported issues. Do not introduce claims, run experiments,
create evidence artifacts, or invoke the bundle verifier; the host validates the repaired outline.
"""
    elif stage.startswith("paper_outline"):
        instructions = """# Compact outline evidence guidance

Check each outline claim against its listed source IDs and citation keys. Read only the linked
evidence entries needed to verify the finding. Preserve failed outcomes, uncertainty, and post-hoc
status. Use existing IDs; do not create evidence artifacts, run experiments, or invoke the bundle
verifier. The host validates the outline contract.
"""
    else:
        instructions = """# Compact evidence guidance

Use only source IDs and citations approved in the plan and expanded outline. Read only the linked
evidence needed for the current task. Keep `@evidence[[...]]` links beside quantitative claims and
preserve figure provenance when editing figures. Do not create a new evidence bundle or run the
verifier; the host validates required artifacts.
"""
    header, separator, _ = rendered_skill.partition("\n---\n")
    if not separator:
        return instructions
    return f"{header}{separator}\n{instructions}"


def skills_for_paper_stage(stage: str, selected: Sequence[str], *, include_review: bool = False) -> tuple[str, ...]:
    """Preserve explicit domain/custom skills; narrow known orchestration skills.

    The host owns compilation and validation in compact mode. Unknown stages
    retain all requested skills rather than guessing their requirements.
    """
    if stage.startswith("paper_review") and "editorial" in stage:
        return ()
    writers = tuple(skill for skill in selected if skill.startswith("write-paper"))
    needed: tuple[str, ...]
    if "reference" in stage or stage == "postdraft_citation_weave":
        needed = ("retrieve-references", "scientific-evidence")
        if stage == "postdraft_citation_weave":
            needed += writers
    elif stage.startswith("paper_plan") or stage.startswith("paper_strategy") or stage.startswith("posthoc_ranking"):
        needed = ("scientific-evidence",)
    elif "evidence_audit" in stage:
        needed = ("scientific-evidence",)
    elif stage.startswith("paper_outline_review"):
        needed = ("scientific-evidence",)
    elif stage.startswith("paper_outline_repair"):
        needed = ("scientific-evidence",)
    elif stage.startswith("paper_review"):
        needed = ("review-paper", "scientific-evidence")
    elif stage == "paper" or stage.startswith("paper_repair") or stage.startswith("paper_figure_quality"):
        needed = (*writers, "scientific-evidence")
        if stage == "paper" or stage.startswith("paper_figure_quality"):
            needed += ("generate-concept-figure",)
    else:
        return tuple(dict.fromkeys((*selected, *(("review-paper",) if include_review else ()))))
    # A selected built-in is never silently added, except the explicitly enabled reviewer.
    allowed = set(selected) | ({"review-paper"} if include_review else set())
    custom = tuple(skill for skill in selected if skill not in _BUILTINS)
    return tuple(dict.fromkeys((*[skill for skill in needed if skill in allowed], *custom)))
