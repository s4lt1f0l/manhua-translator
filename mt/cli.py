"""Command line: mt list | fetch | translate | render | setup."""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from . import runtime
from .pipeline import Runner, Settings, render_dir, resolve_slug
from .sources import get_source
from .util import select_chapters

log = logging.getLogger("mt")


def _chapters(source, ref: str, spec: str | None):
    if spec:
        chapters = select_chapters(source.list_chapters(ref), spec)
        if not chapters:
            raise SystemExit(f"no chapter matches --chap {spec}. Use `mt list {ref}` to see available chapters.")
        return chapters
    ch = source.chapter_from_ref(ref)
    if ch is None:
        raise SystemExit("this link is a series page: add --chap N or --chap A-B")
    return [ch]


def _settings(a, source) -> Settings:
    return Settings(src_lang=a.src or (source.lang if source else "en"), work_dir=Path(a.work), out_dir=Path(a.out), series_dir=Path(a.series_dir),
                    glossary_dir=Path(a.glossary_dir), model=a.model, llm_url=a.llm_url, port=a.port, parallel=a.parallel, batch=a.batch,
                    require_gpu=not a.cpu, ocr_device=a.ocr_device, font=a.font, force=getattr(a, "force", False),
                    speakers=getattr(a, "speakers", False))


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # Chinese titles: Windows consoles default to cp1252
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(prog="mt", description="Translate manhua chapters to Vietnamese with local models.")
    sub = p.add_subparsers(dest="cmd", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--work", default="work", help="cache dir for intermediate files (default: work)")
    common.add_argument("--out", default="output", help="where chapter files go (default: output)")
    common.add_argument("--series-dir", default="series", help="glossary/config dir (default: series)")
    common.add_argument("--glossary-dir", default="glossaries", help="shared genre glossaries (default: glossaries)")
    common.add_argument("--series", help="override the series slug (folder name under --series-dir)")
    common.add_argument("--src", choices=["en", "zh"], help="source language (default: from the site: guazimanhua=zh, mgeko=en)")
    common.add_argument("--model", help=f"{'/'.join(runtime.MODELS)} or a .gguf path (default: 14b with NVIDIA, else 8b)")
    common.add_argument("--llm-url", help="use a running llama-server, e.g. http://127.0.0.1:8091")
    common.add_argument("--port", type=int, default=8091, help="llama-server port (8080 is taken on Colab)")
    common.add_argument("--parallel", type=int, default=1, help="concurrent translation batches (default: 1)")
    common.add_argument("--batch", type=int, default=25, help="bubbles per LLM call (default: 25)")
    common.add_argument("--cpu", action="store_true", help="allow llama.cpp to run without a GPU")
    common.add_argument("--ocr-device", choices=["auto", "cuda", "npu", "igpu", "cpu"], default="auto",
                        help="where OCR runs (default: auto = cuda, npu, igpu, cpu; npu/igpu need `pip install openvino`)")
    common.add_argument("--font", help="lettering font: .ttf path or file name in fonts/ (default: series.toml, else Patrick Hand)")
    common.add_argument("-v", "--verbose", action="store_true")

    s = sub.add_parser("list", parents=[common], help="list chapters of a series")
    s.add_argument("ref")
    s = sub.add_parser("fetch", parents=[common], help="download chapter images only")
    s.add_argument("ref")
    s.add_argument("--chap")
    s = sub.add_parser("translate", parents=[common], help="fetch + OCR + translate + render -> one file per chapter")
    s.add_argument("ref", help="chapter/series URL, image folder or .cbz")
    s.add_argument("--chap", help="chapter number or range, e.g. 633 or 600-699")
    s.add_argument("--force", action="store_true", help="redo OCR and translation even if cached")
    s.add_argument("--speakers", action="store_true",
                   help="label speaker -> listener before translating, then repair pronouns (~3.5x slower)")
    s = sub.add_parser("render", parents=[common], help="re-render a chapter after editing its trans.json")
    s.add_argument("chapter_dir")
    s = sub.add_parser("setup", parents=[common], help="download llama.cpp, model and font into the cache")

    a = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO,
                        format="%(asctime)s %(levelname).1s %(message)s", datefmt="%H:%M:%S")

    if a.cmd == "setup":
        server, _ = runtime.ensure_llama()
        model = runtime.ensure_model(a.model or runtime.default_model())
        font = runtime.ensure_font()
        print(f"llama-server: {server}\nmodel: {model}\nfont: {font}")
        return 0
    if a.cmd == "render":
        print(render_dir(Path(a.chapter_dir), _settings(a, None)))
        return 0

    source = get_source(a.ref)
    if a.cmd == "list":
        for c in source.list_chapters(a.ref):
            print(f"{c.label:>8}  {c.title}  {c.url}")
        return 0
    slug = a.series or resolve_slug(Path(a.series_dir), source.series_slug(a.ref))
    runner = Runner(_settings(a, source), source, slug)
    chapters = _chapters(source, a.ref, a.chap)
    if a.cmd == "fetch":
        for ch in chapters:
            print(ch.label, len(runner.fetch(ch)), "pages")
        return 0
    outputs = runner.run(chapters)
    for o in outputs:
        print(o)
    return 0 if len(outputs) == len(chapters) else 1


if __name__ == "__main__":
    sys.exit(main())
