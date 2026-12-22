"""Plain data types shared by all stages (and their JSON form in the work dir)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class Chapter:
    index: int            # 1-based position in the series list (0 when unknown)
    number: float | None  # parsed chapter number, e.g. 633.0 or 560.5
    title: str
    url: str

    @property
    def label(self) -> str:
        if self.number is None:
            return f"idx{self.index}"
        n = self.number
        return str(int(n)) if n == int(n) else f"{n:g}"


@dataclass
class Line:
    box: list[list[float]]  # 4 points [x, y] in strip coordinates
    text: str
    score: float

    @property
    def bb(self) -> tuple[float, float, float, float]:
        xs = [p[0] for p in self.box]
        ys = [p[1] for p in self.box]
        return min(xs), min(ys), max(xs), max(ys)


@dataclass
class Bubble:
    id: int
    bb: list[int]                 # x0, y0, x1, y1 in strip coordinates
    src: str                      # OCR text, lines joined
    lines: list[Line] = field(default_factory=list)
    vi: str | None = None         # translation; edit in trans.json then `mt render`
    skip: str | None = None       # why the bubble is left untouched (e.g. "unreadable")
    who: str | None = None        # speaker pass label: "Speaker → Listener | pronouns"

    @property
    def score(self) -> float:
        return min((ln.score for ln in self.lines), default=0.0)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "bb": self.bb, "src": self.src, "vi": self.vi, "skip": self.skip, "who": self.who,
            "score": round(self.score, 3), "lines": [asdict(ln) for ln in self.lines],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Bubble":
        return cls(id=d["id"], bb=list(d["bb"]), src=d["src"], vi=d.get("vi"), skip=d.get("skip"), who=d.get("who"),
                   lines=[Line(box=ln["box"], text=ln["text"], score=ln["score"]) for ln in d.get("lines", [])])
