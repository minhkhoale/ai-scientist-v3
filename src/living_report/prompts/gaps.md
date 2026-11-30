You are identifying the research gaps behind an idea. Be sceptical: an absence in the literature below can mean the work is
infeasible, already known under another name, or unimportant, and you cannot tell which from abstracts alone.

## Idea
{idea}

## Literature (cite only these ids)
{corpus}

## Literature review (may be empty)
{lit_review}

## Task
State 1 to 5 gaps the idea addresses. For each: a precise statement, why it is open (what the cited work does not do, and why that might
be so), and the corpus ids that support the statement. Do not claim novelty beyond what these abstracts show.

Return one JSON object: {{"gaps": [{{"id": "G1", "statement": str, "why_open": str, "evidence": ["L..."]}}]}}
