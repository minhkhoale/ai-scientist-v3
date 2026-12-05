#!/usr/bin/env python3
"""Deterministic layout, overflow, and rendered-page visual geometry checker.

Checks:
1. LaTeX log (`<base>.log`) for Overfull \\hbox (> max_hbox_pt) and Overfull \\vbox (> max_vbox_pt).
2. Rendered PDF pages (`pdftoppm -png -r 150` + Pillow) for:
   - Margin ink encroachment (clipped tables, figures, equations, or TikZ drawings).
   - Sparse / severely underfilled body pages.
   - Emits `rendered_pages/page-XX.png` and `layout_report.json` for visual inspection
     by the writer, repair, and review agents.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image

OVERFULL_HBOX_RE = re.compile(
    r"Overfull \\hbox \((?P<pt>[0-9.]+)pt too wide\)[^\n]*?(?:at lines? (?P<lines>[0-9-]+))"
)
OVERFULL_VBOX_RE = re.compile(
    r"Overfull \\vbox \((?P<pt>[0-9.]+)pt too high\)[^\n]*?(?:at lines? (?P<lines>[0-9-]+))"
)


def parse_log_overflows(log_path: Path, max_hbox_pt: float, max_vbox_pt: float) -> dict:
    """Extract Overfull hbox/vbox diagnostics from a LaTeX .log file."""
    if not log_path.is_file():
        return {"log_found": False, "hbox": [], "vbox": [], "hard_errors": []}

    text = log_path.read_text(encoding="utf-8", errors="replace")
    hbox_all = []
    vbox_all = []
    hard_errors = []

    for m in OVERFULL_HBOX_RE.finditer(text):
        pt = float(m.group("pt"))
        lines = m.group("lines") or "unknown"
        entry = {"pt": pt, "lines": lines, "raw": m.group(0).strip()}
        hbox_all.append(entry)
        if pt > max_hbox_pt:
            hard_errors.append(
                f"Overfull \\hbox ({pt:.1f}pt > {max_hbox_pt:.0f}pt) at line(s) {lines}: "
                "wrap wide tables in \\resizebox{\\columnwidth}{!}{...} / table*, "
                "use tabularx, or break long equations."
            )

    for m in OVERFULL_VBOX_RE.finditer(text):
        pt = float(m.group("pt"))
        lines = m.group("lines") or "unknown"
        entry = {"pt": pt, "lines": lines, "raw": m.group(0).strip()}
        vbox_all.append(entry)
        if pt > max_vbox_pt:
            hard_errors.append(
                f"Overfull \\vbox ({pt:.1f}pt > {max_vbox_pt:.0f}pt) at line(s) {lines}: "
                "reduce float/figure height or loosen vertical spacing."
            )

    return {
        "log_found": True,
        "hbox_count": len(hbox_all),
        "vbox_count": len(vbox_all),
        "max_hbox_pt": max((x["pt"] for x in hbox_all), default=0.0),
        "max_vbox_pt": max((x["pt"] for x in vbox_all), default=0.0),
        "hbox": hbox_all,
        "vbox": vbox_all,
        "hard_errors": hard_errors,
    }


def render_and_inspect_pages(pdf_path: Path, out_dir: Path, margin_frac: float = 0.045) -> dict:
    """Render PDF pages to PNG and inspect margin encroachment & ink density."""
    if not pdf_path.is_file() or shutil.which("pdftoppm") is None:
        return {"rendered": False, "pages": [], "warnings": [], "hard_errors": []}

    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    prefix = out_dir / "page"
    subprocess.run(
        ["pdftoppm", "-png", "-r", "150", str(pdf_path), str(prefix)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    pngs = sorted(out_dir.glob("page-*.png"))
    pages_info = []
    warnings = []
    hard_errors = []

    for idx, png in enumerate(pngs, start=1):
        with Image.open(png).convert("L") as img:
            w, h = img.size
            pixels = img.load()
            if pixels is None:
                raise ValueError(f"could not access pixels in {png}")
            # Ink threshold (< 235 grayscale)
            left_x = int(w * margin_frac)
            right_x = int(w * (1.0 - margin_frac))
            top_y = int(h * 0.04)
            bot_y = int(h * 0.96)

            left_ink = 0
            right_ink = 0
            total_ink = 0
            # Sample every 2 pixels for fast, accurate check
            step = 2
            total_samples = 0
            for y in range(top_y, bot_y, step):
                for x in range(0, w, step):
                    total_samples += 1
                    pixel = pixels[x, y]
                    if isinstance(pixel, int) and pixel < 235:
                        total_ink += 1
                        if x < left_x:
                            left_ink += 1
                        elif x > right_x:
                            right_ink += 1

            ink_ratio = total_ink / max(1, total_samples)
            page_rec = {
                "page": idx,
                "image": str(png),
                "width_px": w,
                "height_px": h,
                "ink_ratio": round(ink_ratio, 4),
                "left_margin_ink_px": left_ink,
                "right_margin_ink_px": right_ink,
            }
            pages_info.append(page_rec)

            # Significant ink in the extreme outer 4.5% margin indicates clipping/overflow
            if right_ink > 40 or left_ink > 40:
                hard_errors.append(
                    f"Page {idx} ({png.name}): visual margin overflow detected "
                    f"(left_margin_ink={left_ink}, right_margin_ink={right_ink} sampled px). "
                    "Inspect the rendered PNG and shrink/wrap overflowing tables or figures."
                )
            elif ink_ratio < 0.025 and idx < len(pngs):
                warnings.append(
                    f"Page {idx} ({png.name}): very sparse page (ink_ratio={ink_ratio:.3f}); "
                    "check for awkward float breaks or excessive whitespace."
                )

    return {
        "rendered": True,
        "page_count": len(pngs),
        "rendered_dir": str(out_dir),
        "pages": pages_info,
        "warnings": warnings,
        "hard_errors": hard_errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate LaTeX layout, overflows, and rendered pages.")
    parser.add_argument("--pdf", required=True, help="Path to compiled paper.pdf")
    parser.add_argument("--log", default=None, help="Path to LaTeX .log file (defaults to <pdf>.log)")
    parser.add_argument("--max-hbox-pt", type=float, default=10.0, help="Hard fail threshold for Overfull hbox (pt)")
    parser.add_argument("--max-vbox-pt", type=float, default=12.0, help="Hard fail threshold for Overfull vbox (pt)")
    parser.add_argument("--report", default=None, help="Output JSON report path (default: <dir>/layout_report.json)")
    parser.add_argument("--warn-only", action="store_true", help="Report issues without exiting non-zero")
    args = parser.parse_args()

    pdf_path = Path(args.pdf).resolve()
    log_path = Path(args.log).resolve() if args.log else pdf_path.with_suffix(".log")
    report_path = Path(args.report).resolve() if args.report else pdf_path.parent / "layout_report.json"
    rendered_dir = pdf_path.parent / "rendered_pages"

    log_res = parse_log_overflows(log_path, args.max_hbox_pt, args.max_vbox_pt)
    vis_res = render_and_inspect_pages(pdf_path, rendered_dir)

    hard_errors = log_res["hard_errors"] + vis_res["hard_errors"]
    report = {
        "ok": len(hard_errors) == 0,
        "pdf": str(pdf_path),
        "log": str(log_path),
        "thresholds": {"max_hbox_pt": args.max_hbox_pt, "max_vbox_pt": args.max_vbox_pt},
        "log_overflows": log_res,
        "visual_inspection": vis_res,
        "hard_errors": hard_errors,
        "warnings": vis_res["warnings"],
    }
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    if hard_errors:
        print(f"[validate_layout] FAILED ({len(hard_errors)} layout/overflow error(s)) — report: {report_path}", file=sys.stderr)
        for err in hard_errors:
            print(f"  - {err}", file=sys.stderr)
        return 0 if args.warn_only else 1

    print(
        f"[validate_layout] OK (max_hbox={log_res.get('max_hbox_pt', 0.0):.1f}pt, "
        f"pages={vis_res.get('page_count', 0)}, rendered_dir={rendered_dir})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
