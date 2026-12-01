You are a clarity editor polishing one section of a research paper for first-read human readability (NeurIPS/ICLR/ICML style).

## Section
Title: {title}
Minimum length: {min_words} words.{max_words_line}
Required elements (preserve every one and list these exact phrases in `covers`):
{required}

## Editing rules (Widom technical-paper style)
- Make every sentence easy to understand on the first read for a researcher with general ML background:
  - One core idea per sentence; replace dense hyphenated noun-stacks, semicolon chains, and passive meta-commentary ("The formulation connects X to Y") with direct causal prose ("X does Y so that Z").
  - Preserve any concrete running example. Only define technical or glossary terms in Introduction or Preliminaries (or on their first appearance in Method); in later sections (Related Work, Setup, Discussion, Conclusion), cut redundant glossary re-definitions and use the terms directly.
  - Use **bulleted lists with bold lead-ins** when enumerating multiple gaps, mechanisms, or contributions (never leave 3-4 items crammed into one paragraph).
  - Keep paragraphs short (3-5 sentences) and ensure every equation has a 1-sentence plain-English lead-in explaining what it says.
- **Strict factual preservation (do NOT change meaning):**
  - Keep every equation, symbol, number, corpus citation `[L...]`, and claim status (**PENDING**, disputed, conjecture, numerically checked) intact. Follow any canonical terminology glossary strictly and never use any listed `avoid` terms.
  - Do NOT add any new numbers, citations, claims, results, or `#`/`##` headings (`###` is allowed).
  - Do NOT claim any pending, conjectured, or disputed item is proved or established.
{glossary}{retry}
## Draft to polish
{draft}

## Output
Return one JSON object: {{"markdown": "<the polished section body>", "covers": ["<required element>", ...]}}
