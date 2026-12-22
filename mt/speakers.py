"""Speaker pass: before translating, ask the LLM (with thinking on) who says each bubble to whom and which
Vietnamese pronoun pair fits. The translation prompt then carries a tag per line, e.g.
"[Hạ Khuynh Nguyệt → Vân Triệt | ta/chàng]", so 我/你 stop being translated as ta/ngươi between spouses or siblings.

Labels are stored in Bubble.who (trans.json). A failed or unparsable reply leaves who=None: translation still runs."""
from __future__ import annotations

import json
import logging
import re

from .glossary import Relation, Term
from .models import Bubble

log = logging.getLogger(__name__)

SYSTEM_TMPL = """Bạn là biên tập viên truyện tranh "{title}". Với mỗi bóng thoại (chữ OCR {src}, có thể sai nhẹ), hãy xác định NGƯỜI NÓI → NGƯỜI NGHE và cặp xưng hô tiếng Việt phù hợp (người nói tự xưng / gọi người nghe).
Căn cứ: nội dung câu, mạch hội thoại (lượt lời thường luân phiên), tên và danh xưng được gọi trong câu, mục "Quan hệ nhân vật".
- Tên nhân vật viết bằng Hán-Việt, theo mục "Tên riêng" nếu có.
- Lời dẫn truyện, chú thích cảnh, biển tên: ghi "dẫn truyện".
- Độc thoại/suy nghĩ: người nghe ghi "tự nhủ". Nói với nhiều người: ghi "mọi người" hoặc tên nhóm.
- Không chắc ai nói: ghi "?" nhưng vẫn chọn cặp xưng hô hợp lý nhất.
- Xưng hô theo quan hệ và tình huống: vợ chồng ta/chàng – ta/nàng; cha mẹ – con; tỷ – muội/đệ; sư phụ – đồ đệ; tôi tớ lão hủ/tiểu thư; vãn bối – tiền bối; kẻ thù hoặc người lạ ta – ngươi. Câu không có đại từ (tiếng kêu, gọi tên): ghi "-".
Trả về đúng một JSON object: key là số thứ tự (chuỗi), value là chuỗi "Người nói → Người nghe | tự xưng/gọi", ví dụ {{"1": "Hạ Khuynh Nguyệt → Vân Triệt | ta/chàng", "2": "dẫn truyện | -"}}."""

SRC_NAME = {"en": "tiếng Anh", "zh": "tiếng Trung"}
LABEL = re.compile(r"^[^\[\]\n{}]{1,90}$")


def user_prompt(items: list[str], names: list[Term], relations: list[Relation], prior: list[tuple[str, str]]) -> str:
    parts = []
    if names:
        parts.append("Tên riêng:\n" + "\n".join(f"{t.source} = {t.vi}" for t in names))
    if relations:
        parts.append("Quan hệ nhân vật:\n" + "\n".join(f"- {r.pair}: {r.address}" for r in relations))
    if prior:
        parts.append("Đoạn ngay trước (đã gán):\n" + "\n".join(f"- [{w}] {s}" for s, w in prior))
    parts.append("Gán cho các bóng sau:\n" + "\n".join(f"{i + 1}. {s}" for i, s in enumerate(items)))
    return "\n\n".join(parts)


def parse_labels(content: str, n: int) -> list[str | None] | None:
    """Labels for items 1..n (None where missing or malformed); None if no JSON object is found."""
    m = re.search(r"\{.*\}", content, re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(d, dict):
        return None
    out = []
    for i in range(n):
        v = d.get(str(i + 1))
        out.append(v.strip() if isinstance(v, str) and LABEL.match(v.strip()) else None)
    return out


def label_speakers(bubbles: list[Bubble], llm, names: list[Term], relations: list[Relation], title: str,
                   lang: str = "zh", chunk: int = 40, carry: int = 8, prior: list[tuple[str, str]] | None = None,
                   stats=None, retries: int = 1) -> int:
    """Sets b.who on the given bubbles (already filtered: no sfx/junk). Returns how many got a label."""
    system = SYSTEM_TMPL.format(title=title, src=SRC_NAME.get(lang, lang))
    done = list(prior or [])
    labelled = 0
    for k in range(0, len(bubbles), chunk):
        bs = bubbles[k:k + chunk]
        items = [b.src for b in bs]
        user = user_prompt(items, names, relations, done[-carry:])
        labels = None
        for attempt in range(retries + 1):
            try:
                content, timings = llm.chat(system, user, think=True)
                if stats is not None:
                    stats.add(timings)
                labels = parse_labels(content, len(items))
                if labels and any(labels):
                    break
            except Exception as e:  # server hiccup or timeout: try again, then give up on labels
                log.warning("speaker call failed: %s", e)
            if stats is not None:
                stats.retries += 1
        for b, w in zip(bs, labels or [None] * len(bs)):
            b.who = w
            labelled += w is not None
        done += [(b.src, b.who or "?") for b in bs]
    log.info("speakers: %d/%d bubbles labelled", labelled, len(bubbles))
    return labelled
