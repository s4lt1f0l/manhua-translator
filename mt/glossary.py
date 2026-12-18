"""Glossaries (TSV: source_term<TAB>vi<TAB>origin<TAB>note).

- series/<slug>/glossary.tsv  -> kind "required": names/terms the model MUST use.
- glossaries/<name>.tsv       -> kind "hint": genre terms of address, used only when the context fits.
  Listed per series in series.toml: glossaries = ["xianxia-address"].

Matching is case-insensitive; Latin terms match whole words only. Once a longer term matches, its text is
masked so shorter terms it contains ("Senior" inside "Senior Brother") don't match the same words."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

LATIN = re.compile(r"[A-Za-z]")


@dataclass
class Term:
    source: str
    vi: str
    origin: str = "auto"
    note: str = ""
    kind: str = "required"  # "required" | "hint"

    def pattern(self) -> re.Pattern:
        esc = re.escape(self.source)
        return re.compile(rf"(?<![A-Za-z0-9]){esc}(?![A-Za-z0-9])" if LATIN.search(self.source) else esc, re.I)


def load_glossary(path: Path, kind: str = "required") -> list[Term]:
    path = Path(path)
    if not path.exists():
        return []
    terms = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        cols = raw.split("\t")
        if cols[0].strip() == "source_term" or len(cols) < 2 or not cols[1].strip():
            continue
        terms.append(Term(cols[0].strip(), cols[1].strip(),
                          cols[2].strip() if len(cols) > 2 and cols[2].strip() else "auto",
                          cols[3].strip() if len(cols) > 3 else "", kind))
    return terms


def relevant(terms: list[Term], texts: list[str]) -> list[Term]:
    """Terms occurring in the texts, in list order (put required terms first, longer before shorter)."""
    blob = "\n".join(texts)
    seen, out = set(), []
    for t in terms:
        key = t.source.lower()
        if key in seen:
            continue
        pat = t.pattern()
        if pat.search(blob):
            seen.add(key)
            out.append(t)
            blob = pat.sub(lambda m: " " * len(m.group(0)), blob)
    return out
