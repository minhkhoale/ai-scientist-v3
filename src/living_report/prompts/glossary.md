You are extracting a canonical terminology glossary for a research paper from its literature corpus and idea brief.

## Rules
- Choose 6 to 12 core concepts central to the idea and assign each one the **exact, most popular term used in the cited literature corpus** (e.g., standard names appearing in the paper titles and abstracts below).
- Never invent abstract metaphors or bespoke jargon when the corpus papers already have a standard name.
- For each term, give a one-sentence plain-English `meaning` and an `avoid` list of 0 to 4 non-standard synonyms or drift phrases that writers should NOT substitute for it (only list specific jargon/synonyms—never list common everyday English words).
- If the idea brief explicitly states preferred terminology, respect it.

## Idea
{idea}

## Literature corpus
{corpus}

## Output
Return one JSON object:
{{"glossary": [{{"term": str, "meaning": str, "avoid": [str]}}]}}
