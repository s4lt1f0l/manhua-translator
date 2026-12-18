"""Pick the adapter for a URL or local path."""
from __future__ import annotations

from .base import Source
from .guazi import GuaziSource
from .local import LocalSource
from .mgeko import MgekoSource

ADAPTERS: list[type[Source]] = [MgekoSource, GuaziSource]


def get_source(ref: str) -> Source:
    if LocalSource.match(ref):
        return LocalSource()
    for cls in ADAPTERS:
        if cls.match(ref):
            return cls()
    supported = ", ".join(["local folder / .cbz"] + [c.name for c in ADAPTERS])
    raise ValueError(f"unsupported source {ref!r}. Supported: {supported}")


__all__ = ["Source", "LocalSource", "MgekoSource", "GuaziSource", "get_source", "ADAPTERS"]
