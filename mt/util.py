"""Small helpers: chapter ranges, slugs, JSON IO, natural sort."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .models import Chapter


def parse_range(spec: str) -> tuple[float, float]:
    """'120' -> (120, 120); '120-135' -> (120, 135); '560.5' allowed."""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(?:-\s*(\d+(?:\.\d+)?)\s*)?", spec or "")
    if not m:
        raise ValueError(f"invalid chapter range {spec!r}: use e.g. 120 or 120-135")
    a = float(m.group(1))
    b = float(m.group(2)) if m.group(2) else a
    if b < a:
        raise ValueError(f"invalid chapter range {spec!r}: end before start")
    return a, b


def select_chapters(chapters: list[Chapter], spec: str) -> list[Chapter]:
    """Chapters whose number (or index when the number is unknown) lies in the inclusive range."""
    a, b = parse_range(spec)
    return [c for c in chapters if a <= (c.number if c.number is not None else c.index) <= b]


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "series"


def natural_key(s: str) -> list:
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def read_json(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path: Path, data) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)
