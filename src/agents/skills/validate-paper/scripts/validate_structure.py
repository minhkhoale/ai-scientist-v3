#!/usr/bin/env python3
"""Deterministic conference paper structure, readability, and style linter.

Checks a LaTeX manuscript (`paper.tex` / `main.tex`) for common AI-writing defects:
1. Required conference sections (Introduction, Related Work, Limitations/Conclusion, Impact Statement for ICML).
2. Section-balance skew (single main section > 55% of body words; Conclusion > 20%).
3. Pipeline / workspace meta-commentary leaks in main body ("supplied workspace", "the REPORT", etc.).
4. Internal preregistration / lab codes (C1-C5, E1b, X1-X3, T1-T3) leaked into main body outside Appendix.
5. Hardcoded unref'd section/table numbers ("Section 4", "Table 7") instead of \\ref{...} / \\Cref{...}.
6. Experimental numbers leaked inside formal \\begin{definition} blocks.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

META_LEAK_RE = re.compile(
    r"\b(supplied workspace|supplied manuscript|transcribed from the supplied|the REPORT|review notes|available material|input analysis|supplied aggregate)\b",
    re.I,
)
INTERNAL_CODE_RE = re.compile(r"(?<![A-Za-z0-9])(C[1-5]|E1b?|E2'?|E3|E4|X[1-3]|T[1-3])(?![A-Za-z0-9])")
HARDCODED_REF_RE = re.compile(r"\b(?:Section|Table|Figure)\s+[0-9]+\b")
SEC_RE = re.compile(r"\\section\*?\{([^}]+)\}")
DEF_BLOCK_RE = re.compile(r"\\begin\{definition\}(.*?)\\end\{definition\}", re.S)


def strip_tex_for_words(text: str) -> int:
    cleaned = re.sub(r"%[^\n]*", "", text)
    cleaned = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?(?:\{[^}]*\})?", " ", cleaned)
    return len(re.findall(r"\b[A-Za-z]{2,}\b", cleaned))


def lint_manuscript(tex_path: Path, venue: str = "icml") -> dict:
    raw = tex_path.read_text(encoding="utf-8", errors="replace")
    body = raw.split(r"\appendix", 1)[0]
    body_pre_bib = re.split(r"\\bibliography\{|\\begin\{thebibliography\}", body, maxsplit=1)[0]

    sections = SEC_RE.findall(body)
    sec_lower = [s.lower() for s in sections]

    hard_errors: list[str] = []
    warnings: list[str] = []

    # 1. Required conference sections
    if not any("introduction" in s for s in sec_lower):
        hard_errors.append("Missing required section: Introduction")
    if not any("related work" in s for s in sec_lower):
        hard_errors.append("Missing required section: Related Work")
    if not any("conclusion" in s or "discussion" in s for s in sec_lower):
        hard_errors.append("Missing required section: Conclusion / Limitations")
    if venue.lower() == "icml" and not any("impact statement" in s for s in sec_lower):
        hard_errors.append("Missing required ICML section: Impact Statement")

    # 2. Section balance check
    sec_matches = list(SEC_RE.finditer(body_pre_bib))
    sec_words: list[dict] = []
    total_body_words = 0
    for i, m in enumerate(sec_matches):
        name = m.group(1)
        if "impact statement" in name.lower():
            continue
        start = m.end()
        end = sec_matches[i + 1].start() if i + 1 < len(sec_matches) else len(body_pre_bib)
        w = strip_tex_for_words(body_pre_bib[start:end])
        sec_words.append({"section": name, "words": w})
        total_body_words += w

    for item in sec_words:
        frac = item["words"] / max(1, total_body_words)
        item["fraction"] = round(frac, 3)
        if frac > 0.58:
            warnings.append(
                f"Section '{item['section']}' accounts for {frac:.0%} of main body ({item['words']}/{total_body_words} words); "
                "consider moving secondary tables/prose to Appendix."
            )
        if ("conclusion" in item["section"].lower() or "limitation" in item["section"].lower()) and frac > 0.22:
            warnings.append(
                f"Section '{item['section']}' is overly long ({frac:.0%} of main body); tighten to 2-4 crisp paragraphs."
            )

    # 3. Pipeline / workspace meta-commentary leaks
    meta_hits = sorted({m.group(0) for m in META_LEAK_RE.finditer(body_pre_bib)})
    if meta_hits:
        hard_errors.append(f"Pipeline/workspace meta-commentary leaked into main text: {meta_hits}")

    # 4. Internal experiment code leaks in main body
    code_hits = sorted({m.group(1) for m in INTERNAL_CODE_RE.finditer(body_pre_bib)})
    if code_hits:
        warnings.append(
            f"Internal experiment codes found in main text ({code_hits}); prefer plain ICML names in main body and map IDs in Appendix."
        )

    # 5. Hardcoded Section/Table/Figure numbers instead of \ref
    hard_refs = sorted({m.group(0) for m in HARDCODED_REF_RE.finditer(body_pre_bib)})
    if hard_refs:
        warnings.append(f"Hardcoded cross-references found ({hard_refs}); use \\ref{{...}} or \\Cref{{...}} instead.")

    # 6. Experimental decimals leaked inside formal \begin{definition}
    for idx, dm in enumerate(DEF_BLOCK_RE.finditer(body_pre_bib), 1):
        if re.search(r"\b0?\.\d{2,3}\b", dm.group(1)):
            warnings.append(
                f"Definition #{idx} contains decimal empirical numbers; keep formal definitions purely mathematical."
            )

    # 7. Explicit contribution bullets in Introduction
    intro_m = re.search(r"\\section\*?\{[^}]*Introduction[^}]*\}(.*?)(?=\\section\*?\{)", body_pre_bib, re.S | re.I)
    if intro_m and not re.search(r"\\begin\{(itemize|enumerate)\}", intro_m.group(1)):
        warnings.append("Introduction has no explicit itemize/enumerate contribution list.")

    # 8. Abstract defensive ending & non-scalable microtype font hazards
    ab_m = re.search(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", body_pre_bib, re.S)
    if ab_m:
        ab_txt = ab_m.group(1)
        if re.search(r"(?:unavailable|make no .* claim)\.\s*$", ab_txt.strip(), re.I):
            warnings.append("Abstract ends on a defensive disclaimer rather than concrete empirical payoff.")
        if r"\texttt{" in ab_txt and r"\usepackage{microtype}" in raw:
            warnings.append("Abstract uses \\texttt{...} with microtype, which can fail font expansion on TinyTeX.")
    if re.search(r"\\textbf\{[^}]*\\S", body_pre_bib) and r"\usepackage{microtype}" in raw:
        hard_errors.append("Found \\S inside \\textbf{...} with microtype (causes pdfTeX non-scalable font crash); use 'Section~\\ref{...}'.")

    # 9. Appendix organization & proof hygiene
    if r"\appendix" in raw:
        app_txt = raw.split(r"\appendix", 1)[1]
        app_secs = SEC_RE.findall(app_txt)
        app_subs = re.findall(r"\\subsection\*?\{([^}]+)\}", app_txt)
        if len(app_secs) == 1 and len(app_subs) >= 5:
            warnings.append(
                f"Appendix dumps all {len(app_subs)} subsections under a single section '{app_secs[0]}'; "
                "split into top-level Appendix A (Proofs), B (Reproducibility/Ledger), C (Ablations)."
            )
        if any("proof" in s.lower() for s in app_secs + app_subs) and r"\begin{proof}" not in app_txt:
            warnings.append("Appendix contains proof sections without explicit \\begin{proof}...\\end{proof} environments.")

    return {
        "ok": len(hard_errors) == 0,
        "tex": str(tex_path),
        "venue": venue,
        "sections": sections,
        "section_balance": sec_words,
        "total_body_words": total_body_words,
        "hard_errors": hard_errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Lint conference paper structure, readability, and jargon leaks.")
    parser.add_argument("--tex", required=True, help="Path to paper.tex")
    parser.add_argument("--venue", default="icml", help="Target venue (default: icml)")
    parser.add_argument("--report", default=None, help="Output JSON report path")
    parser.add_argument("--warn-only", action="store_true", help="Exit 0 even on hard errors")
    args = parser.parse_args()

    tex_path = Path(args.tex).resolve()
    report_path = Path(args.report).resolve() if args.report else tex_path.parent / "structure_report.json"
    res = lint_manuscript(tex_path, venue=args.venue)
    report_path.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")

    if res["hard_errors"]:
        print(f"[validate_structure] FAILED ({len(res['hard_errors'])} error(s), {len(res['warnings'])} warning(s)) — {report_path}", file=sys.stderr)
        for e in res["hard_errors"]:
            print(f"  ERROR: {e}", file=sys.stderr)
        for w in res["warnings"]:
            print(f"  WARN:  {w}", file=sys.stderr)
        return 0 if args.warn_only else 1

    print(
        f"[validate_structure] OK ({len(res['sections'])} sections, {res['total_body_words']} body words, "
        f"{len(res['warnings'])} warning(s))"
    )
    for w in res["warnings"]:
        print(f"  WARN:  {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
