import base64
import json
import re
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from mt import pipeline, runtime
from mt.export import write_html
from mt.models import Bubble, Line
from mt.pipeline import Runner, Settings, render_dir
from mt.render import fit, fit_charset, render, wrap
from mt.sources import LocalSource


def bubble_page(text_rows=(("HELLO THERE", 100),)):
    """White page with black 'text' bars (stand-ins for lettering) inside a white bubble on grey art."""
    img = Image.new("RGB", (400, 600), (90, 90, 90))
    d = ImageDraw.Draw(img)
    d.ellipse([40, 40, 360, 300], fill=(255, 255, 255), outline=(0, 0, 0), width=3)
    for _, y in text_rows:
        d.rectangle([120, y, 280, y + 18], fill=(0, 0, 0))
    return np.array(img)


def test_wrap_and_fit_respect_box():
    f, lines, lh = fit("Ha ha ha, ta không biết can đảm của ta có tăng lên hay không", 150, 120, None)
    assert lh * len(lines) <= 120 and all(f.getlength(ln) <= 150 for ln in lines)
    assert wrap("one", f, 1) == ["one"]  # a single long word is never dropped


def test_render_erases_source_and_draws_translation():
    strip = bubble_page()
    b = Bubble(0, [120, 100, 281, 119], "HELLO THERE", [Line([[120, 100], [281, 100], [281, 119], [120, 119]], "HELLO THERE", 0.99)],
               vi="Xin chào")
    out = render(strip, [b], None)
    inside = out[60:280, 80:320]
    assert (strip[100:119, 120:281] == 0).all()
    assert out[60:280, 80:320].min() == 0          # some text was drawn
    bar_was = (strip[100:119, 120:281].mean(-1) < 50).mean()
    bar_now = (out[100:119, 120:281].mean(-1) < 50).mean()
    assert bar_was == 1.0 and bar_now < 0.5        # the black bar (source text) is mostly gone
    assert inside.shape == (220, 240, 3)


def test_missing_punctuation_is_substituted(monkeypatch, tmp_path):
    font = tmp_path / "f.ttf"
    font.write_bytes(b"")
    monkeypatch.setattr("mt.render._has_glyph", lambda path, ch: ch not in "·–")
    assert fit_charset("Tây Vực·Long Giới – à…", str(font)) == "Tây Vực - Long Giới - à…"
    assert fit_charset("a·b", None) == "a·b"


def test_resolve_font_prefers_named_file_and_falls_back(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MT_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(runtime, "ensure_font", lambda: Path("default.ttf"))
    (tmp_path / "fonts").mkdir()
    (tmp_path / "fonts" / "x.ttf").write_bytes(b"")
    assert runtime.resolve_font("x.ttf") == Path("fonts/x.ttf")
    assert runtime.resolve_font("missing.ttf") == runtime.resolve_font(None) == Path("default.ttf")


def test_render_leaves_skipped_bubbles_untouched():
    strip = bubble_page()
    b = Bubble(0, [120, 100, 281, 119], "X", [], vi=None, skip="unreadable")
    assert (render(strip, [b], None) == strip).all()


def test_write_html_single_file(tmp_path):
    pages = [np.full((30, 20, 3), c, np.uint8) for c in (0, 128, 255)]
    p = write_html(pages, "T <1>", tmp_path / "x.html")
    h = p.read_text(encoding="utf-8")
    imgs = re.findall(r'data:image/webp;base64,([^"]+)', h)
    assert len(imgs) == 3 and "<title>T &lt;1&gt;</title>" in h
    im = Image.open(__import__("io").BytesIO(base64.b64decode(imgs[1])))
    assert im.format == "WEBP" and im.size == (20, 30)
    # scroll-position key is the title as a JS string literal, with "<" escaped so it can't close the script
    assert '"mt-pos:" + "T \\u003c1>"' in h and "</script>" in h.split("mt-pos:")[1]
    assert "data:image/jpeg" in write_html(pages, "T", tmp_path / "j.html", fmt="jpeg").read_text(encoding="utf-8")


def test_write_html_tall_page_falls_back_to_jpeg(tmp_path):
    h = write_html([np.zeros((16400, 4, 3), np.uint8)], "T", tmp_path / "t.html").read_text(encoding="utf-8")
    assert "data:image/jpeg;base64," in h and "data:image/webp" not in h


class FakeOCR:
    device = "cpu"

    def __init__(self):
        self.calls = 0

    def __call__(self, tile):
        self.calls += 1
        dets = []
        if tile.shape[1] <= 200:
            return dets
        rows = np.where((tile[:, 200].mean(-1) < 20))[0]       # black text bars cross column 200
        if len(rows):
            groups = np.split(rows, np.where(np.diff(rows) > 1)[0] + 1)
            for g in groups:
                if len(g) >= 10:
                    dets.append(([[120, g[0]], [281, g[0]], [281, g[-1]], [120, g[-1]]], "HELLO YUN CHE", 0.95))
        return dets


class EchoLLM:
    def __init__(self):
        self.prompts = []

    def chat(self, system, user, think=False):
        self.prompts.append(user)
        if think:  # speaker pass
            n = len(re.findall(r"^\d+\. ", user.split("Gán cho các bóng sau:\n", 1)[1], re.M))
            return "<think>…</think>" + json.dumps({str(i + 1): "Mộ Dung → Vân Triệt | ta/ngươi" for i in range(n)}), {}
        n = len(re.findall(r"^\d+\. ", user.split("Dịch:\n", 1)[1], re.M))
        return json.dumps({str(i + 1): "Chào Vân Triệt" for i in range(n)}), {"prompt_n": 1, "predicted_n": 1}


@pytest.fixture
def chapter_folder(tmp_path):
    src = tmp_path / "myseries" / "ch1"
    src.mkdir(parents=True)
    Image.fromarray(bubble_page()).save(src / "01.png")
    Image.fromarray(np.full((300, 400, 3), 90, np.uint8)).save(src / "02.png")  # page without text
    sd = tmp_path / "series" / "myseries"
    sd.mkdir(parents=True)
    (sd / "glossary.tsv").write_text("Yun Che\tVân Triệt\tuser\t\n", encoding="utf-8")
    (sd / "series.toml").write_text('title = "My Series"\n', encoding="utf-8")
    return src


def test_pipeline_end_to_end_with_cache_and_rerender(tmp_path, chapter_folder, monkeypatch):
    monkeypatch.setattr(runtime, "ensure_font", lambda: tmp_path / "no-font.ttf")
    s = Settings(work_dir=tmp_path / "work", out_dir=tmp_path / "out", series_dir=tmp_path / "series", speakers=True)
    src = LocalSource()
    r = Runner(s, src, "myseries")
    ocr, llm = FakeOCR(), EchoLLM()
    r._ocr, r._llm = ocr, llm
    ch = src.chapter_from_ref(str(chapter_folder))
    out = r.run([ch])
    assert out == [tmp_path / "out" / "myseries_chidx1_en-vi.html"]
    html = out[0].read_text(encoding="utf-8")
    assert html.count("data:image/webp;base64,") == 2 and "My Series" in html
    cdir = tmp_path / "work" / "myseries" / "idx1-en"
    trans = json.loads((cdir / "trans.json").read_text(encoding="utf-8"))
    assert [b["vi"] for b in trans] == ["Chào Vân Triệt"]
    assert [b["who"] for b in trans] == ["Mộ Dung → Vân Triệt | ta/ngươi"]
    assert "Yun Che = Vân Triệt" in llm.prompts[0]  # speaker pass sees the names too
    assert "1. [Mộ Dung → Vân Triệt | ta/ngươi] HELLO YUN CHE" in llm.prompts[1]
    m = json.loads((cdir / "metrics.json").read_text(encoding="utf-8"))
    assert m["pages"] == 2 and m["bubbles"] == 1 and m["llm"]["calls"] == 2 and m["llm"]["speakers_labelled"] == 1

    # second run: OCR and translation come from cache
    r2 = Runner(s, src, "myseries")
    r2._ocr, r2._llm = FakeOCR(), EchoLLM()
    r2.run([ch])
    assert r2._ocr.calls == 0 and r2._llm.prompts == []

    # hand-edit translation, re-render without OCR/LLM
    trans[0]["vi"] = "Đã sửa tay"
    (cdir / "trans.json").write_text(json.dumps(trans, ensure_ascii=False), encoding="utf-8")
    assert render_dir(cdir, s) == out[0]


def test_chapter_without_text_does_not_start_llm(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, "ensure_font", lambda: tmp_path / "no-font.ttf")
    src_dir = tmp_path / "s" / "c"
    src_dir.mkdir(parents=True)
    Image.fromarray(np.full((200, 100, 3), 90, np.uint8)).save(src_dir / "1.png")
    s = Settings(work_dir=tmp_path / "w", out_dir=tmp_path / "o", series_dir=tmp_path / "series")
    src = LocalSource()
    r = Runner(s, src, "s")
    r._ocr = FakeOCR()
    monkeypatch.setattr(Runner, "llm", property(lambda self: pytest.fail("LLM must not start")))
    assert len(r.run([src.chapter_from_ref(str(src_dir))])) == 1


def test_prior_bubbles_come_from_previous_chapter(tmp_path):
    from mt.models import Chapter
    s = Settings(work_dir=tmp_path / "w", series_dir=tmp_path / "series", src_lang="zh", prior_lines=2)
    r = Runner(s, LocalSource(), "s")
    d = tmp_path / "w" / "s" / "9"
    d.mkdir(parents=True)
    rows = [{"id": i, "bb": [0, 0, 1, 1], "src": f"句{i}", "vi": f"câu {i}", "skip": None} for i in range(4)]
    rows[3]["vi"], rows[3]["skip"] = None, "sfx"
    (d / "trans.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    assert [b.vi for b in r.prior_bubbles(Chapter(0, 10.0, "", ""))] == ["câu 1", "câu 2"]
    assert r.prior_bubbles(Chapter(0, 12.0, "", "")) == []  # no ch11
    assert r.prior_bubbles(Chapter(3, None, "", "")) == []


def test_chapter_from_label_roundtrip():
    for label in ("633", "560.5", "idx3"):
        assert pipeline.chapter_from_label(label).label == label
