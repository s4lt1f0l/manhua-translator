"""Chapter pipeline with per-stage cache in work/<series>/<chapter>/:

  raw/            page images            (fetch)      skip if raw/.complete exists
  ocr.json        bubbles, no translation (ocr)       skip if exists
  trans.json      bubbles + vi            (translate)  skip if exists; hand-edit then `mt render`
  metrics.json    timings, tokens, counts
  -> output/<series>_ch<label>_vi.html   (render + export, always re-run: cheap)

--force re-runs ocr/translate. The LLM server starts only if some chapter needs translation and is shared
by all chapters of the run."""
from __future__ import annotations

import logging
import time
import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

from . import runtime
from .bubbles import build_bubbles, compile_junk
from .export import write_html
from .glossary import load_glossary, load_relations
from .models import Bubble, Chapter
from .render import render
from .sources import Source
from .strip import load_pages, split, stitch
from .translate import load_examples, translate_bubbles
from .util import read_json, write_json

log = logging.getLogger(__name__)


@dataclass
class Settings:
    src_lang: str = "en"
    work_dir: Path = Path("work")
    out_dir: Path = Path("output")
    series_dir: Path = Path("series")
    glossary_dir: Path = Path("glossaries")  # shared genre glossaries (hints)
    model: str | None = None         # MODELS key or .gguf path; default depends on GPU
    llm_url: str | None = None       # use an already running llama-server instead of starting one
    port: int = 8091
    parallel: int = 1                # concurrent translation batches (llama-server -np)
    batch: int = 25
    require_gpu: bool = True
    ocr_device: str = "auto"         # auto | cuda | npu | igpu | cpu
    force: bool = False
    speakers: bool = False           # speaker pass (thinking) before translation: ~3.5x GPU time, see docs/findings/2026-12-22-speaker-pass.md
    prior_lines: int = 8             # last bubbles of the previous chapter used as context
    win: int = 1600
    overlap: int = 400
    font: str | None = None          # lettering font (path or file in fonts/); overrides series.toml
    image_format: str = "webp"     # webp | jpeg (embedded page images)
    image_quality: int = 80


@dataclass
class SeriesConfig:
    slug: str
    title: str
    style: str | None = None
    junk: list[str] = field(default_factory=list)
    glossaries: list[str] = field(default_factory=list)  # names of shared hint glossaries
    font: str | None = None          # lettering font, see runtime.resolve_font

    @classmethod
    def load(cls, series_dir: Path, slug: str) -> "SeriesConfig":
        p = Path(series_dir) / slug / "series.toml"
        d = tomllib.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        return cls(slug=slug, title=d.get("title", slug.replace("-", " ").title()), style=d.get("style"),
                   junk=list(d.get("junk", [])), glossaries=list(d.get("glossaries", [])), font=d.get("font"))


def resolve_slug(series_dir: Path, slug: str) -> str:
    """Map a site-specific slug (e.g. guazimanhua-28874) to the series folder listing it in `aliases`."""
    if (Path(series_dir) / slug).is_dir():
        return slug
    for toml in sorted(Path(series_dir).glob("*/series.toml")):
        if slug in tomllib.loads(toml.read_text(encoding="utf-8")).get("aliases", []):
            return toml.parent.name
    return slug


class Runner:
    def __init__(self, settings: Settings, source: Source, slug: str):
        self.s = settings
        self.source = source
        self.series = SeriesConfig.load(settings.series_dir, slug)
        self.glossary = load_glossary(Path(settings.series_dir) / slug / "glossary.tsv")
        self.relations = load_relations(Path(settings.series_dir) / slug / "relations.tsv")
        self.examples = load_examples(Path(settings.series_dir) / slug / "examples.tsv")
        n_required = len(self.glossary)
        for name in self.series.glossaries:
            path = Path(settings.glossary_dir) / f"{name}.tsv"
            if not path.exists():
                log.warning("shared glossary %s not found", path)
            self.glossary += load_glossary(path, kind="hint")
        self.junk = compile_junk(self.series.junk)
        self._ocr = None
        self._server = None
        self._llm = None
        log.info("series %s: %d required terms, %d hints, %d relations, %d examples",
                 slug, n_required, len(self.glossary) - n_required, len(self.relations), len(self.examples))

    # lazily created heavy components -------------------------------------------------
    @property
    def ocr(self):
        if self._ocr is None:
            from .ocr import RapidOcrEngine
            self._ocr = RapidOcrEngine(self.s.src_lang, self.s.ocr_device)
        return self._ocr

    @property
    def llm(self):
        if self._llm is None:
            from .llm import LlamaServer, LlmClient
            url = self.s.llm_url
            if not url:
                server, libs = runtime.ensure_llama()
                model = runtime.ensure_model(self.s.model or runtime.default_model())
                self._server = LlamaServer(server, model, port=self.s.port, parallel=self.s.parallel,
                                           ctx=(20480 if self.s.speakers else 8192) * max(1, self.s.parallel), lib_dirs=libs,
                                           log_path=runtime.home() / "llama-server.log",
                                           require_gpu=self.s.require_gpu).start()
                url = self._server.url
            self._llm = LlmClient(url)
        return self._llm

    def close(self) -> None:
        if self._server:
            self._server.stop()
            self._server = None

    # stages ----------------------------------------------------------------------------
    # Chinese raws are the primary source: plain names. English scanlations get a "-en" cache dir and "_en-vi" file.
    def chapter_dir(self, ch: Chapter) -> Path:
        return Path(self.s.work_dir) / self.series.slug / (ch.label if self.s.src_lang == "zh" else f"{ch.label}-en")

    def output_path(self, ch: Chapter) -> Path:
        tag = "vi" if self.s.src_lang == "zh" else "en-vi"
        return Path(self.s.out_dir) / f"{self.series.slug}_ch{ch.label}_{tag}.html"

    def prior_bubbles(self, ch: Chapter) -> list[Bubble]:
        """Last translated bubbles of the previous chapter (same source language), if it was translated."""
        if ch.number is None or ch.number != int(ch.number) or self.s.prior_lines <= 0:
            return []
        prev = Chapter(index=0, number=ch.number - 1, title="", url="")
        p = self.chapter_dir(prev) / "trans.json"
        if not p.exists():
            return []
        bs = [b for b in (Bubble.from_dict(d) for d in read_json(p)) if b.vi and not b.skip]
        return bs[-self.s.prior_lines:]

    def fetch(self, ch: Chapter) -> list[Path]:
        raw = self.chapter_dir(ch) / "raw"
        done = raw / ".complete"
        if done.exists():
            return [raw / n for n in done.read_text(encoding="utf-8").split()]
        paths = self.source.fetch_pages(ch, raw)
        done.write_text("\n".join(p.name for p in paths), encoding="utf-8")
        return paths

    def run_chapter(self, ch: Chapter) -> Path:
        cdir = self.chapter_dir(ch)
        cdir.mkdir(parents=True, exist_ok=True)
        m: dict = {"chapter": ch.label, "url": ch.url}
        t = time.time()
        paths = self.fetch(ch)
        m["fetch_s"] = round(time.time() - t, 1)
        write_json(cdir / "meta.json", {"series": self.series.slug, "title": self.series.title, "chapter": ch.label,
                                        "url": ch.url, "src_lang": self.s.src_lang, "pages": [p.name for p in paths]})
        strip, bounds = stitch(load_pages(paths))
        m.update(pages=len(paths), strip_height=int(strip.shape[0]))

        ocr_json, trans_json = cdir / "ocr.json", cdir / "trans.json"
        if self.s.force or not ocr_json.exists():
            from .ocr import ocr_strip
            t = time.time()
            lines = ocr_strip(strip, self.ocr, self.s.win, self.s.overlap)
            bubbles = build_bubbles(lines, self.s.src_lang, self.junk)
            m["ocr_s"] = round(time.time() - t, 1)
            m["ocr_device"] = self.ocr.device
            write_json(ocr_json, [b.to_dict() for b in bubbles])
            log.info("ch%s: %d pages, %d bubbles, OCR %.0fs", ch.label, len(paths), len(bubbles), m["ocr_s"])
        bubbles = [Bubble.from_dict(d) for d in read_json(ocr_json)]

        if not bubbles and (self.s.force or not trans_json.exists()):
            write_json(trans_json, [])  # no text: don't start the LLM for nothing
        elif self.s.force or not trans_json.exists():
            stats = translate_bubbles(bubbles, self.llm, self.glossary, self.series.title, self.s.src_lang,
                                      self.series.style, self.s.batch, parallel=self.s.parallel,
                                      relations=self.relations, examples=self.examples,
                                      prior=self.prior_bubbles(ch), speakers=self.s.speakers)
            m["translate_s"] = stats.seconds
            m["llm"] = {"calls": stats.calls, "prompt_tokens": stats.prompt_tokens, "gen_tokens": stats.gen_tokens,
                        "retries": stats.retries, "gen_tps": stats.gen_tps,
                        "speakers_labelled": stats.labelled, "speakers_s": stats.speaker_seconds,
                        "address_repaired": stats.repaired}
            if self._server:
                m["llm"]["model_load_s"] = getattr(self._server, "load_s", None)
            write_json(trans_json, [b.to_dict() for b in bubbles])
            log.info("ch%s: translated %d bubbles in %.0fs (%d calls)", ch.label, len(bubbles), stats.seconds, stats.calls)
        m.update(self._render(cdir, strip, bounds, ch))
        bubbles = [Bubble.from_dict(d) for d in read_json(trans_json)]
        scores = [ln.score for b in bubbles for ln in b.lines]
        m.update(bubbles=len(bubbles), skipped=sum(1 for b in bubbles if b.skip),
                 low_conf=sum(1 for b in bubbles if b.score < 0.85),
                 ocr_score_mean=round(float(np.mean(scores)), 3) if scores else None)
        old = read_json(cdir / "metrics.json") if (cdir / "metrics.json").exists() else {}
        write_json(cdir / "metrics.json", {**old, **m})
        return self.output_path(ch)

    def _render(self, cdir: Path, strip: np.ndarray, bounds: list[int], ch: Chapter) -> dict:
        t = time.time()
        bubbles = [Bubble.from_dict(d) for d in read_json(cdir / "trans.json")]
        out = render(strip, bubbles, str(runtime.resolve_font(self.s.font or self.series.font)))
        m = {"render_s": round(time.time() - t, 1)}
        t = time.time()
        dest = write_html(split(out, bounds), f"{self.series.title} – Chương {ch.label}", self.output_path(ch),
                          self.s.image_quality, self.s.image_format)
        m.update(export_s=round(time.time() - t, 1), output=str(dest), output_mb=round(dest.stat().st_size / 1e6, 2))
        log.info("ch%s -> %s (%.1f MB)", ch.label, dest, m["output_mb"])
        return m

    def run(self, chapters: list[Chapter]) -> list[Path]:
        done, failed = [], []
        try:
            for i, ch in enumerate(chapters, 1):
                log.info("[%d/%d] chapter %s", i, len(chapters), ch.label)
                try:
                    done.append(self.run_chapter(ch))
                except KeyboardInterrupt:
                    raise
                except Exception as e:
                    log.exception("chapter %s failed: %s", ch.label, e)
                    failed.append(ch.label)
        finally:
            self.close()
        if failed:
            log.warning("failed chapters: %s (re-run to retry; finished stages are cached)", ", ".join(failed))
        return done


def render_dir(cdir: Path, settings: Settings) -> Path:
    """Re-render a chapter from its work dir (after editing trans.json)."""
    from .sources.local import LocalSource
    cdir = Path(cdir)
    meta = read_json(cdir / "meta.json")
    settings = replace(settings, src_lang=meta.get("src_lang", settings.src_lang))
    runner = Runner(settings, LocalSource(), meta["series"])
    ch = chapter_from_label(meta["chapter"], meta["url"])
    strip, bounds = stitch(load_pages([cdir / "raw" / n for n in meta["pages"]]))
    m = runner._render(cdir, strip, bounds, ch)
    write_json(cdir / "metrics.json", {**(read_json(cdir / "metrics.json") if (cdir / "metrics.json").exists() else {}), **m})
    return Path(m["output"])


def chapter_from_label(label: str, url: str = "") -> Chapter:
    """Inverse of Chapter.label ('633', '560.5', 'idx3')."""
    if label.startswith("idx"):
        return Chapter(index=int(label[3:]), number=None, title=label, url=url)
    return Chapter(index=0, number=float(label), title=label, url=url)
