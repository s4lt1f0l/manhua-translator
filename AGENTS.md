# AGENTS.md

Guide for AI coding agents working in this repo.

## What this is

A personal tool that translates manhua (Chinese comics) into **Vietnamese**, for private reading.
- Input: a link to a chapter, or a range of chapters.
- Output: **one file per chapter**.
- Every model is self-hosted, either on the user's laptop or on Google Colab. **No external translation/OCR APIs, ever** — not even as a fallback.

## Status (2026-12-19)

| Item | Status | Where |
|---|---|---|
| Design | Approved | `docs/superpowers/specs/2026-12-18-manhua-translator-design.md` |
| Implementation plan | Not written yet | — |
| Throwaway spike, approach B (everything on Colab T4) | Done | notebook `notebooks/spike_colab_B.ipynb`; results `docs/findings/2026-12-18-spike-colab-B.md` |
| Product code | Pipeline `mt` + CLI; 44 offline tests pass | Colab T4: ~2.5 min/chapter. Laptop OCR: ~13 s/chapter on the NPU, ~100 s with onnxruntime CPU (zh ch686) |

- **Chosen approach:** C — one codebase that runs on both the laptop and Colab. The spike tested B only.
- **Source (decided 2026-12-19): Chinese raw from guazimanhua.com** (`mt/sources/guazi.py`, `--src` auto = zh).
  - Its chapter numbers match mgeko's (raw 634 「千叶影儿登场」 = EN 634).
  - The English scanlation (mgeko) mistranslates names and terms, e.g. 古伯 → "Uncle Joe" and 九玄玲珑体 → "Ninth Perfect Profound Bridge". Use it only as a fallback.
  - Raw pages carry the publisher watermark 漫客栈. OCR misreads it (漫客拌/样/祥…), so `series.toml` junk drops it as a whole-bubble regex.
  - Chapter 1 opens with a credits page; junk patterns drop that too.
  - Cache dirs: `work/<series>/<label>` for zh, `<label>-en` for en. Output files: `<slug>_ch<label>_vi.html` for zh, `_en-vi.html` for en.

## Pipeline

One `mt translate` run, per chapter. The same code runs on the laptop and on Colab; only the devices differ.

```mermaid
flowchart TD
    IN["Input<br/>series URL + --chap 634-640 · chapter URL · folder · .cbz"]
    SRC["1 · Source adapter — mt/sources/<br/>guazi = zh raw (primary) · mgeko = en (fallback) · local<br/>list chapters · map site slug to series/ via series.toml aliases"]
    FETCH["2 · Fetch — public page images only<br/>dedupe mirror copies · verify with PIL"]
    STRIP["3 · Stitch — strip.py<br/>all pages into one vertical strip; page bounds kept"]
    OCR["4 · OCR — ocr.py<br/>RapidOCR on 1600 px windows, 400 px overlap<br/>LangRec CH or EN · CUDA, else Intel NPU / iGPU via OpenVINO, else CPU"]
    BUB["5 · Bubbles — bubbles.py<br/>drop lines with score below 0.6 · group lines into bubbles<br/>drop junk: 漫客栈 watermark, credits, scanlator links"]
    GLO["6 · Glossary — glossary.py<br/>series/&lt;slug&gt;/glossary.tsv = required · glossaries/*.tsv = hints<br/>only terms found in the batch; longest match first"]
    TR["7 · Translate — speakers.py + translate.py + llm.py<br/>llama-server on localhost · Qwen3-14B Q4_K_M<br/>optional speaker pass (--speakers, thinking): speaker → listener + pronoun tag, then pronoun repair · sound effects skipped<br/>examples.tsv style guide · last lines of the previous chapter as context<br/>batches of 25 bubbles + 20 lines of context · JSON reply<br/>low-score bubbles flagged; model answers empty → skip, original kept"]
    REN["8 · Render — render.py<br/>flat background: fill with its colour · else OpenCV inpaint<br/>typeset Vietnamese (font from series.toml, default Patrick Hand), wrap + shrink to fit"]
    EXP["9 · Export — export.py<br/>split back at page bounds · WebP q80, JPEG if a page is over 16383 px<br/>base64 into one self-contained HTML + reader JS"]
    OUT["output/&lt;slug&gt;_ch&lt;label&gt;_vi.html<br/>(_en-vi.html when the source is English)"]

    RAW[("raw/ + .complete")]
    OJ[("ocr.json")]
    TJ[("trans.json")]
    MJ[("metrics.json")]
    EDIT["hand-edit trans.json"]

    IN --> SRC --> FETCH --> STRIP --> OCR --> BUB --> GLO --> TR --> REN --> EXP --> OUT
    FETCH -.-> RAW
    BUB -.-> OJ
    TR -.-> TJ
    EXP -.-> MJ
    EDIT -. "mt render work/&lt;series&gt;/&lt;chapter&gt;" .-> REN
```

Each cached file lets a stage be skipped on a re-run: a Colab disconnect resumes where it stopped, and a failed chapter is logged and skipped while the rest continue. `--force` redoes OCR and translation (downloaded pages stay).

| Stage | Module | Cache in `work/<series>/<label>[-en]/` | Measured (ch633, Colab T4) | Laptop CPU |
|---|---|---|---|---|
| 1–2 Fetch | `sources/*.py` | `raw/`, `raw/.complete`, `meta.json` | 27.6 s | ~27 s |
| 3–5 Stitch + OCR + bubbles | `strip.py`, `ocr.py`, `bubbles.py` | `ocr.json` | 29.8 s | 70–120 s |
| 6–7 Glossary + translate | `glossary.py`, `translate.py`, `llm.py` | `trans.json` | 84 s (~19 tok/s), +50 s model load once per session | not measured (Vulkan) |
| 8–9 Render + export | `render.py`, `export.py` | `metrics.json` | ~4.5 s + ~9 s WebP encode | similar |

Total on Colab T4 is about 2.5 min per chapter once the model is loaded, so about 4–4.5 GPU-hours per 100 chapters.

## Layout

```
mt/                       the pipeline package
  sources/                site adapters: guazi (zh raw, primary), mgeko (en), local folder/.cbz; one file per site
  strip.py ocr.py         stitch pages into a vertical strip; windowed RapidOCR (GPU if onnxruntime-gpu works)
  ocr_openvino.py         runs the RapidOCR models on the Intel NPU / iGPU (fixed shapes; optional dependency)
  bubbles.py              filter lines, group them into bubbles, drop credits/watermarks
  glossary.py             required (series) and hint (genre) terms; whole-word matching, longest match first
  llm.py translate.py     llama-server lifecycle; batched JSON translation with glossary + context
  speakers.py             speaker pass: who says each bubble to whom + Vietnamese pronoun pair (off by default; `--speakers` to enable, ~3.5x slower)
  render.py export.py     erase/typeset; one self-contained HTML per chapter
  pipeline.py cli.py      cached stages in work/<series>/<chapter>/; `mt` command
tests/                    offline tests (fake OCR/LLM; fixtures = trimmed real mgeko / guazimanhua HTML)
series/<slug>/            glossary.tsv (required terms, EN + 中文 rows), series.toml (title, style, aliases, junk regexes, shared glossaries),
                          relations.tsv (character pairs + pronouns), examples.tsv (hand-written example lines, not from the comic)
glossaries/<name>.tsv     shared hint glossaries (xianxia-address.tsv)
notebooks/                colab_pipeline.ipynb (run the package), spike_colab_B.ipynb (historical spike)
docs/superpowers/specs/   design docs (Vietnamese)
docs/findings/            spike/benchmark results (Vietnamese)
TODO.md                   backlog (Vietnamese); update when tasks start/finish
docs/design-rules/        binding rules per component (Vietnamese); read before changing that component
                          output-html.md -> mt/export.py
fonts/                    lettering fonts, gitignored (personal-use licences); selected by `font` in series.toml or `--font`
dist/manhua-translator.zip  package zip for Colab upload (rebuild after code changes)
output/                   translated chapters, 1 file each (e.g. against-the-gods_ch634_vi.html)
```

## Commands

```
.venv/Scripts/python -m pytest -q                       # offline tests
mt list <series-or-chapter-url>
mt translate <chapter-url | folder | .cbz>              # one chapter
mt translate <series-url> --chap 634-640 [--parallel 2]   # e.g. https://www.guazimanhua.com/comic.php?id=28874
mt render work/<series>/<chapter>                       # after hand-editing trans.json
mt setup                                                # download llama.cpp + model + font into $MT_HOME
```

To rebuild the Colab zip, include `pyproject.toml`, `mt/**/*.py`, `series/**`, `glossaries/*.tsv`, and `fonts/*.ttf`. Paths must use forward slashes.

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
- Local LLM path: llama.cpp **Vulkan** build. Qwen3-8B is clearly worse than 14B (literal names, leftover Chinese), so prefer 14B on Colab.
- OCR: `pip install openvino` (extra `npu`) enables the NPU. `--ocr-device auto|cuda|npu|igpu|cpu`; auto prefers the NPU over
  the iGPU because llama.cpp uses the iGPU. The first run compiles the models (~15 s), cached in `%LOCALAPPDATA%/mt/ov_cache`.

**Colab T4** (driven via the Colab MCP). Gotchas, all hit in the spike:
- **Port 8080 is taken by Colab.** Run llama-server on another port, e.g. 8091.
- **The prebuilt llama.cpp CUDA 12.8 build needs the matching `cudart-llama-*` bundle**, plus `/usr/lib64-nvidia` in `LD_LIBRARY_PATH`.
  - Without them it **silently runs on CPU** (~1 tok/s).
  - Verify with `nvidia-smi memory.used`, or `llama-server --list-devices`. The default log never mentions CUDA.
- **Always check `proc.poll()` while waiting for `/health`.**
- **Never run two `mt translate` at once on a T4**: the second model load fails with CUDA out of memory. `pkill -f` from a
  `shell=True` call also matches its own shell and leaves the old run alive; kill by PID.
- **The first request after load is slow** (~14 t/s prompt). Steady state is ~630 t/s prompt and ~18 t/s generation (Qwen3-14B Q4_K_M).
- **If the MCP reconnects, the notebook UI may look empty** while the kernel and `/content` survive. Probe the kernel variables before re-running anything.
- **To get files back to the laptop**, use `google.colab.files.download(path)`. Files land in the user's `Downloads` folder.

**Single-file output:** JPEG max height is 65,535 px (WebP 16,383 px), and a chapter strip is 70k–106k px, so pages stay separate inside one self-contained HTML. Rules: `docs/design-rules/output-html.md`.

## Working conventions

- **The user writes Vietnamese.** Reply in Vietnamese. User-facing docs are in Vietnamese; code, comments and identifiers are in English.
- **Put throwaway work in the session scratchpad, not in the repo.** Only durable artifacts belong in the repo: notebooks, findings, glossaries, outputs.
- **Git remote:** github.com/s4lt1f0l/manhua-translator (PUBLIC). `work/`, `output/`, `dist/` are gitignored: never commit comic images or translations. Commit/push only when asked.
