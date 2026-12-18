"""guazimanhua.com adapter: Chinese raws (zh). Pages are public <img class="reading-image"> tags; every page is
listed twice (two mirror folders hold identical files), so the list is de-duplicated by file name."""
from __future__ import annotations

import io
import re
from pathlib import Path, PurePosixPath
from urllib.parse import parse_qs, urlparse

from PIL import Image

from ..http import Http
from ..models import Chapter
from .base import Source

HOSTS = ("guazimanhua.com",)
BASE = "https://www.guazimanhua.com"
_TITLE = re.compile(r"第\s*(\d+)\s*[话話回]\s*(?:.*?\((\d+)\s*/\s*\d+\)\s*$)?")


def number_from_title(title: str) -> float | None:
    """'第634话 千叶影儿登场' -> 634.0; split parts '第792話 ...(1/2)' -> 792.0, '(2/2)' -> 792.1."""
    m = _TITLE.match(title.strip())
    if not m:
        return None
    n = float(m.group(1))
    return round(n + (int(m.group(2)) - 1) / 10, 1) if m.group(2) else n


def parse_chapter_list(html: str) -> list[Chapter]:
    """Numbered chapters, ascending; notices ('重要通知') and buttons without a chapter number are dropped."""
    seen: dict[str, Chapter] = {}
    for cid, title in re.findall(r'<a[^>]*href="/chapter\.php\?id=(\d+)"[^>]*>\s*([^<]+?)\s*</a>', html):
        n = number_from_title(title)
        if n is not None and cid not in seen:
            seen[cid] = Chapter(index=0, number=n, title=title, url=f"{BASE}/chapter.php?id={cid}")
    chapters = sorted(seen.values(), key=lambda c: c.number)
    for i, c in enumerate(chapters, 1):
        c.index = i
    return chapters


def parse_page_images(html: str) -> list[str]:
    """Reading-order page URLs from <img class="reading-image" data-page=N>, de-duplicated by file name."""
    pages = []
    for tag in re.findall(r"<img\b[^>]*>", html):
        if "reading-image" not in tag:
            continue
        src = re.search(r'\ssrc="([^"]+)"', tag)
        page = re.search(r'data-page="(\d+)"', tag)
        if src:
            pages.append((int(page.group(1)) if page else len(pages) + 1, src.group(1)))
    pages.sort(key=lambda p: p[0])
    out, names = [], set()
    for _, u in pages:
        name = PurePosixPath(urlparse(u).path).name
        if name not in names:
            names.add(name)
            out.append(u)
    return out


def comic_id(ref: str) -> str | None:
    p = urlparse(ref)
    return parse_qs(p.query).get("id", [None])[0] if p.path.endswith("/comic.php") else None


class GuaziSource(Source):
    name = "guazimanhua"
    lang = "zh"

    @staticmethod
    def match(ref: str) -> bool:
        host = urlparse(ref).hostname or ""
        return any(host == h or host.endswith("." + h) for h in HOSTS)

    def __init__(self, http: Http | None = None):
        self.http = http or Http(min_interval=0.5, headers={"Referer": BASE + "/"})
        self._html: dict[str, str] = {}

    def _get(self, url: str) -> str:
        if url not in self._html:
            self._html[url] = self.http.get(url).text
        return self._html[url]

    def _comic_id(self, ref: str) -> str:
        cid = comic_id(ref)
        if cid:
            return cid
        m = re.search(r'href="/comic\.php\?id=(\d+)"', self._get(ref))
        if not m:
            raise ValueError(f"cannot find the series link on {ref}")
        return m.group(1)

    def series_slug(self, ref: str) -> str:
        """Site-specific id; series.toml `aliases` maps it to the series folder (e.g. against-the-gods)."""
        return f"guazimanhua-{self._comic_id(ref)}"

    def list_chapters(self, ref: str) -> list[Chapter]:
        chapters = parse_chapter_list(self._get(f"{BASE}/comic.php?id={self._comic_id(ref)}"))
        if not chapters:
            raise RuntimeError(f"no chapters found at {ref} (layout changed?)")
        return chapters

    def chapter_from_ref(self, ref: str) -> Chapter | None:
        if not urlparse(ref).path.endswith("/chapter.php"):
            return None
        m = re.search(r"<title>\s*[^<]*?(第\s*\d+\s*[话話回][^<|]*)", self._get(ref))
        title = m.group(1).replace("在线阅读", "").strip() if m else ref
        return Chapter(index=0, number=number_from_title(title), title=title, url=ref)

    def fetch_pages(self, chapter: Chapter, dest: Path) -> list[Path]:
        urls = parse_page_images(self._get(chapter.url))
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
