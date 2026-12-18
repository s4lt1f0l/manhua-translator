# AGENTS.md

Guide for AI coding agents working in this repo.

## What this is

A personal tool that translates manhua (Chinese comics) into **Vietnamese**, for private reading.
- Input: a link to a chapter, or a range of chapters.
- Output: **one file per chapter**.
- Every model is self-hosted, either on the user's laptop or on Google Colab. **No external translation/OCR APIs, ever** — not even as a fallback.

## Status (2026-12-18)

| Item | Status | Where |
|---|---|---|
| Design | Approved | `docs/superpowers/specs/2026-12-18-manhua-translator-design.md` |
| Implementation plan | Not written yet | — |
| Throwaway spike, approach B (everything on Colab T4) | Done | notebook `notebooks/spike_colab_B.ipynb`; results `docs/findings/2026-12-18-spike-colab-B.md` |
| Product code | Pipeline written: package `mt` + CLI; 31 offline tests pass | Laptop: CPU OCR of ch633 takes 120 s. A full run on Colab is still pending |

- **Chosen approach:** C — one codebase that runs on both the laptop and Colab. The spike tested B only.
- **Open question:** the real source is an **English scanlation** (mgeko.cc), not Chinese raw. The design only covers Chinese.
  - Confirm with the user before planning the OCR and glossary stages.

## Layout

```
mt/                       the pipeline package
  sources/                site adapters: mgeko, local folder/.cbz (add a file per new site)
  strip.py ocr.py         stitch pages into a vertical strip; windowed RapidOCR (GPU if onnxruntime-gpu works)
  bubbles.py              filter lines, group them into bubbles, drop credits/watermarks
  glossary.py             required (series) and hint (genre) terms; whole-word matching, longest match first
  llm.py translate.py     llama-server lifecycle; batched JSON translation with glossary + context
  render.py export.py     erase/typeset; one self-contained HTML per chapter
  pipeline.py cli.py      cached stages in work/<series>/<chapter>/; `mt` command
tests/                    offline tests (fake OCR/LLM; fixtures = trimmed real mgeko HTML)
series/<slug>/            glossary.tsv (required terms), series.toml (title, style, junk regexes, shared glossaries)
glossaries/<name>.tsv     shared hint glossaries (xianxia-address.tsv)
notebooks/                colab_pipeline.ipynb (run the package), spike_colab_B.ipynb (historical spike)
docs/superpowers/specs/   design docs (Vietnamese)
docs/findings/            spike/benchmark results (Vietnamese)
docs/design-rules/        binding rules per component (Vietnamese); read before changing that component
                          output-html.md -> mt/export.py
dist/manhua-translator.zip  package zip for Colab upload (rebuild after code changes)
output/                   translated chapters, 1 file each (e.g. against-the-gods_ch633_vi.html)
```

## Commands

```
.venv/Scripts/python -m pytest -q                       # offline tests
mt list <series-or-chapter-url>
mt translate <chapter-url | folder | .cbz>              # one chapter
mt translate <series-url> --chap 634-640 [--parallel 2]
mt render work/<series>/<chapter>                       # after hand-editing trans.json
mt setup                                                # download llama.cpp + model + font into $MT_HOME
```

To rebuild the Colab zip, include `pyproject.toml`, `mt/**/*.py`, `series/**`, and `glossaries/*.tsv`. Paths must use forward slashes.

## Hard rules

- **No calls to hosted AI/translation/OCR services.** llama.cpp on `localhost` is fine.
- **Free public chapters only.** No paywalls, logins, captcha solving, or token forging.
  - Running page JS, decoding image lists, and un-scrambling tiles are allowed.
- **Proper names must use Hán-Việt** and stay consistent across chapters. `glossary.tsv` is the source of truth.
  - Rows with `origin=user` must never be overwritten by tools.
- **Leave scanlator watermarks and credits in the image.** Just don't translate them.

## Glossary format (`series/<slug>/glossary.tsv` = required, `glossaries/<name>.tsv` = hints)

- Lines starting with `#` are comments.
- Header row: `source_term<TAB>vi<TAB>origin<TAB>note`.
- `source_term` is matched case-insensitively as a substring of the OCR text.
- List longer terms before shorter ones they contain.
- `origin` is `user` (confirmed by the reader) or `auto` (added by a tool or agent; needs review).

## Environment facts

**Laptop:** Windows 11, Core Ultra 7 155H, Intel Arc iGPU + NPU, 32 GB RAM, **no NVIDIA/CUDA**, Python 3.12.
- Local LLM path: llama.cpp **Vulkan** build. ONNX models: OpenVINO or CPU.

**Colab T4** (driven via the Colab MCP). Gotchas, all hit in the spike:
- **Port 8080 is taken by Colab.** Run llama-server on another port, e.g. 8091.
- **The prebuilt llama.cpp CUDA 12.8 build needs the matching `cudart-llama-*` bundle**, plus `/usr/lib64-nvidia` in `LD_LIBRARY_PATH`.
  - Without them it **silently runs on CPU** (~1 tok/s).
  - Verify with `nvidia-smi memory.used`, or `llama-server --list-devices`. The default log never mentions CUDA.
- **Always check `proc.poll()` while waiting for `/health`.**
- **The first request after load is slow** (~14 t/s prompt). Steady state is ~630 t/s prompt and ~18 t/s generation (Qwen3-14B Q4_K_M).
- **If the MCP reconnects, the notebook UI may look empty** while the kernel and `/content` survive. Probe the kernel variables before re-running anything.
- **To get files back to the laptop**, use `google.colab.files.download(path)`. Files land in the user's `Downloads` folder.

**Single-file output:** JPEG max height is 65,535 px, and a chapter strip is about 106k px. Use a self-contained HTML (pages as base64 `<img>`), or PDF/CBZ.

## Working conventions

- **The user writes Vietnamese.** Reply in Vietnamese. User-facing docs are in Vietnamese; code, comments and identifiers are in English.
- **Put throwaway work in the session scratchpad, not in the repo.** Only durable artifacts belong in the repo: notebooks, findings, glossaries, outputs.
- **Git remote:** github.com/s4lt1f0l/manhua-translator (PUBLIC). `work/`, `output/`, `dist/` are gitignored: never commit comic images or translations. Commit/push only when asked.
