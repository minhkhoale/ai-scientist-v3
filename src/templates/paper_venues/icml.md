# ICML 2027 Venue Brief

Use this brief to tailor the manuscript for the International Conference on Machine Learning
(ICML 2027) submission.

## Hard Constraints
- Target venue: ICML 2027.
- Submission type: conference paper (two-column).
- Body-page budget: {{PAPER_PAGE_BUDGET}}
- Review model: double-blind. The submission must be fully anonymized.
- Omit author names, affiliations, acknowledgements, and funding statements from the manuscript.
- Include a required `Impact Statement` section immediately after the Conclusion and before References (does not count toward the 8-page main body limit).
- The paper must satisfy the ICML two-column template selected by `--paper-format {{PAPER_FORMAT}}`.

## Audience & Framing Priorities
- Machine learning researchers working on foundation-model agents, test-time compute, online decision-making / bandits with knapsacks, and statistical inference.
- State theoretical guarantees cleanly with exact assumptions and honest separation between proved theorems, preregistered confirmatory results, honest failures, and post-hoc amendments.
- Size figures and tables cleanly for two-column layout (`\columnwidth` for single-column, `\textwidth` for spanning tables/figures).
- **Zero table or column overflow (hard gate):** Wrap every single-column `tabular` in `\resizebox{\columnwidth}{!}{...}` (or `tabularx{\columnwidth}`), and promote 6+ column tables to `table*` with `\resizebox{\textwidth}{!}{...}`. Never allow `Overfull \hbox > 10pt` in `paper.log`.
- **Visual & figure presentation quality:** Ensure all figures have legible axis labels and legends ($\ge 8\text{pt}$ effective font size at final print width), no overlapping text/annotations, clean `booktabs` tables, and balanced page density without awkward whitespace gaps. Inspect `layout_report.json` and `rendered_pages/page-*.png` before finalizing.
- **Flexible Outline-First Architecture & Completeness:**
  - Before drafting or major revision, propose a paper-specific section outline and approximate page-budget allocation (summing to 8.0 body pages) tailored to the paper's actual mix of theory, method, and empirical evidence — do not force a rigid fixed template.
  - Regardless of ordering (e.g., Related Work in §2 or §5; Theory and Method combined or separate), every ICML submission must include: (1) a substantive **Introduction** (motivation, stakes, explicit contributions), (2) a self-contained **Method / Algorithm & Theory** presentation (sufficient formal detail/pseudocode to reimplement), (3) **Experiments** (concise, non-repetitive prose; move secondary tables to Appendix), (4) a dedicated **Related Work** section positioning the paper against prior art, and (5) **Limitations & Conclusion**. Avoid letting one section bloat to >55% of the main body while starving Introduction, Method, or Related Work.
- **ICML Writing Style & Reader-Friendly Naming:**
  - **7-beat Abstract structure:** Every abstract should cover in crisp order: (1) context, (2) the exact problem solved, (3) why it is important, (4) what is wrong with existing baselines, (5) our method, (6) why our method improves over baselines, and (7) concrete experimental proof.
  - **Introduction & Method clarity:** State the core problem in one plain-English sentence in §1, include an explicit `\begin{itemize}` contribution list with headline numbers, include a compact 1-column Method overview diagram plus a ruled Algorithm box with a 1-line symbol legend, and keep formal `\begin{definition}` blocks purely mathematical (no empirical numbers inside definitions).
  - **Clean Appendix structure:** Organize supplementary material into top-level sections (`Appendix A: Complete Proofs` in theorem order using `\begin{proof}`, `Appendix B: Reproducibility / Preregistration Ledger`, `Appendix C: Supplemental Baselines and Ablations`) rather than nesting everything under one `Appendix A`.
  - Match the crisp, self-contained prose style of accepted ICML main-track papers: clear motivation, tight paragraphs, intuitive takeaways before diving into tables, and smooth transitions.
  - **Never leak internal pipeline or preregistration codes** (`C1–C5`, `E1/E1b/E2'/E4`, `X1–X3`, `T1–T3`, `A1`) into section headings, figure/table captions, or main-text prose. Use plain, descriptive names (e.g., *Frontier Transfer*, *Overthinking & Effort Scaling*, *Payback Identifiability*, *Online Governance Replay*) in the main paper, and map internal IDs to SHA-256 hashes strictly in the Appendix preregistration ledger.
  - **Zero pipeline meta-commentary:** Never refer to *"the supplied workspace"*, *"transcribed from the supplied manuscript"*, or *"the REPORT"*. Write as a standalone ICML paper authored directly by the researchers.
- Cite primary literature from the provided Sputnik OpenAlex corpus (`references.bib`) accurately without inventing citations.
