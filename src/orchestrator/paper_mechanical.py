"""Conservative local preview recovery; this module does not validate a paper.

Only missing, manifest-declared ``figures/<stem>.png`` previews are created,
from the matching existing PDF. Existing artifacts (including bibliography
and validator results) are never edited. Unsafe roots/report destinations raise;
individual repair failures are recorded and left for normal host validation.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import resource
import shutil
import stat
import struct
import subprocess
import tempfile
from typing import Any
import uuid
import zlib

MAX_MANIFEST_BYTES = 1024 * 1024
MAX_PDF_BYTES = 32 * 1024 * 1024
MAX_PNG_BYTES = 16 * 1024 * 1024
MAX_FIGURES = 16
MAX_DIMENSION = 1600
RENDER_TIMEOUT_SECONDS = 10
REPORT_NAME = "paper_mechanical_repairs.json"
_STEM = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")


@contextmanager
def _directory(path: Path):
    """Walk from / using directory descriptors, never following symlinks."""
    absolute = Path(os.path.abspath(path))
    # abspath normalizes '..'; reject it before normalization as well.
    if ".." in path.parts:
        raise ValueError("parent traversal is forbidden")
    descriptor = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in absolute.parts[1:]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        yield descriptor
    finally:
        os.close(descriptor)


def _existing_regular(directory: int, name: str) -> bool:
    try:
        info = os.stat(name, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("symlink or nonregular file rejected")
    return True


def _read(directory: int, name: str, limit: int) -> bytes:
    descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    with os.fdopen(descriptor, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise ValueError("nonregular or oversized input")
        data = stream.read(limit + 1)
        if len(data) > limit:
            raise ValueError("oversized input")
        return data


def _atomic_write(directory: int, name: str, data: bytes, *, replace: bool):
    """Publish a complete file in its held directory; no partially written files."""
    temporary = f".paper-mechanical-{uuid.uuid4().hex}.tmp"
    descriptor = os.open(
        temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory
    )
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if replace:
            _existing_regular(directory, name)
            os.replace(temporary, name, src_dir_fd=directory, dst_dir_fd=directory)
        else:
            # Exclusive publication preserves a preview created concurrently.
            os.link(
                temporary, name, src_dir_fd=directory, dst_dir_fd=directory, follow_symlinks=False
            )
    finally:
        try:
            os.unlink(temporary, dir_fd=directory)
        except FileNotFoundError:
            pass  # os.replace already consumed the report temporary.


def _renderer_limits():
    """Linux child limits also bound output before it can fill local storage."""
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_PNG_BYTES, MAX_PNG_BYTES))
    resource.setrlimit(resource.RLIMIT_CPU, (8, 8))
    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024, 512 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def _check_png(data: bytes):
    """Check bounded, noninterlaced 8-bit PNG output including CRC and scanlines."""
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("renderer did not produce PNG")
    offset = 8
    compressed = bytearray()
    expected = None
    ended = False
    while offset + 12 <= len(data):
        size = struct.unpack_from(">I", data, offset)[0]
        kind = data[offset + 4 : offset + 8]
        end = offset + 12 + size
        if end > len(data):
            raise ValueError("truncated PNG")
        payload = data[offset + 8 : offset + 8 + size]
        crc = struct.unpack_from(">I", data, offset + 8 + size)[0]
        if zlib.crc32(kind + payload) != crc:
            raise ValueError("PNG CRC mismatch")
        if offset == 8 and kind != b"IHDR":
            raise ValueError("missing PNG header")
        if kind == b"IHDR":
            if expected is not None or size != 13:
                raise ValueError("invalid PNG header")
            width, height, depth, color, compression, filtering, interlace = struct.unpack(
                ">IIBBBBB", payload
            )
            channels = {0: 1, 2: 3, 4: 2, 6: 4}.get(color)
            if (
                not 0 < width <= MAX_DIMENSION
                or not 0 < height <= MAX_DIMENSION
                or depth != 8
                or channels is None
                or compression
                or filtering
                or interlace
            ):
                raise ValueError("unsupported or oversized PNG")
            expected = height * (1 + width * channels)
        elif kind == b"IDAT":
            compressed.extend(payload)
        elif kind == b"IEND":
            ended = size == 0 and end == len(data)
            break
        offset = end
    if not ended or expected is None:
        raise ValueError("incomplete PNG")
    decoder = zlib.decompressobj()
    raw = decoder.decompress(compressed, expected + 1)
    if len(raw) != expected or not decoder.eof or decoder.unused_data:
        raise ValueError("invalid PNG image data")


def _pair(row: object) -> tuple[str, str]:
    if not isinstance(row, dict):
        raise ValueError("manifest row must be an object")
    files = row.get("files")
    if files is not None:
        if not isinstance(files, dict):
            raise ValueError("files must be an object")
        pdf, png = files.get("pdf"), files.get("png")
    else:
        pdf, png = row.get("path_pdf"), row.get("path_png")
    if not isinstance(pdf, str) or not isinstance(png, str):
        raise ValueError("missing PDF/PNG mapping")
    # A single direct figure artifact pair, never paths supplied to a shell.
    stem = png.removeprefix("figures/").removesuffix(".png")
    if not _STEM.fullmatch(stem) or png != f"figures/{stem}.png" or pdf != f"figures/{stem}.pdf":
        raise ValueError("noncanonical PDF/PNG pair")
    return f"{stem}.pdf", f"{stem}.png"


def _recover(root_fd: int, row: object, executable: str | None, action: dict):
    pdf, png = _pair(row)
    action["pdf"] = f"figures/{pdf}"
    action["png"] = f"figures/{png}"
    figures = os.open("figures", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=root_fd)
    try:
        if _existing_regular(figures, png):
            action["reason"] = "preview already exists; left unchanged"
            return
        data = _read(figures, pdf, MAX_PDF_BYTES)
        if not data.startswith(b"%PDF-") or not data.rstrip().endswith(b"%%EOF"):
            raise ValueError("missing PDF header or EOF marker")
        if executable is None:
            action["reason"] = "local pdftoppm is unavailable"
            return
        action["attempted"] = True
        with tempfile.TemporaryDirectory(prefix="paper-mechanical-") as temporary:
            directory = Path(temporary)
            source = directory / "source.pdf"
            source.write_bytes(data)
            subprocess.run(
                [
                    executable,
                    "-f",
                    "1",
                    "-l",
                    "1",
                    "-singlefile",
                    "-scale-to",
                    str(MAX_DIMENSION),
                    "-png",
                    str(source),
                    str(directory / "preview"),
                ],
                shell=False,
                check=True,
                timeout=RENDER_TIMEOUT_SECONDS,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                cwd=directory,
                preexec_fn=_renderer_limits,
            )
            with _directory(directory) as temp_fd:
                output = _read(temp_fd, "preview.png", MAX_PNG_BYTES)
            _check_png(output)
            _atomic_write(figures, png, output, replace=False)
        action.update(status="success", reason="missing preview recovered from existing PDF")
    finally:
        os.close(figures)


def apply_mechanical_repairs(root: Path) -> dict:
    """Recover missing previews and atomically save an honest per-action report.

    At most 16 rows, 1 MiB manifest, 32 MiB/PDF, 16 MiB/PNG, and 10 seconds
    per renderer invocation. PDF parsing is left to pdftoppm. A successful
    repair only requests compilation; host validators must still run.
    No bibliography, TeX, scripts, or validation results are modified.
    """
    report: dict[str, Any] = {"schema_version": 1, "actions": [], "compile_needed": False}
    with _directory(Path(root)) as root_fd:
        # Refuse an unsafe report destination before attempting any repairs.
        _existing_regular(root_fd, REPORT_NAME)
        try:
            payload = json.loads(_read(root_fd, "figure_manifest.json", MAX_MANIFEST_BYTES))
            rows = payload.get("figures") if isinstance(payload, dict) else None
            if not isinstance(rows, list) or len(rows) > MAX_FIGURES:
                raise ValueError("invalid or oversized figures list")
        except (OSError, ValueError, RecursionError) as exc:
            report["actions"].append(
                {
                    "operation": "read_manifest",
                    "attempted": False,
                    "status": "skipped" if isinstance(exc, FileNotFoundError) else "failed",
                    "reason": "manifest unavailable or unsafe"
                    if isinstance(exc, OSError)
                    else "manifest invalid or exceeds limits",
                }
            )
        else:
            executable = shutil.which("pdftoppm")
            for index, row in enumerate(rows):
                action = {
                    "operation": "recover_png_preview",
                    "row": index,
                    "attempted": False,
                    "status": "skipped",
                }
                try:
                    _recover(root_fd, row, executable, action)
                except (OSError, ValueError, subprocess.SubprocessError, zlib.error) as exc:
                    action["status"] = "failed" if action["attempted"] else "skipped"
                    action["reason"] = (
                        "renderer timed out"
                        if isinstance(exc, subprocess.TimeoutExpired)
                        else "render failed or produced invalid output"
                        if action["attempted"]
                        else "unsafe, missing, invalid, or oversized figure input"
                    )
                report["actions"].append(action)
        actions = report["actions"]
        report["summary"] = {
            "attempted": sum(action["attempted"] for action in actions),
            **{
                status: sum(action["status"] == status for action in actions)
                for status in ("success", "failed", "skipped")
            },
        }
        report["compile_needed"] = report["summary"]["success"] > 0
        _atomic_write(
            root_fd,
            REPORT_NAME,
            (json.dumps(report, indent=2, sort_keys=True) + "\n").encode(),
            replace=True,
        )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(apply_mechanical_repairs(args.root), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
