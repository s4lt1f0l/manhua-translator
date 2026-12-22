"""Turn OCR lines into speech bubbles: filter noise, group neighbouring lines, join text, drop credits."""
from __future__ import annotations

import re

from .models import Bubble, Line

CJK = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")
LATIN = re.compile(r"[A-Za-z]")
# Sound effects drawn on the art (咚, 轰隆, 啪…) stay untranslated. Spoken interjections (嗯, 哦, 呃, 啊, 哈哈) and
# action captions (点头, 惊) are not listed on purpose: they are translated.
SFX = re.compile(r"[咚轰隆砰嘭呯叮铛嗒哒滋嗞吱啪噗嗡唰嗖咻咔嚓喀哗锵铿铮哐咣噼嘎嘀]+|叮当|当当+|沙沙+"
                 r"|[冬涮划]")  # single characters OCR reads instead of 咚 / 唰
# scanlator credits / site promos; matched on the text and on the text with spaces removed
DEFAULT_JUNK = [r"scans\b", r"\.(com|net|org|xyz|io|cc)\b", r"website", r"fasterupdate", r"discord", r"patreon",
                r"readon\w*\.", r"漫画台"]


def compile_junk(extra: list[str] | None = None) -> re.Pattern:
    return re.compile("|".join(DEFAULT_JUNK + list(extra or [])), re.I)


def filter_lines(lines: list[Line], lang: str, min_score: float = 0.6) -> list[Line]:
    keep = []
    for ln in lines:
        if ln.score < min_score or not ln.text:
            continue
        if lang == "en" and (not LATIN.search(ln.text) or CJK.search(ln.text)):
            continue  # CJK on an English scan = site watermark
        if lang == "zh" and not CJK.search(ln.text):
            continue
        keep.append(ln)
    return keep


def group_lines(lines: list[Line]) -> list[list[Line]]:
    """Union lines that are vertically adjacent (< 0.9 line height apart), horizontally aligned,
    and of similar height. Returns groups with lines sorted top to bottom."""
    n = len(lines)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    bbs = [ln.bb for ln in lines]
    for i in range(n):
        a = bbs[i]
        ha = a[3] - a[1]
        for j in range(i + 1, n):
            b = bbs[j]
            hb = b[3] - b[1]
            vgap = max(b[1] - a[3], a[1] - b[3])
            xov = min(a[2], b[2]) - max(a[0], b[0])
            cxd = abs((a[0] + a[2]) / 2 - (b[0] + b[2]) / 2)
            if (vgap < 0.9 * min(ha, hb)
                    and (xov > 0 or cxd < 0.5 * max(a[2] - a[0], b[2] - b[0]))
                    and abs(ha - hb) < 0.6 * max(ha, hb)):
                parent[find(i)] = find(j)
    groups: dict[int, list[Line]] = {}
    for i, ln in enumerate(lines):
        groups.setdefault(find(i), []).append(ln)
    return [sorted(g, key=lambda ln: ln.bb[1]) for g in groups.values()]


def join_text(texts: list[str], lang: str) -> str:
    if lang == "zh":
        return "".join(t.strip() for t in texts)
    out = ""
    for t in texts:
        t = t.strip()
        if out.endswith("-") and not out.endswith(" -"):
            out = out[:-1] + t  # "CO-" + "URAGE" -> "COURAGE"
        else:
            out = (out + " " + t).strip()
    return out


def is_sfx(src: str) -> bool:
    """True when a Chinese bubble holds nothing but a sound effect (punctuation ignored)."""
    return bool(SFX.fullmatch("".join(CJK.findall(src)))) and not LATIN.search(src)


def _meaningful(src: str, lang: str) -> bool:
    if lang == "zh":
        return bool(CJK.search(src))
    return len(LATIN.findall(src)) >= 2


def build_bubbles(lines: list[Line], lang: str, junk: re.Pattern | None = None, min_score: float = 0.6) -> list[Bubble]:
    junk = junk or compile_junk()
    bubbles = []
    for g in group_lines(filter_lines(lines, lang, min_score)):
        src = join_text([ln.text for ln in g], lang)
        if junk.search(src) or junk.search(src.replace(" ", "")) or not _meaningful(src, lang):
            continue
        # a watermark printed right next to a bubble gets grouped with it: drop that line, keep the dialogue
        kept = [ln for ln in g if not junk.search(ln.text)]
        if len(kept) < len(g):
            g, src = kept, join_text([ln.text for ln in kept], lang)
            if not _meaningful(src, lang):
                continue
        bb = [int(min(ln.bb[0] for ln in g)), int(min(ln.bb[1] for ln in g)),
              int(max(ln.bb[2] for ln in g)), int(max(ln.bb[3] for ln in g))]
        bubbles.append(Bubble(id=0, bb=bb, src=src, lines=g))
    bubbles.sort(key=lambda b: ((b.bb[1] + b.bb[3]) / 2, b.bb[0]))
    for i, b in enumerate(bubbles):
        b.id = i
    return bubbles
