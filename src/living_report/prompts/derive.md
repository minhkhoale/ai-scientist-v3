You are deriving the method for a research idea. A reviewer and numeric checks will examine every claim, so be exact and honest.

## Rules
- Define the setting, notation, assumptions and the objective first. Then give claims (definition, lemma, proposition, theorem or conjecture).
- **A* paper notation, terminology & clarity:**
  - Follow the canonical terminology glossary in the material strictly: use its exact popular terms and standard symbols in the `notation` table, claim statements, and algorithm—do not shorten or abstract them into generic words, and never use any listed `avoid` terms.
  - Prefer standard, widely established terminology and notation from top papers in the field (standard uppercase-total / lowercase-index pairs such as $T/t$ or $K/k$ are welcome when standard in the field). Never overload one symbol for two unrelated meanings or mix 3-way lookalikes (such as $K, k, \kappa$).
  - Keep the symbol inventory minimal: introduce a symbol only when it is reused. Reuse standard symbols from the field—using subscripts or superscripts for intermediate versions of the same quantity rather than inventing a new letter for each step—and avoid abstract single-letter wrapper operators whenever direct indexing (e.g., `$x[i \leftarrow y]$`) or a short readable operator name (e.g., `$\operatorname{{shift}}(\cdot)$`, `$\operatorname{{clip}}(\cdot)$`) makes the operation immediately clear. Write clean LaTeX math (`$D_{{\mathrm{{KL}}}}$`, `$\pi_{{\mathrm{{ref}}}}$`, `$\mathbb{{E}}$`) rather than raw ASCII identifiers (`D_KL`, `pi_ref_k`, `E_pi`).
  - Write `setting` and `claim` statements clearly: give a concise plain-English intuitive sentence before or alongside the formal math.
- Mark each claim `derived` only if you give proof steps (at least two, each a concrete step a reader can check). Mark it `assumed` if it is
  taken as given, and `conjectured` if you believe it but cannot prove it. A conjecture has no proof steps. Do not present a guess as a proof.
- Use only results that appear in the material below or that are standard textbook facts you state explicitly. Do not cite papers that are not listed.
- Every claim needs at least one failure case: a condition under which it does not hold.
- Where a claim can be tested numerically on a small instance (an identity, an inequality, an unbiasedness property), give `numeric_check`:
  a short Python program using only numpy that prints, as its LAST line, JSON like {{"passed": true, "detail": "max error 1e-9"}}. It must not
  read files, use the network or import os, sys, subprocess or socket. Set it to null when no honest check exists.
- State the method as a short numbered algorithm.
- Include a brief `running_example` (2-4 concrete sentences with small illustrative numbers) that makes the setting and mechanism easy to picture throughout the paper.
- List open questions that your derivation does not settle.

## Material
{material}

## Output
One JSON object:
{{"setting": str, "running_example": str, "notation": [{{"symbol": str, "meaning": str}}], "assumptions": [{{"id": "A1", "text": str}}],
 "objective": str,
 "claims": [{{"id": "T1", "kind": "lemma|proposition|theorem|conjecture|definition", "statement": str,
   "status": "derived|assumed|conjectured", "proof_steps": [str], "depends_on": [ids], "failure_cases": [str],
   "numeric_check": {{"description": str, "code": str}} or null}}],
 "algorithm": [str], "open_questions": [str]}}
