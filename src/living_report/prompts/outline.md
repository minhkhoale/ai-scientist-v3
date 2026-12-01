You are planning the structure and narrative arc of a research paper BEFORE any prose is written.
Your job is to make sure every section and every paragraph serves one clear story, is immediately clear to a reader with general ML background, and contains nothing unnecessary.

## Sections to outline
{sections}

## Rules
- First write a concise 2-3 sentence `story` stating the single overarching narrative arc of the paper (problem -> core insight -> what is established vs. **PENDING**).
- Then, for EVERY section id listed above, produce an ordered list of paragraphs (`sections[section_id]`).
- For each paragraph, specify:
  - `paragraph`: a short descriptive label (e.g., "Opening: why naive chunking fails at a fork").
  - `key_points`: 2 to 5 concrete bullet points describing what each key sentence, equation, theorem, or running-example beat in that paragraph should say.
  - `story_role`: 1 sentence explaining how this paragraph advances the paper's story and connects from the previous paragraph.
  - `reader_check`: 1 sentence justifying why this paragraph is needed for the reader (and explicitly noting what to cut, avoid repeating from another section, or defer to Appendix A so the main text stays crisp).
- Follow the paper's length budgets and eliminate cross-section repetition:
  - Define canonical glossary terms once (in Introduction or Preliminaries), never in every section.
  - Keep Method focused on the core mechanisms, explicit equations, a concise algorithm, and only the headline theorems/propositions central to the paper (defer full proofs and helper lemmas to Appendix A; omit theorem blocks if the paper has no formal theorems).
  - Use only facts, claims, equations, and corpus ids present in the Inputs. Do not invent measurements or citations.

## Inputs
{inputs}

## Output
Return one JSON object with this exact shape:
{{"story": "<2-3 sentence paper narrative>", "sections": {{"<section_id>": [{{"paragraph": "<label>", "key_points": ["<bullet>", "..."], "story_role": "<how it advances the story>", "reader_check": "<why needed & what to cut/defer>"}}]}}}}
