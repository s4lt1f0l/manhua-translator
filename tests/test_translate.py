import json
import re

from mt.glossary import Relation, Term, load_relations, relevant_relations
from mt.models import Bubble, Line
from mt.translate import DOUBT, parse_reply, system_prompt, translate_bubbles, user_prompt


def B(i, src, score=0.97):
    return Bubble(id=i, bb=[0, 0, 1, 1], src=src, lines=[Line([[0, 0]] * 4, src, score)])


class FakeLLM:
    """Answers from a script of replies; records the prompts it saw."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.prompts = []

    def chat(self, system, user, think=False):
        self.prompts.append(user)
        self.systems = getattr(self, "systems", []) + [system]
        r = self.replies.pop(0)
        if callable(r):
            r = r(user)
        return r, {"prompt_n": 10, "predicted_n": 5, "predicted_per_second": 20.0}


def echo(user):
    """Translate every numbered line as 'vi:<text>'."""
    body = user.split("Dịch:\n", 1)[1]
    items = re.findall(r"^(\d+)\. (.*?)(?: \(OCR kém\))?$", body, re.M)
    return json.dumps({n: f"vi:{t}" for n, t in items})


def test_parse_reply():
    assert parse_reply('{"1": "a", "2": ""}', 2) == ["a", ""]
    assert parse_reply('{"1": "a"}', 2) is None
    assert parse_reply("not json", 1) is None
    assert parse_reply('["a"]', 1) is None


def test_prompt_has_glossary_context_and_doubt_marker():
    u = user_prompt(["HELLO YUN CHE", "WIOTTT"], [False, True], [Term("Yun Che", "Vân Triệt")], [("HI", "Chào")])
    assert "Yun Che = Vân Triệt" in u and "- HI → Chào" in u
    assert f"2. WIOTTT {DOUBT}" in u and f"1. HELLO YUN CHE {DOUBT}" not in u
    assert "Gợi ý" not in u


def test_prompt_separates_required_terms_and_hints():
    u = user_prompt(["THANK YOU, SENIOR YUN CHE"], [False],
                    [Term("Yun Che", "Vân Triệt"), Term("Senior", "Tiền bối", note="người tu vi cao hơn", kind="hint")], [])
    req, hint = u.split("Gợi ý xưng hô (chỉ dùng khi đúng ngữ cảnh):\n")
    assert "Yun Che = Vân Triệt" in req and "Senior" not in req
    assert hint.startswith("Senior = Tiền bối (người tu vi cao hơn)")


def test_batches_and_rolling_context():
    bs = [B(i, f"LINE {i}") for i in range(5)]
    llm = FakeLLM([echo, echo, echo])
    st = translate_bubbles(bs, llm, [], "T", batch=2, context_lines=1)
    assert [b.vi for b in bs] == [f"vi:LINE {i}" for i in range(5)]
    assert st.calls == 3 and st.prompt_tokens == 30 and st.gen_tokens == 15
    assert "- LINE 1 → vi:LINE 1" in llm.prompts[1] and "LINE 0 →" not in llm.prompts[1]


def test_bad_json_retries_then_falls_back_to_single_items():
    bs = [B(0, "A"), B(1, "B")]
    llm = FakeLLM(["garbage", '{"1": "x"}', "nope", echo, echo])
    translate_bubbles(bs, llm, [], "T")
    assert [b.vi for b in bs] == ["vi:A", "vi:B"]


def test_empty_answer_marks_bubble_unreadable_and_keeps_others():
    bs = [B(0, "HELLO"), B(1, "WIOTTT PTICT", score=0.6)]
    llm = FakeLLM([json.dumps({"1": "Xin chào", "2": ""})])
    translate_bubbles(bs, llm, [], "T")
    assert (bs[0].vi, bs[0].skip) == ("Xin chào", None)
    assert (bs[1].vi, bs[1].skip) == (None, "unreadable")
    assert DOUBT in llm.prompts[0]


def test_relations_loaded_and_matched_case_insensitively(tmp_path):
    p = tmp_path / "relations.tsv"
    p.write_text(
        "# comment\n"
        "triggers\tpair\taddress\torigin\n"
        "茉莉|彩脂\tMạt Lỵ ↔ Thải Chi\ttỷ – muội\tauto\n"
        "Yun|Che\tVân Triệt\tta – ngươi\tuser\n",
        encoding="utf-8",
    )
    rels = load_relations(p)
    assert len(rels) == 2
    assert [r.pair for r in relevant_relations(rels, ["这里有彩脂"])] == ["Mạt Lỵ ↔ Thải Chi"]
    assert relevant_relations(rels, ["YOUNG"]) == []  # whole-word match for Latin
    assert [r.pair for r in relevant_relations(rels, ["yun is here"])] == ["Vân Triệt"]


def test_translate_bubbles_applies_relations_chapter_wide():
    rels = [Relation(("彩脂", "老贼"), "Mạt Lỵ ↔ Thải Chi", "tỷ – muội")]
    bs = [B(0, "你好"), B(1, "他来了"), B(2, "彩脂快走")]
    llm = FakeLLM([echo, echo])
    translate_bubbles(bs, llm, [], "T", lang="zh", batch=2, relations=rels)
    # Trigger appears only in batch 2, yet batch 1 still receives the relation
    assert "Quan hệ & xưng hô nhân vật:" in llm.prompts[0]
    assert "Mạt Lỵ ↔ Thải Chi: tỷ – muội" in llm.prompts[0]
    assert "Mạt Lỵ ↔ Thải Chi: tỷ – muội" in llm.prompts[1]


def test_short_clean_zh_bubble_not_marked_doubtful():
    bs = [B(0, "嗯?", score=0.76), B(1, "店山极明", score=0.63)]
    llm = FakeLLM([json.dumps({"1": "Ừm?", "2": ""})])
    translate_bubbles(bs, llm, [], "T", lang="zh")
    assert f"1. 嗯? {DOUBT}" not in llm.prompts[0]
    assert f"2. 店山极明 {DOUBT}" in llm.prompts[0]
    assert (bs[0].vi, bs[0].skip) == ("Ừm?", None)
    assert (bs[1].vi, bs[1].skip) == (None, "unreadable")


def test_sound_effects_are_skipped_but_interjections_are_translated():
    bs = [B(0, "轰！"), B(1, "咚咚"), B(2, "冬"), B(3, "嗯?"), B(4, "点头"), B(5, "冬天到了")]
    llm = FakeLLM([echo])
    translate_bubbles(bs, llm, [], "T", lang="zh")
    assert [b.skip for b in bs] == ["sfx", "sfx", "sfx", None, None, None]
    assert [b.vi is None for b in bs] == [True, True, True, False, False, False]
    assert "轰" not in llm.prompts[0]


def test_speaker_pass_tags_lines_and_tags_are_stripped_from_answers():
    bs = [B(0, "倾月，你为什么？"), B(1, "这……")]
    labels = '<think>hai người là vợ chồng</think>{"1": "Vân Triệt → Hạ Khuynh Nguyệt | ta/nàng", "2": "Hạ Khuynh Nguyệt → Vân Triệt | -"}'
    llm = FakeLLM([labels, json.dumps({"1": "[Vân Triệt → Hạ Khuynh Nguyệt | ta/nàng] Khuynh Nguyệt, vì sao nàng?",
                                       "2": "Chuyện này……"})])
    st = translate_bubbles(bs, llm, [Term("倾月", "Khuynh Nguyệt")], "T", lang="zh", speakers=True)
    assert "倾月 = Khuynh Nguyệt" in llm.prompts[0] and "1. 倾月，你为什么？" in llm.prompts[0]
    assert "1. [Vân Triệt → Hạ Khuynh Nguyệt | ta/nàng] 倾月，你为什么？" in llm.prompts[1]
    assert [b.vi for b in bs] == ["Khuynh Nguyệt, vì sao nàng?", "Chuyện này……"]
    assert bs[0].who == "Vân Triệt → Hạ Khuynh Nguyệt | ta/nàng" and st.labelled == 2


def test_failed_speaker_pass_still_translates():
    bs = [B(0, "你好")]
    llm = FakeLLM(["no json here", "still nothing", echo])
    translate_bubbles(bs, llm, [], "T", lang="zh", speakers=True)
    assert bs[0].who is None and bs[0].vi == "vi:你好"
    assert "1. 你好" in llm.prompts[2]


def test_prior_chapter_context_and_examples_reach_the_prompts():
    prev = B(9, "你走吧")
    prev.vi, prev.who = "Chàng đi đi", "Hạ Khuynh Nguyệt → Vân Triệt | ta/chàng"
    llm = FakeLLM([echo])
    translate_bubbles([B(0, "不行")], llm, [], "T", lang="zh", prior=[prev],
                      examples=[("A → B | ta/nàng", "你来了", "Nàng đến rồi")])
    assert "- [Hạ Khuynh Nguyệt → Vân Triệt | ta/chàng] 你走吧 → Chàng đi đi" in llm.prompts[0]
    assert "- [A → B | ta/nàng] 你来了 → Nàng đến rồi" in llm.systems[0]


def test_address_repair_replaces_nguoi_when_tag_says_otherwise():
    bs = [B(0, "倾月，你娘？"), B(1, "滚！"), B(2, "你看轻我了！"), B(3, "你是谁？")]
    rels = [Relation(("倾月",), "Vân Triệt ↔ Hạ Khuynh Nguyệt", "vợ chồng: ta/nàng – ta/chàng")]
    labels = json.dumps({"1": "Vân Triệt → Hạ Khuynh Nguyệt | ta/nàng", "2": "Mạt Lỵ → kẻ địch | ta/ngươi",
                         "3": "Hạ Khuynh Nguyệt → Vân Triệt | ta/chàng",
                         "4": "Tà Thần → Vân Triệt | ta/chàng"})  # pair not in relations: not trusted
    first = json.dumps({"1": "Mẫu thân ngươi?", "2": "Cút, ngươi!", "3": "Ngươi coi thường ta rồi!", "4": "Ngươi là ai?"})
    fix = json.dumps({"1": "Mẫu thân nàng?", "2": "Ngươi coi thường ta!"})  # 2nd line keeps ngươi: rejected
    llm = FakeLLM([labels, first, fix])
    st = translate_bubbles(bs, llm, [], "T", lang="zh", speakers=True, relations=rels)
    assert [b.vi for b in bs] == ["Mẫu thân nàng?", "Cút, ngươi!", "Ngươi coi thường ta rồi!", "Ngươi là ai?"]
    assert st.repaired == 1
    assert 'gọi người nghe "nàng"' in llm.prompts[2] and "滚" not in llm.prompts[2] and "你是谁" not in llm.prompts[2]


def test_address_of():
    from mt.translate import address_of
    assert address_of("A → B | ta/nàng") == ("ta", "nàng")
    assert address_of("dẫn truyện | -") is None and address_of(None) is None and address_of("A → B | ta/-") is None


def test_parse_speaker_labels():
    from mt.speakers import parse_labels
    assert parse_labels('x {"1": "A → B | ta/ngươi", "2": "[bad]"} y', 3) == ["A → B | ta/ngươi", None, None]
    assert parse_labels("none", 1) is None


def test_system_prompt_has_pronoun_rule():
    sys_p = system_prompt("ATG", "zh", None)
    assert "Quan hệ & xưng hô nhân vật" in sys_p
    assert "Tỷ tỷ" in sys_p
    assert "cư nhiên" in sys_p
    assert "nguyên lai" in sys_p
    assert "quấy rầy" in sys_p
    assert "cho ta câm miệng" in sys_p
    assert "lôi kiếp" in sys_p
    assert "ba trăm bảy mươi mốt" in sys_p


def test_parallel_mode_translates_everything():
    bs = [B(i, f"L{i}") for i in range(7)]
    translate_bubbles(bs, FakeLLM([echo] * 4), [], "T", batch=2, parallel=3)
    assert [b.vi for b in bs] == [f"vi:L{i}" for i in range(7)]


def test_empty_answer_for_clean_ocr_is_asked_again_alone():
    bs = [B(0, "HELLO"), B(1, "WHY?")]
    llm = FakeLLM([json.dumps({"1": "Xin chào", "2": ""}), echo])
    translate_bubbles(bs, llm, [], "T")
    assert [b.vi for b in bs] == ["Xin chào", "vi:WHY?"]
    assert "1. WHY?" in llm.prompts[1] and "HELLO" not in llm.prompts[1]
