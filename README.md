# pdf2md-mineru

Convert PDFs (and other documents) to Markdown using [MinerU](https://github.com/opendatalab/MinerU) 4.x.

## Requirements

- An Apple Silicon Mac: `uv.lock` covers nothing else (see [Updating dependencies](#updating-dependencies))
- Python 3.13 or 3.14 (MinerU 4.x supports 3.11–3.14; this project pins 3.13 in `.python-version`)
- [uv](https://docs.astral.sh/uv/) for dependency and environment management

## Quick start

Set up the environment, then convert your first PDF:

```bash
uv sync                                       # install dependencies into .venv
uv run main.py downloads/example.pdf
```

`uv sync` builds the virtual environment from `pyproject.toml` and `uv.lock`. You can skip it — any `uv run` command syncs first automatically — but running it once up front makes the (sizable) install explicit.

## Setup on a new computer

```bash
brew install uv                  # or: curl -LsSf https://astral.sh/uv/install.sh | sh
git clone https://github.com/nguyen-yumot/pdf2md_mineru.git && cd pdf2md_mineru
uv sync                          # exact environment from uv.lock (Python included)
HF_HUB_DISABLE_XET=1 uv run mineru-models-download --tier standard --vlm-engine mlx   # ~2.6 GB of models, optional
uv run main.py some.pdf          # downloads any missing models, then converts
```

Notes:

- **Models are not in the repo.** MinerU 4 keeps them in `~/.mineru/models/` (about 2.6 GB for the default setup: ~0.4 GB of layout/OCR/formula/table models plus the 2.2 GB full-precision VLM for MLX, which `standard` and `advanced` share). `--vlm-engine llama-cpp` uses a separate 1.2 GB 8-bit copy of the VLM (see [Performance on Mac](#performance-on-mac)). Missing models are fetched on first use; the `mineru-models-download` line above fetches the default ones up front. MinerU 4.5 replaced the small models: it uses `MinerU-4.5_models_torch` and leaves the older `MinerU-4_models_torch` (~0.9 GB) behind, unused. MinerU 3.x used `~/.cache/huggingface/` instead — 4.x doesn't read it, so you can reclaim that space once no other tool needs it.
- **Downloads can stall on Hugging Face's Xet backend.** Here the VLM download hung indefinitely in `hf_xet` with no error, which looks exactly like a frozen conversion. `main.py` sets `HF_HUB_DISABLE_XET=1` to use plain HTTPS instead; set it yourself when calling `mineru-models-download` or `mineru-kit` directly, as above. Alternatively, `-s modelscope` downloads from ModelScope.
- **Model loading can deadlock.** About one run in ten froze while loading models, with no error and 0% CPU, until killed. transformers 5.x loads weights on a thread pool, and safetensors 0.8 can deadlock under it (threads stuck in its lazy init, one waiting for the GIL that another holds). `main.py` sets `HF_DEACTIVATE_ASYNC_LOAD=1` to load sequentially, which costs nothing noticeable with MinerU's small models. MinerU 4.5.5 added its own fix for a deadlock of this kind; `main.py` keeps the setting as a precaution, since the hang was too intermittent to rule out quickly.
- **Hugging Face token (optional).** The models are public, but anonymous downloads get lower rate limits. `main.py` reads `HF_TOKEN` from a `.env` file next to it, so a line `HF_TOKEN=hf_...` there is enough. It reads only that key, leaving any other keys in `.env` out of MinerU's environment, and an exported `HF_TOKEN` takes precedence. `mineru-models-download` and `mineru-kit` don't read `.env`: for those, export `HF_TOKEN`, or run `uv run hf auth login` once to save the token where every Hugging Face tool finds it. `.env` is git-ignored.
- **Hardware**: on Apple Silicon, MinerU runs its small models on MPS (Metal) via PyTorch. For the VLM it would pick llama.cpp with Metal; `main.py` switches that to MLX (see [Performance on Mac](#performance-on-mac)). Intel Macs can't install it: `docvortex`, which MinerU requires, has no wheels for them. Linux and Windows need a relock (see [Updating dependencies](#updating-dependencies)). `uv run mineru-kit hardware detect` shows what was picked (its output is in Chinese regardless of locale: 推荐启动上限 = recommended tier ceiling, 实际设备 = device in use).
- **Don't move the project directory.** A virtualenv is not relocatable: every script in `.venv/bin` hardcodes the interpreter path, so moving the checkout breaks `uv run` with a confusing `No such file or directory`. `uv sync` won't notice — it only compares packages against the lock. Rebuild with `uv sync --reinstall`.

## Converting documents

`main.py` is a thin wrapper around `mineru-kit parse` that writes one folder per document (see [Output](#output)):

```bash
uv run main.py downloads/example.pdf                  # output to downloads/mineru/
uv run main.py downloads/example.pdf -o output/       # custom output dir
uv run main.py downloads/example.pdf -p 1-5           # first five pages only
uv run main.py downloads/example.pdf --tier flash     # near-instant (see Tiers)
uv run main.py a.pdf b.docx slides.pptx               # several inputs at once
```

Inputs may be files or directories, and you can pass several. You can also call `uv run mineru-kit parse <input> -o <output>` directly — `main.py` adds the folder output, the download and model-loading fixes and the `.env` token above, and runs the VLM on MLX instead of llama.cpp (see [Performance on Mac](#performance-on-mac)).

Flags that `main.py` doesn't know are passed through to `mineru-kit parse` verbatim, and since `main.py` can't know how many values each takes, **unknown flags must come after the inputs**. `main.py`'s own flags (`-o`, `-p`, `--tier`, `--ocr-mode`, `--vlm-engine`, `-f`) can go anywhere.

### Converting a whole folder

Point the input at a directory and every supported file inside it is converted in one run:

```bash
uv run main.py papers/                                # whole folder -> downloads/mineru/
uv run main.py papers/ -o output/                     # whole folder, custom output dir
uv run main.py papers/ --tier flash                   # near-instant (see Tiers)
uv run main.py papers/ -p 1-5                         # whole folder, first 5 pages each
```

Each document gets its own subdirectory named after it, so a folder of three papers yields:

```
downloads/mineru/
├── paper_a/paper_a.md
├── paper_b/paper_b.md
└── paper_c/paper_c.md
```

Things to know about folder mode:

- **It is not recursive.** Only files directly inside the folder are picked up; documents in subfolders are ignored. Flatten first, or loop: `for d in papers/*/; do uv run main.py "$d"; done`.
- **Unsupported files are skipped silently**, so a folder mixing PDFs with `.txt` or `.zip` is fine. Plain-text formats (`.txt`, `.md`, `.tex`, …) are deliberately not parsed.
- **Page ranges apply to every document.** `-p 1-5` means "first 5 pages of each", not a range across the batch.
- **A bad file usually doesn't stop the batch.** Per-file errors are logged and skipped, and MinerU prints a `succeeded=… failed=…` summary at the end (environment-level errors, such as a missing model, abort it). Either way, `main.py` unpacks every document that finished.

Files are processed in alphabetical order.

### Tiers

MinerU 4 replaced 3.x's backends (`-b hybrid-engine` / `-b pipeline`) with four **tiers**. They apply to PDFs and images; Office, HTML, EPUB and CSV files are always parsed natively at `flash`.

| | `flash` | `basic` | `standard` (default) | `advanced` |
| --- | --- | --- | --- | --- |
| How it reads a page | PDF text layer and structure; falls back to small models on pages it can't read well that way | layout, OCR, formula and table models | as `basic`, then the 1.2B MinerU2.5-Pro VLM re-reads tables, formulas and figures | the VLM reads every page end to end (layout and content), and turns charts into data tables |
| Scanned pages | small OCR model | small OCR model | VLM reads every block | VLM reads every block |
| Startup¹ | ~1 s | ~4 s | ~5 s | ~5 s |
| Prose pages¹ | 0.13 s/page | 1.6 s/page | 1.6 s/page (llama.cpp³) — same output as `basic` | 9.1 s/page (llama.cpp³) |
| Table-heavy pages² | — | 3.4 s/page, tables garbled | **2.0 s/page** (llama.cpp³), most tables correct; merged-cell Table 5 garbled | 7.3 s/page, all tables correct, most merged cells kept (MLX³) |

The speeds and quality notes in this table were measured on MinerU 4.2.3. A single run of 4.5.6 on six pages of another paper was faster at every tier but `flash`: `basic` 7.6 s (4.2.3: 9.0), `standard` on llama.cpp 8.5 s (11.2), `advanced` on MLX 33.8 s (50.0), `flash` 0.9 s (0.5). 4.5.6 also fixed body text that 4.2.3 duplicated or garbled in both papers compared (`dependent onon contingencies`). In exchange, `basic` and `standard` dropped two of six `** p < 0.01` table notes that 4.2.3 kept; `advanced` kept all six.

¹ Measured on this repo's M1 Max with models already on disk: pages 1–10 of a 24-page journal article (prose, figures, no tables or formulas). Startup is wall time minus MinerU's logged inference time; the very first run after a reboot adds several seconds to load the VLM from disk.
² Pages 15–20 of a 33-page survey paper: six pages of statistical tables. `basic` misaligned one table's cells and dropped its first column header; `standard` rebuilt both, and wrote cleaner inline LaTeX (`$\mathrm{f}^2$` instead of `$f ^ { 2 }$`). It still garbled the header of Table 5, a three-page table with merged cells, in two of its parts (`Items C | Reliability ronbach's Alpha`), with either VLM engine. `advanced` got every header and value right, and on MLX also kept the merged cells in two of the three parts.
³ `main.py` runs the VLM on MLX by default; the llama.cpp figures predate that. For `advanced` on the table pages, median of three alternating rounds: 7.3 s/page on MLX vs 8.9 on llama.cpp, with MLX ahead in every round; single runs on other days were slower for both (up to 12.4 vs 15.6), so expect run-to-run variation. For `standard`, see [Performance on Mac](#performance-on-mac).

What this means in practice:

- **`standard` costs nothing extra on prose.** On digital-born pages it takes text from the PDF's text layer and only hands tables, formulas and figures to the VLM — so plain pages come out identical to `basic`, at the same speed, while table and formula pages come out better and (on this Mac) faster. There is little reason to drop to `basic` for digital-born PDFs.
- **`advanced` is ~4–6× slower, and better mainly on complex tables.** It rebuilt merged-cell and nested tables that `standard` garbled (see [Performance on Mac](#performance-on-mac)), got the reading order of a title page right where the others didn't (affiliations, abstract before the publication dates) and extracted chart data. It is not better everywhere: it turned typographic dashes and minus signs into hyphens. At 7–9 s/page it suits important documents rather than whole folders.
- **`flash` is near-instant on digital-born PDFs.** Tables and formulas are only as good as the PDF's own structure. Scanned pages came out empty in 4.2.3; 4.5.6 runs OCR on them (about 4 s for a one-page test, including model loading). Good for a quick first pass or for indexing.

Upstream's [tiers guide](https://github.com/opendatalab/MinerU/discussions/5709) covers the quality trade-offs in more depth.

### Output

`main.py` writes each document to `<output>/<name>/`, for example:

```
downloads/mineru/example/
├── example.md                 # the Markdown output
├── images/                    # extracted figures (.webp; .jpg before MinerU 4.5), referenced by the Markdown
├── middle_json.json           # MinerU's full document model (pages, blocks, positions)
└── structured_content.json    # structured content (text, tables, formulas)
```

Re-running a document overwrites its folder (stale figures in `images/` are removed). Results from MinerU 3.x, in `<name>/hybrid_auto/` or `<name>/auto/`, are left alone.

Other layouts, via `-f`:

| `-f` | Result |
| --- | --- |
| `folder` (default) | the layout above |
| `markdown` | a single `<output>/<name>.md` with every image inlined as base64 — self-contained, but large |
| `zip` | `<output>/<name>.zip` holding the folder contents, with the Markdown named `markdown.md` |
| `middle_json` | `<output>/<name>.json` only |

### Common options

| Flag | Description |
| --- | --- |
| `inputs` | One or more files or directories (pdf, images, docx, pptx, xlsx, doc, ppt, xls, rtf, odt, epub, html, csv, …) — required |
| `-o, --output` | Output directory (default `downloads/mineru`) |
| `--tier` | `flash`, `basic`, `standard` (default), or `advanced` |
| `-p, --pages` | PDF pages, **1-based**: `1-5,8`, `r3-r1` (the last three), or `all` (default) |
| `--ocr-mode` | `auto` (default), `txt` (always use the text layer), or `ocr` (always OCR) |
| `--vlm-engine` | `llama-cpp` or `mlx` — the VLM runtime for `standard`/`advanced` (default: `mlx`; see [Performance on Mac](#performance-on-mac)) |
| `-f, --format` | `folder` (default), `markdown`, `zip`, or `middle_json` — see [Output](#output) |
| `--disable-image-analysis` | Skip analysis of figures (passed through) |
| `-v, --verbose` | Verbose output (passed through) |

Run `uv run main.py --help` for `main.py`'s flags and `uv run mineru-kit parse --help` for MinerU's. `mineru-kit parse` also has `--remote`/`--remote-url`, which **upload the document** to mineru.net or another server; no document leaves the machine unless you pass one. In an interactive terminal, MinerU also looks up its latest version on PyPI (or the Tsinghua mirror) about once a day; to turn that off, set `enabled: false` under `update_check:` in `~/.mineru/config.yaml`.

## Performance on Mac

On Apple Silicon, MinerU 4 auto-detects the best compute paths. `main.py` changes only the VLM engine, and there's nothing to configure:

- **Device**: small models (layout, OCR, formulas, tables) run on MPS (Metal) via PyTorch.
- **VLM engine**: both engines run the same model, MinerU2.5-Pro-2605-1.2B. **MLX** runs the full-precision weights (2.2 GB) and is `main.py`'s default. **llama.cpp** runs an 8-bit GGUF copy (1.2 GB) and is MinerU's own default; choose it with `--vlm-engine llama-cpp`, or by exporting `MINERU_MODEL_VLM_ENGINE=llama-cpp` (the flag wins). Compared on 16 table- and formula-heavy pages from `pdf/` with MinerU 4.2.3, plus the 4.5.6 checks noted below:
  - **`standard`: MLX is safer on scanned maths, otherwise a tie.** On four scanned, formula-heavy pages of a book (MinerU 4.5.6), llama.cpp ended a square root too early in one of 18 displayed equations, leaving `+ 2\rho/\sigma^2` outside it, and did so again on a rerun; MLX got all 18 right, as `advanced` did, but took 24 s against 19 s. On the 4.2.3 pages, output was identical or differed by a few formatting details (curly vs straight quotes, `$(N = 5000)$` vs `(N = 5000)`), and speed was level over three alternating rounds. MLX did garble one significance footnote (`*** p < 0.001; …` became `$p < {0.001}; *  * p…$`), which llama.cpp read correctly; with 4.5.6 both engines read it correctly, and gave identical Markdown on 10 pages of two papers, though MLX was slower in a single run (11.2 s vs 9.2 s for six pages).
  - **`advanced`: MLX is better.** It kept merged table cells as `rowspan`/`colspan`, where llama.cpp flattened them into rows of empty cells. Speed, median of three alternating rounds: MLX was ~18% faster on one paper's table pages (49 s vs 60 s, ahead in every round) and level on another's (54 s vs 52 s); single runs vary, and one earlier run had llama.cpp ahead. On one path diagram MinerU's built-in llama.cpp engine looped every time, writing 198 lines of repeated nodes into the chart's Mermaid block (43 s for that page, vs 8 s on MLX). Neither engine reconstructed that diagram's arrows correctly, but the figure image is kept in the output either way.
  - **Precision isn't the reason.** llama.cpp at 16-bit (`mradermacher/MinerU2.5-Pro-2605-1.2B-GGUF` F16, checked bit-identical to the official weights, run through `mineru-kit vlm-server --engine llama-cpp -m … --mmproj …`) gave the same results as 8-bit apart from a few cosmetic lines, at the same speed. It still flattened merged cells and still read the footnote correctly. The loop didn't occur through the server at either precision, so it comes from MinerU's built-in engine.
  - MLX comes from `mlx-vlm`, which MinerU (4.5.6 included) only accepts at 0.7.x.

**`MINERU_VIRTUAL_VRAM_SIZE` no longer matters on a Mac.** MinerU 3.x sized its batches from it, so the old `main.py` set it to 16. In 4.x the small-model batch ratio is fixed, and the variable only affects the `transformers`, vLLM and LMDeploy VLM engines, none of which run here by default. Leftover exports are harmless.

Other knobs:

- **Language**: there is no `-l` flag any more, and no language setting to replace it. Digital-born pages take their text from the PDF's text layer, so their language doesn't matter. For scans, the VLM (`standard`/`advanced`) or the bundled OCR model (`basic`) reads the language on its own. This repo has only tested English documents on 4.x, so check a few pages of a scanned Japanese or Korean document before converting a large batch.
- **OCR for scans**: with `--ocr-mode auto`, MinerU decides from the page content — pages without a text layer are OCR'd. Force OCR for a PDF with a broken or garbled text layer with `--ocr-mode ocr`; `--ocr-mode txt` always uses the text layer.
- **Speed over quality**: `--tier flash` skips the models on most digital-born pages. `--tier basic` skips the VLM, but on digital-born PDFs that rarely saves time (see [Tiers](#tiers)).

### Large documents (books, long reports)

- **There is no result timeout any more.** MinerU 3.x's CLI gave up after `MINERU_TASK_RESULT_TIMEOUT_SECONDS` (one hour); `mineru-kit parse` runs in-process and simply runs until it finishes.
- **Convert only the pages you need.** Page ranges are 1-based and can list several spans, and tables-heavy appendices are often better skipped or converted at a lower tier:

  ```bash
  uv run main.py book.pdf -p 1-833                      # main text only
  uv run main.py book.pdf -p 834-all --tier basic       # appendix, cheaper tier
  ```

- **Budget for it.** At the per-page costs above, a 900-page book takes roughly 25–30 minutes at `standard` (more if it is table-dense; a scanned, formula-heavy book took about 6 s/page in a four-page test, so closer to an hour and a half) and over two hours at `advanced`. MinerU 3.x's figures in this repo's history (8.6 s/page hybrid, 4.3 s/page pipeline) were measured on a formula-dense textbook, so they aren't directly comparable.

## Upgrading from MinerU 3.x

MinerU 4.0 rewrote the CLI. The old `mineru -p <input> -o <dir>` form no longer exists — `mineru` is now a document-library client (`mineru parse`, `mineru search`, …, defaulting to the first 10 pages), and stateless batch conversion moved to `mineru-kit parse`, which `main.py` wraps. Mapping of the old flags:

| MinerU 3.x / old `main.py` | MinerU 4.x / this `main.py` |
| --- | --- |
| `-b hybrid-engine` (default) | `--tier standard` (default) |
| `-b pipeline` | `--tier basic` (closest match), or `--tier flash` for speed |
| `-s 0 -e 4` (0-based, inclusive) | `-p 1-5` (1-based) |
| `-m auto` / `txt` / `ocr` | `--ocr-mode auto` / `txt` / `ocr` |
| `-l korean` etc. | removed — the VLM is multilingual |
| `-t false` (no tables) | removed |
| `MINERU_VIRTUAL_VRAM_SIZE=16` | not needed on Mac |
| `<out>/<name>/hybrid_auto/<name>.md` | `<out>/<name>/<name>.md` |

## Updating dependencies

Upgrade everything to the newest versions allowed by `pyproject.toml`:

```bash
uv lock --upgrade   # re-resolve uv.lock
uv sync             # install the updates
```

**The lock is for Apple Silicon Macs only.** `pyproject.toml` sets `environments = ["sys_platform == 'darwin' and platform_machine == 'arm64'"]` under `[tool.uv]`. Intel Macs are excluded because `docvortex` has no wheels for them, which makes a lock that includes them fail. On Linux and Windows, `mineru[all]` pulls in vLLM and LMDeploy, which pinned torch 2.10, and while the lock covered those platforms uv held the Mac to the same version: torch 2.10 instead of 2.15, and likewise older torchvision, numpy, pandas, ml-dtypes and setuptools (November 2026). Locking just macOS lets them reach their newest releases, with byte-identical Markdown at the same speed in testing, and cuts `uv.lock` from 270 packages to 126 (145 as of MinerU 4.5.6, with `mlx-vlm`). To run the project on x86-64 Linux, change the setting to `["sys_platform == 'linux' and platform_machine == 'x86_64'"]` and run `uv lock`. On Windows, use `["sys_platform == 'win32' and platform_machine == 'AMD64'"]` and also replace `mineru[all]` with `mineru[torch,webui]`, since LMDeploy's NVIDIA dependency fails to resolve. On either, export `MINERU_MODEL_VLM_ENGINE=auto`, because `main.py` otherwise asks for MLX. Both lock with MinerU 4.5.6, but neither has been run.

The rest of `uv tree --outdated` is capped by MinerU's or gradio's own bounds (`openai<3`, `tokenizers<0.24`, `tomlkit<0.15`, `safehttpx<0.2`; `mlx-vlm<0.8` because MinerU checks its version at runtime) and moves only when they do.

To upgrade only MinerU, use `uv lock --upgrade-package mineru` instead. Confirm the result with `uv run mineru version`. A new MinerU major version can change the CLI again (as 3 → 4 did), so `pyproject.toml` sets a floor but you should re-test `main.py` after a major upgrade.

To move to a newer Python patch release, `uv python install 3.13` then `uv sync --python 3.13` rebuilds `.venv` on it.

## Project layout

```
main.py          Converter entry point (mineru-kit parse wrapper: folder output, download and loading fixes, HF_TOKEN from .env, MLX as the VLM engine)
pyproject.toml   Project metadata and dependencies (mineru[all], Apple Silicon-only lock)
uv.lock          Pinned dependency versions
downloads/       Input documents and MinerU output
```
