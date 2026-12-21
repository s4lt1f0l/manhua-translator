"""Erase source text and typeset the Vietnamese translation on the strip.

Uniform-background bubbles (most speech bubbles): flat fill with the background colour, then grow the
text box over the flat area. Anything else: Telea inpaint on the line polygons + outlined text."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .models import Bubble

UNIFORM_STD = 20     # grey-level std of the ring around the text below which the background counts as flat
MAX_FONT, MIN_FONT = 36, 10


def ring(img: np.ndarray, x0: int, y0: int, x1: int, y1: int, pad: int = 6) -> np.ndarray:
    X0, Y0 = max(x0 - pad, 0), max(y0 - pad, 0)
    X1, Y1 = min(x1 + pad, img.shape[1]), min(y1 + pad, img.shape[0])
    m = np.ones((Y1 - Y0, X1 - X0), bool)
    m[max(y0 - Y0, 0):max(y1 - Y0, 0), max(x0 - X0, 0):max(x1 - X0, 0)] = False
    return img[Y0:Y1, X0:X1][m]


def grow(img: np.ndarray, bb: list[int], color: np.ndarray, max_grow: int = 80, tol: int = 30) -> list[int]:
    """Expand bb in 4px steps while the new edge strip is (97%) the background colour."""
    x0, y0, x1, y1 = bb

    def flat(region: np.ndarray) -> bool:
        return region.size > 0 and (np.abs(region.astype(int) - color).max(-1) < tol).mean() > 0.97

    for _ in range(max_grow // 4):
        moved = False
        if x0 >= 4 and flat(img[y0:y1, x0 - 4:x0]):
            x0 -= 4; moved = True
        if x1 + 4 <= img.shape[1] and flat(img[y0:y1, x1:x1 + 4]):
            x1 += 4; moved = True
        if y0 >= 4 and flat(img[y0 - 4:y0, x0:x1]):
            y0 -= 4; moved = True
        if y1 + 4 <= img.shape[0] and flat(img[y1:y1 + 4, x0:x1]):
            y1 += 4; moved = True
        if not moved:
            break
    return [x0, y0, x1, y1]


@lru_cache(maxsize=64)
def _font(path: str | None, size: int):
    if path and Path(path).exists():
        return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)


# Comic fonts often lack typographic punctuation; used only for characters the font does not have.
SUBSTITUTES = {"·": " - ", "–": "-", "—": "-", "…": "...", "“": '"', "”": '"', "‘": "'", "’": "'", "~": "-"}


@lru_cache(maxsize=4096)
def _has_glyph(path: str, ch: str) -> bool:
    f = _font(path, 40)
    return bytes(f.getmask(ch)) != bytes(f.getmask("\uffff"))  # U+FFFF always draws the missing-glyph box


def fit_charset(text: str, font_path: str | None) -> str:
    """Replace punctuation missing from the font so no empty boxes are drawn."""
    if not font_path or not Path(font_path).exists():
        return text
    return "".join(SUBSTITUTES.get(c, c) if not c.isspace() and not _has_glyph(font_path, c) else c for c in text)


def wrap(text: str, font, width: float) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        t = (cur + " " + word).strip()
        if font.getlength(t) <= width or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = word
    return lines + ([cur] if cur else [])


def fit(text: str, width: float, height: float, font_path: str | None) -> tuple[object, list[str], int]:
    """Largest font size whose word-wrapped text fits the box (falls back to MIN_FONT)."""
    for size in range(MAX_FONT, MIN_FONT - 1, -1):
        f = _font(font_path, size)
        lines = wrap(text, f, width)
        lh = int(size * 1.12)
        if lh * len(lines) <= height and max(f.getlength(ln) for ln in lines) <= width:
            break
    return f, lines, lh


def clean(strip: np.ndarray, out: np.ndarray, b: Bubble) -> tuple[list[int], np.ndarray | None]:
    """Erase b's text in `out`. Returns (text box, flat colour or None)."""
    H, W = strip.shape[:2]
    x0, y0, x1, y1 = b.bb
    r = ring(strip, x0, y0, x1, y1)
    if r.size and r.mean(-1).std() < UNIFORM_STD:
        color = np.median(r, 0).astype(np.uint8)
        out[max(y0 - 3, 0):y1 + 3, max(x0 - 3, 0):x1 + 3] = color
        g = grow(strip, [x0, y0, x1, y1], color)
        m = 6
        return [g[0] + m, g[1] + m, g[2] - m, g[3] - m], color
    Y0, Y1, X0, X1 = max(y0 - 40, 0), min(y1 + 40, H), max(x0 - 40, 0), min(x1 + 40, W)
    mask = np.zeros((Y1 - Y0, X1 - X0), np.uint8)
    for ln in b.lines:
        cv2.fillPoly(mask, [np.array([[x - X0, y - Y0] for x, y in ln.box], np.int32)], 255)
    mask = cv2.dilate(mask, np.ones((7, 7), np.uint8))
    out[Y0:Y1, X0:X1] = cv2.inpaint(np.ascontiguousarray(out[Y0:Y1, X0:X1]), mask, 5, cv2.INPAINT_TELEA)
    return [x0 - 8, y0 - 4, x1 + 8, y1 + 4], None


def render(strip: np.ndarray, bubbles: list[Bubble], font_path: str | None) -> np.ndarray:
    out = strip.copy()
    todo = [b for b in bubbles if b.vi and not b.skip]
    boxes = [clean(strip, out, b) for b in todo]
    pil = Image.fromarray(out)
    draw = ImageDraw.Draw(pil)
    for b, (box, color) in zip(todo, boxes):
        x0, y0, x1, y1 = box
        w, h = max(x1 - x0, 20), max(y1 - y0, 12)
        f, lines, lh = fit(fit_charset(b.vi, font_path), w, h, font_path)
        if color is not None:
            fill, stroke, sfill = ((0, 0, 0) if color.mean() > 128 else (255, 255, 255)), 0, None
        else:
            fill, stroke, sfill = (0, 0, 0), 3, (255, 255, 255)
        ty = y0 + (h - lh * len(lines)) / 2
        for ln in lines:
            draw.text((x0 + (w - f.getlength(ln)) / 2, ty), ln, font=f, fill=fill, stroke_width=stroke, stroke_fill=sfill)
            ty += lh
    return np.array(pil)
