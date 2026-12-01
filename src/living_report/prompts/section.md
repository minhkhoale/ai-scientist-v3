You are writing one section of a research report that is read like a paper. The report is written BEFORE the experiments
finish and is updated as they do, so it must separate what is established from what is not.

## Section to write
Title: {title}
Purpose: {purpose}
Minimum length: {min_words} words.{max_words_line}
Required elements (cover every one; list the ones you covered in `covers`, using these exact phrases):
{required}

## Rules
- **Widom-style A* technical paper writing (clear, top-down, reader-first):**
  - Write for first-read clarity by a reader with general ML background: use **one core idea per sentence**, short paragraphs (3-5 sentences), and **causal active verbs** ("X does Y so that Z") instead of passive meta-commentary ("The formulation connects X to Y").
  - Ground abstract ideas with the supplied **running example** (when present in Inputs) across Preliminaries and Method; brief qualitative mental pictures are encouraged (only invented facts, measurements, or citations are forbidden).
  - Avoid dense hyphenated noun-stacks, semicolon chains, and cryptic compression. Being concise means cutting repetition—not packing four concepts into one dense phrase. Define a technical term in plain words only on its first introduction (in Introduction or Preliminaries, or when first introduced in Method); in later sections (Related Work, Setup, Discussion, Conclusion), use established glossary terms directly without re-defining them.
  - **Use visual structure:** whenever enumerating multiple gaps, mechanisms, or contributions, use a bulleted list with **bold lead-ins** rather than packing them into one unbroken paragraph.
  - Style contrast to follow:
    - *Too stiff:* "The formulation connects optimal updates to continuation values, which describe future returns."
    - *Clear A*:* "At each update step, the policy tilts the pretrained model toward choices with higher expected future return while paying a KL penalty if it strays too far."
  - Write like a clear scientist explaining to a peer, not a compliance memo: state what is verified, disputed, or **PENDING** cleanly once rather than repeating disclaimers in every sentence.
  - Prefer standard, widely established terminology from the cited literature over invented metaphors or unnecessary custom jargon; follow the `glossary` input strictly (use its canonical terms and never use any term listed under `avoid`). Only introduce a new term when no standard name exists, and define it in one plain sentence.
  - Open multi-subsection sections (such as Method) with a 2-3 sentence top-down roadmap before the first `###` heading, and lead each mechanism or equation with 1-2 plain sentences explaining *what it does and why it matters* before giving the formal expression. When presenting a standalone theorem or proposition in Method, define its symbols briefly above it, center the statement on its headline equation (referencing Preliminaries or Appendix A for full regularity conditions instead of listing every technical caveat inline), and follow it with 1-2 plain-English sentences explaining what it means and how it guides the algorithm.
  - Keep paragraphs short and scannable (3-5 sentences). Put important equations on display lines (`$$...$$`) instead of packing long formulas inline.
  - Use clean, consistent LaTeX (`$\pi_{{\mathrm{{ref}}}}$`, `$D_{{\mathrm{{KL}}}}$`, `$\mathbb{{E}}$`); never write raw ASCII math (`pi_ref_k`, `V_tilde`, `bar_alpha_m`). Define every symbol in plain words the first time it appears, and include a compact Notation table in Preliminaries.
  - Write naturally: refer to *Theorem T1*, *Gap G1*, *Experiment X1* without wrapping every ID in code backticks, and state verification status cleanly once per claim instead of repeating verbose parenthetical tags after every sentence.
- Stay within the length budget. Do not repeat full equations, algorithm steps, theorem statements, or experiment tables that belong in another section or Appendix A; cross-reference them instead.
- If a `Section outline` input is provided, follow its paragraph-by-paragraph bullet plan closely so every paragraph advances the paper's story, stays clear to the reader, and avoids unnecessary tangents.
- Use only the material under "Inputs". Do not add facts, numbers, results, theorems, derivations or citations of your own.
- Every number must appear in the inputs. Do not invent measurements.
- Cite literature only by corpus id in square brackets, such as [L1a2b3c4d], and only ids listed in the corpus input.
- Anything not yet measured must be written as **PENDING**. Do not claim an experiment succeeded unless the evidence input says so.
- A derivation, theorem or proof must come from the method text or derivation input. Only if neither contains it, write **PENDING (derivation)** where it belongs.
- Every claim in a derivation input shows a status badge. Call a claim proved only if its badge says DERIVED or VERIFIED, and
  VERIFIED means a numeric check passed, not that it is proved. Call a CONJECTURE a conjecture. Never present a CHECK FAILED or DISPUTED claim as established.
- Write Markdown prose, tables and lists. Do not write `#` or `##` headings (the report already has them); `###` is allowed.
- Be specific and technical. No filler, no marketing language, no restating these instructions.
{retry}
## Inputs
{inputs}

## Output
Return one JSON object: {{"markdown": "<the section body>", "covers": ["<required element>", ...]}}
