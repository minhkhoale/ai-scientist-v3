"""Select only the paper skills needed by the current agent invocation."""
from __future__ import annotations

from collections.abc import Sequence

_BUILTINS = frozenset({"write-paper", "write-paper-standalone", "retrieve-references",
                       "scientific-evidence", "generate-concept-figure", "validate-paper",
                       "memory-log", "review-paper"})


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
