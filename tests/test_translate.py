import json
import re

from mt.glossary import Term
from mt.models import Bubble, Line
from mt.translate import DOUBT, parse_reply, translate_bubbles, user_prompt


def B(i, src, score=0.97):
    return Bubble(id=i, bb=[0, 0, 1, 1], src=src, lines=[Line([[0, 0]] * 4, src, score)])


class FakeLLM:
    """Answers from a script of replies; records the prompts it saw."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.prompts = []

    def chat(self, system, user):
        self.prompts.append(user)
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
