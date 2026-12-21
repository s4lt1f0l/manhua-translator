"""Glossaries (TSV: source_term<TAB>vi<TAB>origin<TAB>note).

- series/<slug>/glossary.tsv   -> kind "required": names/terms the model MUST use.
- series/<slug>/relations.tsv  -> character relationships and Vietnamese pronoun pairs, matched across the chapter.
- glossaries/<name>.tsv        -> kind "hint": genre terms of address, used only when the context fits.
  Listed per series in series.toml: glossaries = ["xianxia-address"].

Matching is case-insensitive; Latin terms match whole words only. Once a longer term matches, its text is
masked so shorter terms it contains ("Senior" inside "Senior Brother") don't match the same words."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

LATIN = re.compile(r"[A-Za-z]")


def _term_pattern(source: str) -> re.Pattern:
    esc = re.escape(source)
    return re.compile(rf"(?<![A-Za-z0-9]){esc}(?![A-Za-z0-9])" if LATIN.search(source) else esc, re.I)


@dataclass
class Term:
    source: str
    vi: str
    origin: str = "auto"
    note: str = ""
    kind: str = "required"  # "required" | "hint"

    def pattern(self) -> re.Pattern:
        return _term_pattern(self.source)


@dataclass
class Relation:
    triggers: tuple[str, ...]
    pair: str
    address: str
    origin: str = "auto"

    def matches(self, blob: str) -> bool:
        return any(_term_pattern(t).search(blob) for t in self.triggers)


def load_relations(path: Path) -> list[Relation]:
    """Load character relationship rows (TSV: triggers<TAB>pair<TAB>address<TAB>origin).
    `triggers` is a `|`-separated list of source terms; a row applies whenever any trigger appears."""
    path = Path(path)
    if not path.exists():
        return []
    rels = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        cols = raw.split("\t")
        if cols[0].strip() == "triggers" or len(cols) < 3 or not cols[2].strip():
            continue
        triggers = tuple(t.strip() for t in cols[0].split("|") if t.strip())
        if not triggers:
            continue
        rels.append(Relation(triggers, cols[1].strip(), cols[2].strip(),
                             cols[3].strip() if len(cols) > 3 and cols[3].strip() else "auto"))
    return rels


def relevant_relations(relations: list[Relation], texts: list[str]) -> list[Relation]:
    blob = "\n".join(texts)
    return [r for r in relations if r.matches(blob)]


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
