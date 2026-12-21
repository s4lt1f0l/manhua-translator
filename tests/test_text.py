import numpy as np

from mt.bubbles import build_bubbles, compile_junk, group_lines, join_text
from mt.glossary import load_glossary, relevant
from mt.models import Line
from mt.ocr import ocr_strip
from mt.strip import page_of, split, stitch, windows


def L(x0, y0, x1, y1, text, score=0.97):
    return Line(box=[[x0, y0], [x1, y0], [x1, y1], [x0, y1]], text=text, score=score)


def test_windows_cores_tile_the_strip_exactly():
    for h in (500, 1600, 1601, 106401):
        ws = windows(h, 1600, 400)
        assert ws[0][2] == 0 and ws[-1][3] == h
        assert all(a[3] == b[2] for a, b in zip(ws, ws[1:]))
        assert all(y1 - y0 <= 1600 for y0, y1, _, _ in ws)


def test_ocr_strip_keeps_overlap_detection_once():
    strip = np.zeros((3000, 100, 3), np.uint8)

    offsets = iter(y0 for y0, _, _, _ in windows(3000, 1600, 400))

    def fake(tile):  # one line at absolute y=1300..1340: visible in windows starting at 0 and 1200
        y0 = next(offsets)
        top = 1300
        if y0 <= top and top + 40 <= y0 + tile.shape[0]:
            t = top - y0
            return [([[0, t], [50, t], [50, t + 40], [0, t + 40]], "HELLO", 0.9)]
        return []

    lines = ocr_strip(strip, fake, 1600, 400)
    assert len(lines) == 1 and lines[0].box[0][1] == 1300


def test_stitch_split_roundtrip_and_page_of():
    pages = [np.full((h, 4, 3), i, np.uint8) for i, h in enumerate([5, 7, 3])]
    strip, bounds = stitch(pages)
    assert bounds == [0, 5, 12, 15]
    assert all((a == b).all() for a, b in zip(split(strip, bounds), pages))
    assert [page_of(bounds, y) for y in (0, 4.9, 5, 14)] == [0, 0, 1, 2]


def test_join_text_hyphen_and_zh():
    assert join_text(["MY CO-", "URAGE HAS", "GROWN"], "en") == "MY COURAGE HAS GROWN"
    assert join_text(["WAIT -", "NO"], "en") == "WAIT - NO"
    assert join_text(["你好", "世界"], "zh") == "你好世界"


def test_group_lines_one_bubble_vs_two():
    a = [L(100, 100, 200, 120, "I DON'T"), L(95, 124, 205, 144, "KNOW")]
    far = [L(100, 400, 200, 420, "HMPH!")]
    side = [L(600, 102, 700, 122, "OTHER")]
    groups = group_lines(a + far + side)
    assert sorted(len(g) for g in groups) == [1, 1, 2]


def test_build_bubbles_filters_credits_watermarks_and_noise():
    lines = [
        L(10, 10, 300, 30, "READ ON CYPHERSCANS.XYZ FOR FASTER UPDATES"),
        L(10, 200, 200, 220, "漫画台"),                       # CJK watermark on an EN scan
        L(10, 400, 200, 420, "LONG TIME NO SEE,"), L(10, 424, 200, 444, "CANG SHITIAN"),
        L(10, 700, 40, 720, "C"),                              # single letter noise
        L(10, 900, 200, 920, "qumank"),                       # series junk
        L(10, 1100, 200, 1120, "GARBLED", score=0.4),          # below min_score
    ]
    bs = build_bubbles(lines, "en", compile_junk(["quma"]))
    assert [b.src for b in bs] == ["LONG TIME NO SEE, CANG SHITIAN"]
    assert bs[0].id == 0 and bs[0].bb == [10, 400, 200, 444]


def test_build_bubbles_drops_watermark_line_grouped_with_dialogue():
    lines = [L(10, 10, 130, 40, "漫客胖"), L(10, 50, 300, 80, "劳烦瑾月姑娘"), L(10, 84, 300, 114, "转交神后")]
    bs = build_bubbles(lines, "zh", compile_junk([r"^\W*漫客[栈胖]\W*$"]))
    assert [(b.src, b.bb) for b in bs] == [("劳烦瑾月姑娘转交神后", [10, 50, 300, 114])]


def test_glossary_load_and_relevant(tmp_path):
    p = tmp_path / "g.tsv"
    p.write_text("# comment\nsource_term\tvi\torigin\tnote\nEternal Heaven God Emperor\tTrụ Thiên Thần Đế\tauto\t\n"
                 "Eternal Heaven\tTrụ Thiên\tuser\t\nYun Che\tVân Triệt\n\nbad line without tab\n", encoding="utf-8")
    terms = load_glossary(p)
    assert [(t.source, t.vi, t.origin) for t in terms] == [
        ("Eternal Heaven God Emperor", "Trụ Thiên Thần Đế", "auto"), ("Eternal Heaven", "Trụ Thiên", "user"),
        ("Yun Che", "Vân Triệt", "auto")]
    # longer term masks the shorter one it contains; the short one still matches on its own elsewhere
    assert [t.vi for t in relevant(terms, ["WELCOME, ETERNAL HEAVEN GOD EMPEROR!"])] == ["Trụ Thiên Thần Đế"]
    assert [t.vi for t in relevant(terms, ["ETERNAL HEAVEN GOD EMPEROR", "THE ETERNAL HEAVEN REALM"])] == [
        "Trụ Thiên Thần Đế", "Trụ Thiên"]
    assert load_glossary(tmp_path / "missing.tsv") == []


def test_shared_xianxia_glossary_word_boundaries_and_masking():
    from pathlib import Path
    hints = load_glossary(Path(__file__).parents[1] / "glossaries" / "xianxia-address.tsv", kind="hint")
    assert len(hints) > 100 and all(t.kind == "hint" for t in hints)
    got = {t.source: t.vi for t in relevant(hints, ["SENIOR BROTHER, THE SECT MASTER WANTS YOU.", "MISSION FAILED"])}
    assert got == {"Senior Brother": "Sư huynh", "Sect Master": "Tông chủ"}   # no "Senior", "Master", "Miss"
    got = {t.source: t.vi for t in relevant(hints, ["THANK YOU, SENIOR!", "师兄, 前辈"])}
    assert got == {"Senior": "Tiền bối", "师兄": "sư huynh", "前辈": "tiền bối"}
