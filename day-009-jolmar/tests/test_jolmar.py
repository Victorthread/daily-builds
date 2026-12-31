import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from jolmar import (BudgetTooSmall, Message, demo, estimate_tokens, pack)


def words(n):
    return " ".join(["word"] * n)


def test_estimator_counts_words_and_numbers():
    assert estimate_tokens("hello world") == 2
    assert estimate_tokens("order 88142") == 3  # one word, number in chunks
    assert estimate_tokens("") == 0


def test_estimator_charges_more_for_long_words():
    assert estimate_tokens("internationalisation") > 1


def test_everything_fits_nothing_dropped():
    msgs = [Message("system", "Be brief."), Message("user", "Hello?")]
    result = pack(msgs, budget=500, reserve_for_reply=100)
    assert result.dropped == []
    assert [m.role for m in result.messages] == ["system", "user"]
    assert result.headroom > 0


def test_system_and_pinned_survive_small_talk_does_not():
    result = demo()
    labels = [m.label for m in result.messages]
    assert "system rules" in labels
    assert "order 88142" in labels
    assert "refund promise of 42" in labels
    assert len(result.dropped) == 4


def test_used_never_exceeds_budget_minus_reserve():
    result = demo()
    assert result.used_tokens <= result.budget - result.reserved_for_reply
    assert result.headroom >= 0


def test_latest_message_is_kept():
    result = demo()
    assert "refund you offered" in result.messages[-1].content


def test_omission_marker_stands_in_the_gap():
    result = demo()
    markers = [m for m in result.messages if m.label == "omission marker"]
    assert len(markers) == 1
    assert "4 earlier messages omitted" in markers[0].content
    assert "Do not assume" in markers[0].content


def test_marker_can_be_turned_off():
    msgs = [Message("system", words(5))]
    msgs += [Message("user", words(20)) for _ in range(6)]
    result = pack(msgs, budget=80, omission_marker=False)
    assert result.dropped
    assert all(m.label != "omission marker" for m in result.messages)


def test_question_and_answer_travel_together():
    msgs = [Message("system", "Rules.")]
    for n in range(5):
        msgs.append(Message("user", words(15), label=f"q{n}"))
        msgs.append(Message("assistant", words(15), label=f"a{n}"))
    msgs.append(Message("user", "Final question?"))
    result = pack(msgs, budget=120, reserve_for_reply=20)
    kept = {m.label for m in result.messages}
    for n in range(5):
        assert (f"q{n}" in kept) == (f"a{n}" in kept)


def test_newest_turns_kept_oldest_dropped():
    msgs = [Message("system", "Rules.")]
    for n in range(5):
        msgs.append(Message("user", words(15), label=f"q{n}"))
        msgs.append(Message("assistant", words(15), label=f"a{n}"))
    msgs.append(Message("user", "Final question?"))
    result = pack(msgs, budget=120, reserve_for_reply=20)
    kept = {m.label for m in result.messages}
    assert "q4" in kept and "q0" not in kept


def test_original_order_preserved():
    result = demo()
    contents = [m.content for m in result.messages
                if m.label != "omission marker"]
    original = [m.content for m in __import__("jolmar").demo_messages()]
    positions = [original.index(c) for c in contents]
    assert positions == sorted(positions)


def test_mandatory_over_budget_refuses_loudly():
    msgs = [Message("system", words(200), label="big rules"),
            Message("user", "Hi")]
    try:
        pack(msgs, budget=100)
    except BudgetTooSmall as error:
        assert "big rules" in str(error)
    else:
        raise AssertionError("expected BudgetTooSmall")


def test_latest_message_too_big_refuses():
    msgs = [Message("system", "Rules."), Message("user", words(300))]
    try:
        pack(msgs, budget=120)
    except BudgetTooSmall as error:
        assert "latest message" in str(error)
    else:
        raise AssertionError("expected BudgetTooSmall")


def test_reserve_is_held_back():
    msgs = [Message("system", "Rules.")]
    msgs += [Message("user", words(20)) for _ in range(10)]
    result = pack(msgs, budget=150, reserve_for_reply=60)
    assert result.used_tokens <= 90


def test_invalid_budget_and_reserve_rejected():
    for kwargs in ({"budget": 0}, {"budget": 100, "reserve_for_reply": 100},
                   {"budget": 100, "reserve_for_reply": -1}):
        try:
            pack([Message("user", "Hi")], **kwargs)
        except ValueError:
            pass
        else:
            raise AssertionError(f"expected ValueError for {kwargs}")


def test_custom_counter_is_used():
    msgs = [Message("system", "x"), Message("user", "y")]
    result = pack(msgs, budget=1000, counter=lambda text: 7)
    assert result.used_tokens == 22  # (7 + 4 framing) twice


def test_report_names_every_drop():
    result = demo()
    report = result.report()
    for item in result.dropped:
        assert item.message.name() in report
    assert "reserved for the reply" in report


def test_empty_history_packs_to_nothing():
    result = pack([], budget=100)
    assert result.messages == [] and result.used_tokens == 0
