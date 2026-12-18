"""Local input: a folder of page images or a .cbz/.zip file = one chapter."""
from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

from ..models import Chapter
from ..util import natural_key, slugify
from .base import Source

IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}


class LocalSource(Source):
    name = "local"

    @staticmethod
    def match(ref: str) -> bool:
        p = Path(ref)
        return p.is_dir() or (p.is_file() and p.suffix.lower() in {".cbz", ".zip"})

    def series_slug(self, ref: str) -> str:
        p = Path(ref).resolve()
        return slugify(p.parent.name if p.is_file() else p.parent.name or p.name)

    def chapter_from_ref(self, ref: str) -> Chapter:
        p = Path(ref)
        return Chapter(index=1, number=None, title=p.stem if p.is_file() else p.name, url=str(p.resolve()))

    def list_chapters(self, ref: str) -> list[Chapter]:
        return [self.chapter_from_ref(ref)]

    def fetch_pages(self, chapter: Chapter, dest: Path) -> list[Path]:
        src = Path(chapter.url)
        dest.mkdir(parents=True, exist_ok=True)
        out = []
        if src.is_dir():
            names = sorted((f for f in src.iterdir() if f.suffix.lower() in IMG_EXT), key=lambda f: natural_key(f.name))
            for i, f in enumerate(names):
                p = dest / f"{i:03d}{f.suffix.lower()}"
                if not p.exists():
                    shutil.copyfile(f, p)
                out.append(p)
        else:
            with zipfile.ZipFile(src) as z:
                names = sorted((n for n in z.namelist() if Path(n).suffix.lower() in IMG_EXT and not n.endswith("/")),
                               key=natural_key)
                for i, n in enumerate(names):
                    p = dest / f"{i:03d}{Path(n).suffix.lower()}"
                    if not p.exists():
                        p.write_bytes(z.read(n))
                    out.append(p)
        if not out:
            raise RuntimeError(f"no images found in {src}")
        return out
