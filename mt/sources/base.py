"""Source adapter interface: one adapter per site, plus local folders/.cbz."""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from ..models import Chapter


class Source(ABC):
    name: str = "base"
    lang: str = "en"  # language of the text in the pages: en | zh

    @staticmethod
    def match(ref: str) -> bool:
        return False

    @abstractmethod
    def series_slug(self, ref: str) -> str:
        """Stable folder name for the series (glossary lives in series/<slug>/)."""

    @abstractmethod
    def list_chapters(self, ref: str) -> list[Chapter]:
        """All chapters, ascending by number."""

    def chapter_from_ref(self, ref: str) -> Chapter | None:
        """If `ref` points at a single chapter, return it without listing the series."""
        return None

    @abstractmethod
    def fetch_pages(self, chapter: Chapter, dest: Path) -> list[Path]:
        """Download (or copy) the chapter's page images into `dest`, in reading order."""
