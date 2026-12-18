"""mgeko.cc adapter. Pages are plain public <img class="mgr-page"> URLs; image host wants a Referer."""
from __future__ import annotations

import io
import re
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image

from ..http import Http
from ..models import Chapter
from .base import Source

HOSTS = ("mgeko.cc", "mgeko.com")


def number_from_title(title: str) -> float | None:
    """'633-eng-li' -> 633.0, '560-5-eng-li' -> 560.5."""
    m = re.match(r"\s*(\d+)(?:[-.](\d+))?", title)
    if not m:
        return None
    return float(f"{m.group(1)}.{m.group(2)}" if m.group(2) else m.group(1))


def number_from_url(url: str) -> float | None:
    m = re.search(r"chapter-(\d+)(?:-(\d+))?-", urlparse(url).path)
    if not m:
        return None
    return float(f"{m.group(1)}.{m.group(2)}" if m.group(2) else m.group(1))


def parse_chapter_list(html: str, base: str) -> list[Chapter]:
    items = re.findall(r'<a href="(/reader/[^"]+)"[^>]*>.*?<strong class="chapter-title">\s*([^<]+?)\s*</strong>',
                       html, re.S)
    chapters = [Chapter(index=0, number=number_from_title(t), title=t, url=base + u) for u, t in items]
    chapters.sort(key=lambda c: (c.number is None, c.number or 0.0))
    for i, c in enumerate(chapters, 1):
        c.index = i
    return chapters


def parse_page_images(html: str) -> list[str]:
    """Page image URLs in reading order; skips the site's own credits banner."""
    urls = []
    for tag in re.findall(r"<img\b[^>]*>", html):
        if 'mgr-page' not in tag:
            continue
        src = re.search(r'\ssrc="([^"]+)"', tag)
        if not src or "credits" in tag.lower():
            continue
        urls.append(src.group(1))
    return urls


class MgekoSource(Source):
    name = "mgeko"

    @staticmethod
    def match(ref: str) -> bool:
        host = urlparse(ref).hostname or ""
        return any(host == h or host.endswith("." + h) for h in HOSTS)

    def __init__(self, http: Http | None = None):
        self.http = http or Http(min_interval=0.5, headers={"Referer": "https://www.mgeko.cc/"})

    @staticmethod
    def _base(ref: str) -> str:
        p = urlparse(ref)
        return f"{p.scheme}://{p.netloc}"

    def series_slug(self, ref: str) -> str:
        m = re.search(r"/manga/([^/]+)", urlparse(ref).path)
        if m:
            return m.group(1)
        m = re.search(r'href="/manga/([^/"]+)/"', self.http.get(ref).text)
        if not m:
            raise ValueError(f"cannot find the series link on {ref}")
        return m.group(1)

    def list_chapters(self, ref: str) -> list[Chapter]:
        slug = self.series_slug(ref)
        html = self.http.get(f"{self._base(ref)}/manga/{slug}/all-chapters/").text
        chapters = parse_chapter_list(html, self._base(ref))
        if not chapters:
            raise RuntimeError(f"no chapters found for series {slug!r} (layout changed?)")
        return chapters

    def chapter_from_ref(self, ref: str) -> Chapter | None:
        if "/reader/" not in urlparse(ref).path:
            return None
        n = number_from_url(ref)
        return Chapter(index=0, number=n, title=urlparse(ref).path.rstrip("/").rsplit("/", 1)[-1], url=ref)

    def fetch_pages(self, chapter: Chapter, dest: Path) -> list[Path]:
        urls = parse_page_images(self.http.get(chapter.url).text)
        if not urls:
            raise RuntimeError(f"no page images at {chapter.url} (locked chapter or layout changed?)")
        dest.mkdir(parents=True, exist_ok=True)
        paths = []
        for i, u in enumerate(urls):
            ext = Path(urlparse(u).path).suffix.lower() or ".jpg"
            p = dest / f"{i:03d}{ext}"
            if not p.exists():
                data = self.http.get(u, headers={"Referer": chapter.url}).content
                Image.open(io.BytesIO(data)).verify()  # raises on HTML error pages / truncated files
                tmp = p.with_suffix(p.suffix + ".part")
                tmp.write_bytes(data)
                tmp.replace(p)
            paths.append(p)
        return paths
