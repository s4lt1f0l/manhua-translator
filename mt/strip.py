"""Vertical strip: stitch chapter pages, slice into overlapping windows, split back at page bounds."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image


def load_pages(paths: list[Path]) -> list[np.ndarray]:
    """RGB arrays, all resized to the widest page's width (keeps aspect ratio)."""
    pages = [np.array(Image.open(p).convert("RGB")) for p in paths]
    width = max(p.shape[1] for p in pages)
    out = []
    for p in pages:
        if p.shape[1] != width:
            h = round(p.shape[0] * width / p.shape[1])
            p = np.array(Image.fromarray(p).resize((width, h), Image.LANCZOS))
        out.append(p)
    return out


def stitch(pages: list[np.ndarray]) -> tuple[np.ndarray, list[int]]:
    """Returns the strip and page boundaries [0, h0, h0+h1, ..., H]."""
    bounds = [0]
    for p in pages:
        bounds.append(bounds[-1] + p.shape[0])
    return np.concatenate(pages, 0), bounds


def split(strip: np.ndarray, bounds: list[int]) -> list[np.ndarray]:
    return [strip[bounds[i]:bounds[i + 1]] for i in range(len(bounds) - 1)]


def windows(height: int, win: int = 1600, overlap: int = 400) -> list[tuple[int, int, int, int]]:
    """(y0, y1, core_lo, core_hi). Cores tile [0, height) exactly once, so a detection is kept
    only by the window whose core contains its centre."""
    if win <= overlap:
        raise ValueError("win must be larger than overlap")
    out, y = [], 0
    while True:
        y1 = min(y + win, height)
        lo = y + (overlap // 2 if y > 0 else 0)
        hi = y1 - (overlap // 2 if y1 < height else 0)
        out.append((y, y1, lo, hi))
        if y1 >= height:
            return out
        y += win - overlap


def page_of(bounds: list[int], y: float) -> int:
    return max(0, int(np.searchsorted(bounds, y, side="right")) - 1)
