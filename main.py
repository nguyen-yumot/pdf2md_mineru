"""Convert PDFs and Office documents to Markdown with MinerU 4.x.

A thin wrapper around `mineru-kit parse`. By default it writes one folder per
document -- Markdown plus its extracted images and JSON -- instead of
mineru-kit's choice between a zip archive and a Markdown file with every
image inlined as base64.
"""

import argparse
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

# Defaults applied via os.environ.setdefault, so exported env vars win.
ENV_DEFAULTS = {
    # Hugging Face's Xet transfer backend stalled indefinitely while fetching
    # MinerU's VLM model here (huggingface_hub 2.5 / hf_xet 1.8); plain HTTPS
    # downloads of the same files work. Only affects model downloads.
    "HF_HUB_DISABLE_XET": "1",
}

TIERS = ("flash", "basic", "standard", "advanced")
# "folder" is this wrapper's own format: mineru-kit's zip, unpacked.
FORMATS = ("folder", "markdown", "middle_json", "zip")


def find_mineru_kit() -> str | None:
    """Locate the mineru-kit CLI next to the running interpreter, else on PATH."""
    venv_cli = Path(sys.executable).parent / "mineru-kit"
    if venv_cli.is_file():
        return str(venv_cli)
    return shutil.which("mineru-kit")


def zip_state(output: Path) -> dict[Path, int]:
    return {p: p.stat().st_mtime_ns for p in output.glob("*.zip")}


def unpack(archive: Path) -> Path:
    """Unpack <out>/<name>.zip into <out>/<name>/ and return the Markdown path."""
    dest = archive.with_suffix("")
    dest.mkdir(exist_ok=True)
    images = dest / "images"
    # Drop figures from an earlier run of this document, which a new page
    # range or tier would otherwise leave behind. Only when middle_json.json
    # proves the folder is ours, so a MinerU 3.x <name>/hybrid_auto/ tree or
    # unrelated files are never touched.
    if images.is_dir() and (dest / "middle_json.json").is_file():
        shutil.rmtree(images)
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(dest)
    markdown = dest / f"{dest.name}.md"
    (dest / "markdown.md").replace(markdown)
    archive.unlink()
    return markdown


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        # No abbreviations: unknown long flags must pass through to
        # mineru-kit, not get silently captured by prefix matching.
        allow_abbrev=False,
        epilog="Other arguments are passed through to `mineru-kit parse` and "
        "must come after the inputs. See: uv run mineru-kit parse --help",
    )
    parser.add_argument("inputs", nargs="+", help="input files or directories (pdf, images, docx, pptx, xlsx, ...)")
    parser.add_argument("-o", "--output", default="downloads/mineru", help="output directory (default: %(default)s)")
    parser.add_argument("--tier", choices=TIERS, help="parse tier for PDFs and images (default: standard)")
    parser.add_argument("-p", "--pages", help="PDF pages, 1-based: '1-5,8', 'r3-r1' (from the end), 'all' (default: all)")
    parser.add_argument("--ocr-mode", choices=("auto", "txt", "ocr"), help="force OCR or text-layer extraction (default: auto)")
    parser.add_argument(
        "-f", "--format", choices=FORMATS, default="folder",
        help="folder: <name>/<name>.md + images/ (default); markdown: one .md with "
        "inline base64 images; middle_json or zip: mineru-kit's raw outputs",
    )
    args, extra = parser.parse_known_args()

    missing = [p for p in args.inputs if not Path(p).exists()]
    if missing:
        # argparse can't know the arity of pass-through flags, so a flag placed
        # before the inputs leaves its value to be read as an input. Say so.
        hint = ""
        if any(tok.startswith("-") for tok in extra):
            hint = (
                " -- if that is a pass-through flag's value, put the flag after "
                "the inputs, e.g. `main.py doc.pdf --remote-url URL`"
            )
        parser.error(f"input path does not exist: {', '.join(missing)}{hint}")

    mineru_kit = find_mineru_kit()
    if mineru_kit is None:
        parser.error("mineru-kit CLI not found; run via `uv run main.py` so the project venv is used")

    for key, value in ENV_DEFAULTS.items():
        os.environ.setdefault(key, value)

    output = Path(args.output).expanduser()
    # An existing directory makes mineru-kit write <output>/<name>.<ext> even
    # for a single input, rather than treating --output as a file name.
    output.mkdir(parents=True, exist_ok=True)

    cmd = [mineru_kit, "parse", *args.inputs, "-o", str(output)]
    cmd += ["-f", "zip" if args.format == "folder" else args.format]
    for flag, value in (("--tier", args.tier), ("-p", args.pages), ("--ocr-mode", args.ocr_mode)):
        if value is not None:
            cmd += [flag, value]
    cmd += extra

    before = zip_state(output)
    try:
        returncode = subprocess.run(cmd).returncode
    except KeyboardInterrupt:
        returncode = 130
    except OSError as e:
        # A venv script whose shebang interpreter is gone still passes is_file(),
        # and the resulting ENOENT names the script rather than the interpreter.
        parser.error(
            f"could not execute {mineru_kit}: {e}. The venv may be stale -- "
            "if the project directory moved, run `uv sync --reinstall`."
        )

    if args.format == "folder":
        # Unpack whatever this run wrote, including the finished documents of
        # a batch that failed or was interrupted part-way.
        after = zip_state(output)
        for archive in sorted(p for p, mtime in after.items() if before.get(p) != mtime):
            print(f"-> {unpack(archive)}")
    return returncode


if __name__ == "__main__":
    sys.exit(main())
