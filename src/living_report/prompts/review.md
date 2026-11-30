You are reviewing a draft research report against its outline. You did not write it. Read it as a sceptical referee.

## Outline
{outline}

## Draft
{draft}

## Task
List what is shallow, unsupported, inconsistent, missing a required element, or claims more than the evidence allows. Also flag
notation collisions, undefined symbols, raw ASCII math, unnecessary custom jargon where a standard literature term exists, or dense
over-compressed prose (hyphenated noun-stacks, unexplained shorthand, or formulas without plain intuition). Check that PENDING items
are not described as results. Do not rewrite anything.

Return one JSON object: {{"verdict": "ok" or "revise", "issues": [{{"section": "<section id>", "severity": "major" or "minor", "problem": "<one specific sentence>"}}]}}
