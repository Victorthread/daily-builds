#!/usr/bin/env python3
"""Jolmar: pack a conversation into a context window on purpose.

A model does not remember your whole conversation. It sees what you
send this time, inside a fixed budget of tokens. When the history
grows past that budget, something has to leave. If nobody decides
what leaves, the oldest messages usually fall off quietly, and that
is often where the promise, the address or the rule was.

Jolmar makes the decision explicit:

* system messages and anything you pin are never dropped silently.
  If they alone bust the budget, Jolmar refuses and says so.
* room is reserved for the reply before history is packed.
* the newest turns are kept first, oldest unpinned turns leave first,
  and the original order is preserved.
* a short omission marker stands where messages were dropped, so the
  model knows there is a gap instead of inventing one.
* every dropped message is reported with a reason. Nothing vanishes
  without a line in the report.

Token counts here are an estimate. Real tokenisers differ by model,
so Jolmar accepts your own counter. The packing rules are the point,
not the estimate.

Standard library only. No network.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from dataclasses import dataclass, field
from typing import Callable, Iterable, Sequence

Counter = Callable[[str], int]

_WORD = re.compile(r"[A-Za-z]+|[0-9]+|[^\sA-Za-z0-9]")


def estimate_tokens(text: str) -> int:
    """Rough token estimate, honest about being rough.

    Common English words cost about a token each, long words split
    into pieces, numbers split into short chunks, and punctuation
    usually rides along or stands alone. This lands near four
    characters per token for plain prose and higher for code, ids
    and numbers, which is the direction that keeps you safe.
    Swap in a real tokeniser for production counts.
    """
    total = 0
    for piece in _WORD.findall(text):
        if piece.isalpha():
            total += max(1, math.ceil(len(piece) / 5))
        elif piece.isdigit():
            total += max(1, math.ceil(len(piece) / 3))
        else:
            total += 1
    return total


@dataclass(frozen=True)
class Message:
    role: str                 # system, user, assistant, tool, note
    content: str
    pinned: bool = False      # facts that must survive: promises, ids, rules
    label: str = ""           # short name for reports, e.g. "refund promise"

    @property
    def mandatory(self) -> bool:
        return self.pinned or self.role == "system"

    def name(self) -> str:
        return self.label or f"{self.role}: {self.content[:38]}"


@dataclass
class Dropped:
    message: Message
    tokens: int
    reason: str
    index: int = 0


@dataclass
class Packed:
    messages: list[Message]
    budget: int
    reserved_for_reply: int
    used_tokens: int
    dropped: list[Dropped] = field(default_factory=list)

    @property
    def headroom(self) -> int:
        return self.budget - self.reserved_for_reply - self.used_tokens

    def report(self) -> str:
        lines = [
            f"budget {self.budget} tokens, "
            f"{self.reserved_for_reply} reserved for the reply, "
            f"{self.used_tokens} used, {self.headroom} spare",
            f"kept {len(self.messages)} messages, "
            f"dropped {len(self.dropped)}",
        ]
        for item in self.dropped:
            lines.append(
                f"  dropped [{item.message.name()}] "
                f"({item.tokens} tokens): {item.reason}")
        return "\n".join(lines)


class BudgetTooSmall(Exception):
    """Mandatory messages alone do not fit. Refuse, do not trim rules."""


def pack(messages: Sequence[Message], budget: int,
         reserve_for_reply: int = 0,
         counter: Counter = estimate_tokens,
         omission_marker: bool = True) -> Packed:
    """Choose what the model sees, and report what it will not."""
    if budget <= 0:
        raise ValueError("budget must be positive")
    if reserve_for_reply < 0 or reserve_for_reply >= budget:
        raise ValueError("reserve_for_reply must leave room for history")
    room_total = budget - reserve_for_reply
    room = room_total

    costs = [counter(m.content) + 4 for m in messages]  # role framing
    # If anything will be dropped, the omission marker needs room too.
    # Reserve it up front instead of discovering the overflow at the end.
    marker_reserve = 0
    if omission_marker and sum(costs) > room:
        marker_reserve = counter(
            f"[{len(messages)} earlier messages omitted. "
            f"Do not assume their contents.]") + 4
        room -= marker_reserve
    mandatory = [i for i, m in enumerate(messages) if m.mandatory]
    mandatory_cost = sum(costs[i] for i in mandatory)
    if mandatory_cost > room:
        names = ", ".join(messages[i].name() for i in mandatory)
        raise BudgetTooSmall(
            f"mandatory messages need {mandatory_cost} tokens but only "
            f"{room} are available ({names}). Shorten the rules, raise "
            f"the budget, or unpin something on purpose.")

    # The newest message is the question being answered. Dropping it
    # to keep small talk would be packing, but not thinking.
    keep = set(mandatory)
    used = mandatory_cost
    if messages and (len(messages) - 1) not in keep:
        last = len(messages) - 1
        if used + costs[last] > room:
            raise BudgetTooSmall(
                f"the latest message alone needs {costs[last]} tokens "
                f"and only {room - used} remain after the mandatory "
                f"messages. Split it, summarise it, or raise the budget.")
        keep.add(last)
        used += costs[last]

    # Fill the remaining room with the newest unpinned turns first.
    # A user question and the assistant answer after it travel together,
    # so the model never sees an answer whose question was dropped.
    units: list[list[int]] = []
    i = 0
    while i < len(messages):
        if (messages[i].role == "user" and i + 1 < len(messages)
                and messages[i + 1].role == "assistant"
                and not messages[i].mandatory
                and not messages[i + 1].mandatory):
            units.append([i, i + 1])
            i += 2
        else:
            units.append([i])
            i += 1
    for unit in reversed(units):
        fresh = [i for i in unit if i not in keep]
        if not fresh or len(fresh) != len(unit):
            continue
        cost = sum(costs[i] for i in unit)
        if used + cost <= room:
            keep.update(unit)
            used += cost

    dropped = [
        Dropped(messages[i], costs[i],
                "oldest unpinned history leaves first when room runs out", i)
        for i in range(len(messages)) if i not in keep
    ]

    kept: list[Message] = []
    marker = Message(
        "note",
        f"[{len(dropped)} earlier messages omitted. "
        f"Do not assume their contents.]",
        label="omission marker")
    marker_cost = counter(marker.content) + 4 if dropped and omission_marker else 0

    # The marker has to fit too. If it does not, drop the oldest kept
    # unpinned message to make room, and say that in the report.
    while dropped and omission_marker and used + marker_cost > room_total:
        candidates = [i for i in sorted(keep)
                      if not messages[i].mandatory
                      and i != len(messages) - 1]
        if not candidates:
            break
        victim = candidates[0]
        keep.discard(victim)
        used -= costs[victim]
        dropped.append(Dropped(
            messages[victim], costs[victim],
            "dropped to make room for the omission marker", victim))
        marker = Message(
            "note",
            f"[{len(dropped)} earlier messages omitted. "
            f"Do not assume their contents.]",
            label="omission marker")
        marker_cost = counter(marker.content) + 4
    dropped.sort(key=lambda d: d.index)

    inserted = False
    for i, message in enumerate(messages):
        if i in keep:
            kept.append(message)
        elif dropped and omission_marker and not inserted:
            kept.append(marker)
            inserted = True
    if dropped and omission_marker and not inserted:
        kept.insert(0, marker)
    if dropped and omission_marker:
        used += marker_cost

    return Packed(kept, budget, reserve_for_reply, used, dropped)


def demo() -> Packed:
    """A support chat that outgrew a small window. Example, not a client."""
    return pack(demo_messages(), budget=240, reserve_for_reply=60)


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Pack a demo conversation into a token budget.")
    parser.add_argument("--budget", type=int, default=240)
    parser.add_argument("--reserve", type=int, default=60,
                        help="tokens held back for the reply")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(list(argv) if argv is not None else None)

    history_budget = args.budget
    try:
        result = demo() if (args.budget, args.reserve) == (240, 60) else \
            pack(demo_messages(), history_budget, args.reserve)
    except BudgetTooSmall as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps({
            "budget": result.budget,
            "reserved_for_reply": result.reserved_for_reply,
            "used_tokens": result.used_tokens,
            "headroom": result.headroom,
            "kept": [{"role": m.role, "label": m.name(),
                      "content": m.content} for m in result.messages],
            "dropped": [{"label": d.message.name(), "tokens": d.tokens,
                         "reason": d.reason} for d in result.dropped],
        }, indent=2))
        return 0

    print("What the model will see:\n")
    for message in result.messages:
        print(f"[{message.role}] {message.content}")
    print("\n" + result.report())
    return 0


def demo_messages() -> list[Message]:
    return [
        Message("system",
                "You are a support assistant for a shoe shop. Be brief. "
                "Never promise a refund above 50 without a manager.",
                label="system rules"),
        Message("user", "My order 88142 arrived with the left shoe scuffed.",
                pinned=True, label="order 88142"),
        Message("assistant",
                "Sorry about that. I can offer a replacement pair or a "
                "refund of 42 to your card within five working days.",
                pinned=True, label="refund promise of 42"),
        Message("user", "How long does delivery usually take to Leeds?"),
        Message("assistant", "Two to three working days with standard post."),
        Message("user", "And do you sell the same shoe in brown?"),
        Message("assistant", "Yes, in sizes 7 to 11, while stock lasts."),
        Message("user", "What about gift wrapping for my brother?"),
        Message("assistant", "Gift wrap is 4 and hides the price on the slip."),
        Message("user",
                "Back to the scuffed shoe. I would like the refund you "
                "offered, please. How much was it and when does it land?"),
    ]


if __name__ == "__main__":
    raise SystemExit(main())
