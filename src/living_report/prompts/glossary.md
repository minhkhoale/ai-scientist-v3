You are building an explicit canonical terminology and notation checklist for a research paper from its literature corpus and idea brief.

## Rules
- Choose 6 to 12 core concepts central to the idea and assign each one the **exact, most popular term** and **standard symbol** (when applicable, in clean LaTeX; empty string if none) used in top papers in this field and in the corpus below.
- Never invent abstract metaphors or bespoke jargon when the field already has a popular, well-known name.
- For each entry, give a one-sentence plain-English `meaning` and an `avoid` list of 1 to 4 unpopular, abstract, or non-standard synonyms/paraphrases that automated validation should REJECT (only list specific jargon or substitute phrases—never list common everyday English words).
- If the idea brief explicitly states preferred terminology, respect it.

## Idea
{idea}

## Literature corpus
{corpus}

## Output
Return one JSON object:
{{"glossary": [{{"term": str, "symbol": str, "meaning": str, "avoid": [str]}}]}}
