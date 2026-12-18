import zipfile
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from mt.models import Chapter
from mt.sources import LocalSource, MgekoSource, get_source
from mt.sources.mgeko import number_from_title, number_from_url, parse_chapter_list, parse_page_images
from mt.util import parse_range, select_chapters

FIX = Path(__file__).parent / "fixtures"


def test_parse_range():
    assert parse_range("633") == (633.0, 633.0)
    assert parse_range("600-699") == (600.0, 699.0)
    assert parse_range(" 560.5 ") == (560.5, 560.5)
    for bad in ["", "abc", "10-5", "1,2"]:
        with pytest.raises(ValueError):
            parse_range(bad)


def test_select_chapters_includes_half_chapters_in_range_only():
    chs = [Chapter(i, n, str(n), "") for i, n in enumerate([559, 560, 560.5, 561], 1)]
    assert [c.label for c in select_chapters(chs, "560")] == ["560"]
    assert [c.label for c in select_chapters(chs, "560-561")] == ["560", "560.5", "561"]
    assert select_chapters(chs, "900") == []


def test_mgeko_numbers():
    assert number_from_title("633-eng-li") == 633.0
    assert number_from_title("560-5-eng-li") == 560.5
    assert number_from_url("https://www.mgeko.cc/reader/en/against-the-gods-reuploaded-chapter-560-5-eng-li/") == 560.5
    assert number_from_url("https://www.mgeko.cc/reader/en/against-the-gods-chapter-813-eng-li/") == 813.0


def test_mgeko_chapter_list_sorted_ascending():
    chs = parse_chapter_list((FIX / "mgeko_all_chapters.html").read_text(encoding="utf-8"), "https://www.mgeko.cc")
    assert [c.label for c in chs] == ["0", "1", "560.5", "633", "813"]
    assert [c.index for c in chs] == [1, 2, 3, 4, 5]
    assert chs[3].url == "https://www.mgeko.cc/reader/en/against-the-gods-reuploaded-chapter-633-eng-li/"


def test_mgeko_page_images_skip_site_credits():
    urls = parse_page_images((FIX / "mgeko_reader.html").read_text(encoding="utf-8"))
    assert len(urls) == 4
    assert urls[0].endswith("/chapter-633/0.jpg") and urls[-1].endswith("/chapter-633/54.jpg")
    assert not any("credits" in u for u in urls)


def test_get_source(tmp_path):
    assert isinstance(get_source("https://www.mgeko.cc/manga/against-the-gods/"), MgekoSource)
    assert isinstance(get_source(str(tmp_path)), LocalSource)
    with pytest.raises(ValueError, match="unsupported"):
        get_source("https://example.com/comic/1")


def test_mgeko_chapter_from_reader_link():
    ch = MgekoSource().chapter_from_ref("https://www.mgeko.cc/reader/en/against-the-gods-reuploaded-chapter-633-eng-li/")
    assert ch.label == "633"
    assert MgekoSource().chapter_from_ref("https://www.mgeko.cc/manga/against-the-gods/") is None


def _img(path: Path, color: int):
    Image.fromarray(np.full((20, 10, 3), color, np.uint8)).save(path)


def test_local_folder_natural_order(tmp_path):
    src = tmp_path / "ch1"
    src.mkdir()
    for name, c in [("10.png", 10), ("2.png", 2), ("1.png", 1)]:
        _img(src / name, c)
    s = LocalSource()
    ch = s.chapter_from_ref(str(src))
    pages = s.fetch_pages(ch, tmp_path / "raw")
    assert [int(np.array(Image.open(p))[0, 0, 0]) for p in pages] == [1, 2, 10]


def test_local_cbz(tmp_path):
    for c in (1, 2):
        _img(tmp_path / f"{c}.png", c)
    cbz = tmp_path / "c.cbz"
    with zipfile.ZipFile(cbz, "w") as z:
        z.write(tmp_path / "2.png", "p/2.png")
        z.write(tmp_path / "1.png", "p/1.png")
    s = LocalSource()
    pages = s.fetch_pages(s.chapter_from_ref(str(cbz)), tmp_path / "raw")
    assert [int(np.array(Image.open(p))[0, 0, 0]) for p in pages] == [1, 2]
