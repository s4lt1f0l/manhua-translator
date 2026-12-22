"""Batch translation with glossary + rolling context. The LLM must return {"<n>": "<vi>"}.
Low-confidence OCR lines are flagged; the model may answer "" for them and the bubble is left untouched."""
from __future__ import annotations

import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Protocol

from .bubbles import is_sfx
from .glossary import Relation, Term, relevant, relevant_relations
from .models import Bubble
from .speakers import label_speakers

log = logging.getLogger(__name__)

SRC_NAME = {"en": "tiếng Anh", "zh": "tiếng Trung"}
DOUBT = "(OCR kém)"

SYSTEM_TMPL = """Bạn là dịch giả truyện tranh chuyên nghiệp. Dịch lời thoại truyện "{title}" từ {src} sang tiếng Việt.
Đầu vào là chữ do OCR đọc từ bóng thoại{upper}, có thể sai chính tả nhẹ: hãy hiểu đúng ý rồi dịch.
Dòng có đánh dấu {doubt} có thể bị đọc sai nặng: nếu không chắc chắn hiểu được ý thì trả về chuỗi rỗng "" cho dòng đó, tuyệt đối không bịa nội dung.
Quy tắc:
- Tên người, địa danh, tông môn, cảnh giới, chiêu thức, thuật ngữ tu luyện, kiếp nạn, thể chất, bảo vật: dùng âm Hán-Việt (ví dụ: 雷劫 = lôi kiếp, 天劫 = thiên kiếp; KHÔNG dịch nghĩa đen thành "sấm nạn"). Nếu có mục "Thuật ngữ bắt buộc" thì PHẢI dùng đúng các bản dịch đó; mục "Gợi ý xưng hô" chỉ áp dụng khi hợp ngữ cảnh.
- Số đếm thông thường dùng thuần Việt (một, hai… bảy, mười…), KHÔNG lẫn âm Hán-Việt như nhất/nhị/thất/cửu vào giữa số đếm (ví dụ: "ba trăm bảy mươi mốt", KHÔNG "ba trăm thất mươi mốt").
- Xưng hô tiếng Việt PHẢI nhất quán theo quan hệ và vai vế giữa người nói với người nghe, KHÔNG dịch máy móc 我/你 thành ta/ngươi.
  - Nếu có mục "Quan hệ & xưng hô nhân vật", hãy bám theo đó để xác định đúng cặp đại từ (kể cả khi tên người nói không xuất hiện trong câu).
  - Nếu trong câu hoặc ngữ cảnh liền kề có danh xưng rõ (tỷ tỷ/đại tỷ, muội muội, ca ca/huynh trưởng, phụ thân/phụ vương/nghĩa phụ, mẫu thân, phu quân/phu thê, sư phụ/sư tôn, sư huynh/tỷ/đệ/muội, tiền bối…), đại từ 我/你 đi kèm PHẢI khớp cặp (ví dụ: đã gọi "tỷ tỷ"/"đại tỷ" thì dùng "muội – tỷ", tuyệt đối không viết "Tỷ tỷ… ngươi…"; cha/mẹ nói với con gọi "con"; vợ chồng nói với nhau dùng "chàng – thiếp" hoặc "ta – nàng", trừ khi đang đoạn tuyệt).
  - Chỉ dùng "ta/ngươi" cho người lạ, ngang hàng, kẻ thù hoặc quan hệ lạnh nhạt/thù hận.
- Văn phong: {style}
- Tránh văn phong "convert"/bám trật tự chữ Hán: sắp lại câu đúng ngữ pháp tiếng Việt tự nhiên (ví dụ: 给我+động từ → "động từ… cho ta", KHÔNG viết "cho ta câm miệng"; 把 A 拿下 → "bắt A lại", tránh lạm dụng "đem…"; 竟然/居然 → "lại/vậy mà/không ngờ", KHÔNG dùng "cư nhiên"; 对了 → "đúng rồi", KHÔNG dùng "đối rồi"; 原来 → "thì ra/hóa ra", 原来如此 → "thì ra là vậy", KHÔNG dùng "nguyên lai"; 劳烦 → "làm phiền/nhờ", 打扰 → ưu tiên "làm phiền" khi nói lịch sự/tự nhiên thay vì "quấy rầy").
- Viết hoa bình thường (không in hoa toàn bộ), câu ngắn gọn tự nhiên, giữ cảm xúc và dấu câu.
- Dịch sát ý bản gốc, không tự ý bịa thêm câu hay giải thích/chú thích.
- Dòng có nhãn [Người nói → Người nghe | tự xưng/gọi] ở đầu: nhãn cho biết ai nói với ai và nên xưng hô thế nào. Dùng đúng cặp xưng hô trong nhãn (trừ khi nội dung câu cho thấy rõ nhãn sai). KHÔNG chép nhãn vào bản dịch.
Trả về đúng một JSON object: key là số thứ tự (chuỗi), value là bản dịch tiếng Việt."""

DEFAULT_STYLE = "tự nhiên, xưng hô phù hợp ngữ cảnh và quan hệ nhân vật"


class Chat(Protocol):
    def chat(self, system: str, user: str) -> tuple[str, dict]: ...


@dataclass
class Stats:
    calls: int = 0
    prompt_tokens: int = 0
    gen_tokens: int = 0
    retries: int = 0
    seconds: float = 0.0
    gen_tps: list = field(default_factory=list)
    labelled: int = 0
    speaker_seconds: float = 0.0
    repaired: int = 0

    def add(self, t: dict) -> None:
        self.calls += 1
        self.prompt_tokens += int(t.get("prompt_n") or 0)
        self.gen_tokens += int(t.get("predicted_n") or 0)
        if t.get("predicted_per_second"):
            self.gen_tps.append(round(float(t["predicted_per_second"]), 1))


TAG = re.compile(r"^\s*\[[^\]\n]*(?:→|\|)[^\]\n]*\]\s*")  # a speaker tag the model copied into its answer


def load_examples(path) -> list[tuple[str, str, str]]:
    """Example translations (TSV: who<TAB>source<TAB>vi[<TAB>note]); shown in the system prompt as a style guide."""
    from pathlib import Path
    path = Path(path)
    if not path.exists():
        return []
    out = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        cols = raw.split("\t")
        if raw.lstrip().startswith("#") or len(cols) < 3 or cols[0].strip() == "who" or not cols[2].strip():
            continue
        out.append((cols[0].strip(), cols[1].strip(), cols[2].strip()))
    return out


def system_prompt(title: str, lang: str, style: str | None, examples: list[tuple[str, str, str]] | None = None) -> str:
    s = SYSTEM_TMPL.format(title=title, src=SRC_NAME.get(lang, lang), doubt=DOUBT,
                           upper=" (thường là chữ IN HOA)" if lang == "en" else "", style=style or DEFAULT_STYLE)
    if examples:  # in the system prompt so llama-server reuses the cached prefix across batches
        s += ("\n\nVí dụ mẫu (chỉ để học cách xưng hô và văn phong, không dịch lại các câu này):\n" +
              "\n".join(f"- [{w}] {src} → {vi}" for w, src, vi in examples))
    return s


def tagged(b: Bubble) -> str:
    return f"[{b.who}] {b.src}" if b.who else b.src


NGUOI = re.compile(r"(?<!\w)ngươi(?!\w)", re.I)
REPAIR_TMPL = """Các bản dịch dưới đây dùng sai đại từ "ngươi" cho người nghe. Viết lại từng câu, giữ nguyên ý và văn phong,
chỉ đổi cách xưng hô theo yêu cầu ở mỗi dòng (gọi người nghe đúng như yêu cầu, KHÔNG dùng "ngươi").
{items}
/no_think"""


def address_of(who: str | None) -> tuple[str, str] | None:
    """('ta', 'nàng') from 'Vân Triệt → Hạ Khuynh Nguyệt | ta/nàng'; None when there is no usable pair."""
    if not who or "|" not in who:
        return None
    pair = who.split("|", 1)[1].strip()
    if "/" not in pair:
        return None
    me, you = (x.strip() for x in pair.split("/", 1))
    return (me, you) if me and you and you not in ("-", "?") else None


def _names(pair: str) -> list[str]:
    return [re.sub(r"\(.*?\)", "", x).strip() for x in pair.split("↔")]


def known_pair(who: str | None, relations: list[Relation]) -> Relation | None:
    """The relation row covering the tag's speaker and listener (names match by containment), if any."""
    if not who or "→" not in who:
        return None
    speaker, listener = (x.strip() for x in who.split("|", 1)[0].split("→", 1))
    same = lambda a, b: bool(a and b) and (a in b or b in a)
    for r in relations:
        a, b = _names(r.pair)
        if (same(speaker, a) and same(listener, b)) or (same(speaker, b) and same(listener, a)):
            return r
    return None


def repair_address(bubbles: list[Bubble], llm: Chat, system: str, stats: Stats, relations: list[Relation],
                   batch: int = 20) -> int:
    """Re-ask lines whose speaker tag says the listener is not addressed as 'ngươi' but the translation says it.
    Only tags whose speaker and listener form a pair in relations.tsv (and whose form of address appears in that
    row) are trusted: from text alone the model often mislabels fights (enemies tagged ta/chàng).
    A fix is kept only if it is non-empty and drops 'ngươi'. Returns the number of fixed bubbles."""
    todo = []
    for b in bubbles:
        pair = address_of(b.who)
        if not (b.vi and pair and not NGUOI.search(pair[1]) and NGUOI.search(b.vi)):
            continue
        rel = known_pair(b.who, relations)
        if rel and pair[1] in rel.address:
            todo.append((b, pair))
    fixed = 0
    for k in range(0, len(todo), batch):
        part = todo[k:k + batch]
        items = "\n".join(f'{i + 1}. [{b.who}] {b.src}\n   Bản dịch cũ: {b.vi}\n   Yêu cầu: tự xưng "{me}", gọi người nghe "{you}"'
                          for i, (b, (me, you)) in enumerate(part))
        try:
            content, timings = llm.chat(system, REPAIR_TMPL.format(items=items))
            stats.add(timings)
            out = parse_reply(content, len(part))
        except Exception as e:
            log.warning("address repair call failed: %s", e)
            out = None
        for (b, _), v in zip(part, out or []):
            v = TAG.sub("", v).strip()
            if v and not NGUOI.search(v):
                b.vi = v
                fixed += 1
    if todo:
        log.info("address repair: %d/%d lines fixed", fixed, len(todo))
    return fixed


def user_prompt(items: list[str], doubtful: list[bool], terms: list[Term], context: list[tuple[str, str | None]],
                relations: list[Relation] | None = None) -> str:
    parts = []
    required = [t for t in terms if t.kind != "hint"]
    hints = [t for t in terms if t.kind == "hint"]
    if required:
        parts.append("Thuật ngữ bắt buộc:\n" + "\n".join(f"{t.source} = {t.vi}" for t in required))
    if relations:
        parts.append("Quan hệ & xưng hô nhân vật:\n" + "\n".join(f"- {r.pair}: {r.address}" for r in relations))
    if hints:
        parts.append("Gợi ý xưng hô (chỉ dùng khi đúng ngữ cảnh):\n" +
                     "\n".join(f"{t.source} = {t.vi}" + (f" ({t.note[:90]})" if t.note else "") for t in hints))
    if context:
        parts.append("Ngữ cảnh trước:\n" + "\n".join(f"- {s}" + (f" → {v}" if v else "") for s, v in context))
    parts.append("Dịch:\n" + "\n".join(f"{i + 1}. {s}" + (f" {DOUBT}" if d else "") for i, (s, d) in enumerate(zip(items, doubtful))))
    return "\n\n".join(parts) + "\n/no_think"


def parse_reply(content: str, n: int) -> list[str] | None:
    """List of n strings ("" allowed = skip) or None if the reply is unusable."""
    try:
        d = json.loads(content)
    except json.JSONDecodeError:
        return None
    if not isinstance(d, dict):
        return None
    out = [d.get(str(i + 1)) for i in range(n)]
    return out if all(isinstance(x, str) for x in out) else None


def translate_batch(llm: Chat, system: str, items: list[str], doubtful: list[bool], terms: list[Term],
                    context: list, stats: Stats, retries: int = 2,
                    relations: list[Relation] | None = None) -> list[str]:
    user = user_prompt(items, doubtful, terms, context, relations)
    for attempt in range(retries + 1):
        try:
            content, timings = llm.chat(system, user)
            stats.add(timings)
            out = parse_reply(content, len(items))
            if out is not None and (any(o.strip() for o in out) or all(doubtful)):
                return out
        except Exception as e:  # network/server hiccup: retry
            log.warning("translate call failed: %s", e)
        stats.retries += 1
    if len(items) == 1:
        return [""]
    log.warning("batch of %d failed %d times, translating one by one", len(items), retries + 1)
    return [translate_batch(llm, system, [s], [d], terms, context, stats, retries, relations)[0]
            for s, d in zip(items, doubtful)]


def translate_bubbles(bubbles: list[Bubble], llm: Chat, terms: list[Term], title: str, lang: str = "en",
                      style: str | None = None, batch: int = 25, context_lines: int = 20,
                      doubt_score: float = 0.72, parallel: int = 1,
                      relations: list[Relation] | None = None, examples: list[tuple[str, str, str]] | None = None,
                      prior: list[Bubble] | None = None, speakers: bool = False) -> Stats:
    """Fills b.vi; sets b.skip = 'unreadable' when the model returns "" for a bubble,
    'sfx' for sound effects (zh only, never sent to the model).
    parallel=1: sequential, context includes previous translations (best consistency).
    parallel>1: batches run concurrently, context is the preceding source lines only.
    prior: last translated bubbles of the previous chapter (context for the first batch and the speaker pass).
    speakers: run the speaker pass first (sets b.who; the tags go into the translation prompt)."""
    stats = Stats()
    t0 = time.time()
    system = system_prompt(title, lang, style, examples)
    prior = [b for b in (prior or []) if b.vi]
    if lang == "zh":
        for b in bubbles:
            if is_sfx(b.src):
                b.vi, b.skip = None, "sfx"  # leave the lettering on the art as is
    todo = [b for b in bubbles if not b.skip]
    # Match relations across the whole chapter so early batches still know who is speaking/listening
    chapter_rels = relevant_relations(relations, [b.src for b in todo]) if relations else []
    if speakers and todo:
        t1 = time.time()
        names = [t for t in relevant(terms, [b.src for b in todo]) if t.kind != "hint"]
        stats.labelled = label_speakers(todo, llm, names, chapter_rels, title, lang,
                                        prior=[(b.src, b.who or "?") for b in prior], stats=stats)
        stats.speaker_seconds = round(time.time() - t1, 1)
    batches = [todo[k:k + batch] for k in range(0, len(todo), batch)]

    def run(bs: list[Bubble], context: list) -> None:
        items = [tagged(b) for b in bs]
        terms_b = relevant(terms, [b.src for b in bs])
        out = translate_batch(llm, system, items, [b.score < doubt_score for b in bs], terms_b,
                              context, stats, relations=chapter_rels)
        for b, v in zip(bs, out):
            if not v.strip() and b.score >= doubt_score:  # clean OCR but no answer: ask once more, alone
                v = translate_batch(llm, system, [tagged(b)], [False], relevant(terms, [b.src]),
                                    context, stats, retries=0, relations=chapter_rels)[0]
            v = TAG.sub("", v)
            b.vi = v.strip() or None
            b.skip = None if b.vi else "unreadable"

    done: list[tuple[str, str | None]] = [(tagged(b), b.vi) for b in prior]
    if parallel <= 1:
        for bs in batches:
            run(bs, done[-context_lines:])
            done += [(tagged(b), b.vi) for b in bs]
    else:
        def ctx_for(k: int) -> list:
            prev = ([s for s, _ in done] + [tagged(b) for bs in batches[:k] for b in bs])[-context_lines:]
            return [(s, None) for s in prev]
        with ThreadPoolExecutor(parallel) as ex:
            list(ex.map(lambda kb: run(kb[1], ctx_for(kb[0])), enumerate(batches)))
    if speakers:
        stats.repaired = repair_address(todo, llm, system, stats, chapter_rels)
    stats.seconds = round(time.time() - t0, 1)
    return stats
