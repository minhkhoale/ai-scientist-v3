"""Local mechanical repairs never interpret document-provided commands."""

import json
import struct
import subprocess
import sys
import zlib

import pytest

from src.orchestrator import paper_mechanical as mechanical


def png_bytes():
    def chunk(kind, data):
        return (
            struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"\0\xff\0\0"))
        + chunk(b"IEND", b"")
    )


@pytest.fixture
def paper(tmp_path):
    root = tmp_path / "paper"
    (root / "figures").mkdir(parents=True)
    (root / "figures/result.pdf").write_bytes(b"%PDF-1.4\nexisting figure\n%%EOF\n")
    manifest(root)
    return root


def manifest(root, pdf="figures/result.pdf", png="figures/result.png", legacy=False):
    row = {"figure_id": "result", "files": {"pdf": pdf, "png": png}}
    if legacy:
        row = {"figure_id": "result", "path_pdf": pdf, "path_png": png}
    (root / "figure_manifest.json").write_text(json.dumps({"figures": [row]}))


@pytest.fixture
def renderer(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    executable = bindir / "pdftoppm"
    monkeypatch.setenv("PATH", str(bindir))

    def install(body=None):
        executable.write_text(
            f"#!{sys.executable}\nimport pathlib, sys, time\n"
            + (body or f'pathlib.Path(sys.argv[-1] + ".png").write_bytes({png_bytes()!r})\n')
        )
        executable.chmod(0o755)

    install()
    return install


def test_recovers_preview_and_repeat_skips_without_running(renderer, paper):
    before = (paper / "figures/result.pdf").read_bytes()
    report = mechanical.apply_mechanical_repairs(paper)
    assert report["summary"]["success"] == 1
    assert report["summary"]["attempted"] == 1
    assert report["compile_needed"] is True
    assert (paper / "figures/result.png").read_bytes() == png_bytes()
    assert (paper / "figures/result.pdf").read_bytes() == before
    assert json.loads((paper / "paper_mechanical_repairs.json").read_text()) == report
    renderer('raise RuntimeError("must not run")\n')
    again = mechanical.apply_mechanical_repairs(paper)
    assert again["summary"]["attempted"] == 0
    assert again["actions"][0]["status"] == "skipped"
    assert again["compile_needed"] is False


def test_legacy_mapping_and_bibliography_untouched(renderer, paper):
    manifest(paper, legacy=True)
    bib = b"@article{x, month=June}\n"
    (paper / "references.bib").write_bytes(bib)
    (paper / "paper_plan_frozen.json").write_text("{}")
    assert mechanical.apply_mechanical_repairs(paper)["summary"]["success"] == 1
    assert (paper / "references.bib").read_bytes() == bib


@pytest.mark.parametrize(
    "path",
    [
        "../outside.png",
        "/tmp/outside.png",
        "figures/../result.png",
        "figures/nested/result.png",
        "other/result.png",
        "figures/different.png",
    ],
)
def test_rejects_noncanonical_paths(paper, renderer, path):
    manifest(paper, png=path)
    report = mechanical.apply_mechanical_repairs(paper)
    assert report["summary"]["attempted"] == 0
    assert report["summary"]["success"] == 0
    assert not (paper / "figures/result.png").exists()


@pytest.mark.parametrize("target", ["pdf", "png", "figures", "manifest", "report"])
def test_rejects_symlinks(paper, renderer, tmp_path, target):
    outside = tmp_path / "outside"
    outside.mkdir()
    sentinel = outside / "sentinel"
    sentinel.write_bytes(b"unchanged")
    paths = {
        "pdf": paper / "figures/result.pdf",
        "png": paper / "figures/result.png",
        "figures": paper / "figures",
        "manifest": paper / "figure_manifest.json",
        "report": paper / "paper_mechanical_repairs.json",
    }
    path = paths[target]
    if target == "figures":
        (path / "result.pdf").unlink()
        path.rmdir()
        path.symlink_to(outside, target_is_directory=True)
    else:
        path.unlink(missing_ok=True)
        path.symlink_to(sentinel)
    if target == "report":
        with pytest.raises((ValueError, OSError)):
            mechanical.apply_mechanical_repairs(paper)
    else:
        assert mechanical.apply_mechanical_repairs(paper)["summary"]["success"] == 0
    assert sentinel.read_bytes() == b"unchanged"


def test_rejects_symlink_root_parent(paper, tmp_path):
    alias = tmp_path / "alias"
    alias.symlink_to(paper.parent, target_is_directory=True)
    with pytest.raises((ValueError, OSError)):
        mechanical.apply_mechanical_repairs(alias / paper.name)


@pytest.mark.parametrize(
    "body",
    [
        "sys.exit(7)\n",
        "pass\n",
        'pathlib.Path(sys.argv[-1] + ".png").write_bytes(b"bad")\n',
        "time.sleep(2)\n",
    ],
)
def test_failed_renderer_never_publishes(paper, renderer, monkeypatch, body):
    renderer(body)
    monkeypatch.setattr(mechanical, "RENDER_TIMEOUT_SECONDS", 0.15)
    report = mechanical.apply_mechanical_repairs(paper)
    assert report["summary"]["attempted"] == 1
    assert report["summary"]["failed"] == 1
    assert not (paper / "figures/result.png").exists()
    assert report["compile_needed"] is False


def test_missing_executable_is_reported(paper, tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path / "missing"))
    report = mechanical.apply_mechanical_repairs(paper)
    assert report["summary"]["success"] == 0
    assert report["actions"][0]["status"] == "skipped"


@pytest.mark.parametrize("data", [b"not PDF", b"%PDF-1.4\ntruncated"])
def test_bad_pdf_is_not_rendered(paper, renderer, data):
    (paper / "figures/result.pdf").write_bytes(data)
    assert mechanical.apply_mechanical_repairs(paper)["summary"]["attempted"] == 0


def test_manifest_and_pdf_limits(paper, renderer, monkeypatch):
    monkeypatch.setattr(mechanical, "MAX_PDF_BYTES", 8)
    assert mechanical.apply_mechanical_repairs(paper)["summary"]["attempted"] == 0
    monkeypatch.setattr(mechanical, "MAX_MANIFEST_BYTES", 8)
    assert mechanical.apply_mechanical_repairs(paper)["summary"]["success"] == 0


def test_malformed_and_missing_manifests(paper):
    (paper / "figure_manifest.json").write_text("{")
    assert mechanical.apply_mechanical_repairs(paper)["summary"]["failed"] == 1
    (paper / "figure_manifest.json").unlink()
    assert mechanical.apply_mechanical_repairs(paper)["summary"]["skipped"] == 1


def test_existing_preview_is_never_overwritten(paper, renderer):
    (paper / "figures/result.png").write_bytes(b"preserve even invalid existing file")
    assert mechanical.apply_mechanical_repairs(paper)["summary"]["attempted"] == 0
    assert (paper / "figures/result.png").read_bytes() == b"preserve even invalid existing file"


def test_runner_receives_only_bounded_local_conversion_arguments(paper, renderer):
    renderer(
        'assert sys.argv[1:9] == ["-f", "1", "-l", "1", "-singlefile", "-scale-to", "1600", "-png"]\n'
        'assert pathlib.Path(sys.argv[-2]).read_bytes().startswith(b"%PDF-")\n'
        "assert pathlib.Path(sys.argv[-2]).parent == pathlib.Path.cwd()\n"
        f'pathlib.Path(sys.argv[-1] + ".png").write_bytes({png_bytes()!r})\n'
    )
    assert mechanical.apply_mechanical_repairs(paper)["summary"]["success"] == 1


def test_oversized_renderer_output_is_not_published(paper, renderer, monkeypatch):
    monkeypatch.setattr(mechanical, "MAX_PNG_BYTES", 128)
    renderer('pathlib.Path(sys.argv[-1] + ".png").write_bytes(b"x" * 1024)\n')
    assert mechanical.apply_mechanical_repairs(paper)["summary"]["failed"] == 1
    assert not (paper / "figures/result.png").exists()


def test_renderer_output_symlink_is_rejected(paper, renderer, tmp_path):
    outside = tmp_path / "outside.png"
    outside.write_bytes(png_bytes())
    renderer(f'pathlib.Path(sys.argv[-1] + ".png").symlink_to({str(outside)!r})\n')
    assert mechanical.apply_mechanical_repairs(paper)["summary"]["failed"] == 1
    assert not (paper / "figures/result.png").exists()


def test_corrupt_png_crc_is_rejected(paper, renderer):
    corrupt = png_bytes()[:-1] + b"\x00"
    renderer(f'pathlib.Path(sys.argv[-1] + ".png").write_bytes({corrupt!r})\n')
    assert mechanical.apply_mechanical_repairs(paper)["summary"]["failed"] == 1
    assert not (paper / "figures/result.png").exists()


def test_atomic_publication_preserves_concurrent_preview(paper, renderer):
    destination = paper / "figures/result.png"
    renderer(
        f'pathlib.Path({str(destination)!r}).write_bytes(b"concurrent preview")\n'
        f'pathlib.Path(sys.argv[-1] + ".png").write_bytes({png_bytes()!r})\n'
    )
    assert mechanical.apply_mechanical_repairs(paper)["summary"]["success"] == 0
    assert destination.read_bytes() == b"concurrent preview"
    assert not list((paper / "figures").glob(".paper-mechanical-*"))


@pytest.mark.parametrize(
    "payload", [{}, {"figures": "bad"}, {"figures": [None]}, {"figures": [{"files": "bad"}]}]
)
def test_invalid_manifest_shapes_do_not_render(paper, renderer, payload):
    (paper / "figure_manifest.json").write_text(json.dumps(payload))
    report = mechanical.apply_mechanical_repairs(paper)
    assert report["summary"]["attempted"] == report["summary"]["success"] == 0


def test_excessive_row_count_is_rejected_whole(paper, renderer, monkeypatch):
    monkeypatch.setattr(mechanical, "MAX_FIGURES", 0)
    assert mechanical.apply_mechanical_repairs(paper)["summary"]["attempted"] == 0


def test_partial_timed_out_output_is_removed(paper, renderer, monkeypatch):
    monkeypatch.setattr(mechanical, "RENDER_TIMEOUT_SECONDS", 0.2)
    renderer(f'pathlib.Path(sys.argv[-1] + ".png").write_bytes({png_bytes()!r})\ntime.sleep(2)\n')
    report = mechanical.apply_mechanical_repairs(paper)
    assert report["summary"]["failed"] == 1
    assert not (paper / "figures/result.png").exists()
    assert not list(paper.glob(".paper-mechanical-*"))


def test_cli_reports_and_preserves_document_files(paper, renderer):
    documents = {
        "paper.tex": b"Scientific claims and values 42.",
        "references.bib": b"@article{x, month=June}",
        "paper_validation_report.json": b'{"valid": false}',
    }
    for name, data in documents.items():
        (paper / name).write_bytes(data)
    result = subprocess.run(
        [sys.executable, "-m", "src.orchestrator.paper_mechanical", "--root", str(paper)],
        check=True,
        capture_output=True,
        text=True,
        timeout=15,
    )
    report = json.loads(result.stdout)
    assert report["summary"]["success"] == 1
    assert json.loads((paper / "paper_mechanical_repairs.json").read_text()) == report
    for name, data in documents.items():
        assert (paper / name).read_bytes() == data
