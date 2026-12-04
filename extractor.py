"""Extraction agent: masked letter text -> sender, deadline, action (+ confidence).

The prompt is built from four parts, in this order:
  1. the harness's base prompt (system)
  2. the harness's learned rules
  3. up to k similar past corrections from memory
  4. the letter itself
If the prompt is over the per-letter token cap, retrieved examples are dropped
first. The letter itself is never cut.
"""
import json

from config import CONFIG
from grader import normalize_date

FIELDS = ("sender", "deadline", "action")
LETTER_TYPES = ["finanzamt", "buergeramt", "krankenkasse", "rundfunkbeitrag", "jobcenter",
                "einwanderung", "other"]
EXCERPT_CHARS = 600

SCHEMA = {
    "type": "object",
    "properties": {
        "sender": {"type": "string"},
        "deadline": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "action": {"type": "string"},
        "letter_type": {"type": "string", "enum": LETTER_TYPES},
        "confidence": {
            "type": "object",
            "properties": {f: {"type": "number"} for f in FIELDS},
            "required": list(FIELDS),
            "additionalProperties": False,
        },
    },
    "required": ["sender", "deadline", "action", "letter_type", "confidence"],
    "additionalProperties": False,
}


def rules_block(rules):
    if not rules:
        return ""
    return "## Rules learned from past mistakes\n" + "\n".join(f"- {r}" for r in rules) + "\n\n"


def examples_block(examples):
    if not examples:
        return ""
    parts = ["## Similar letters where an earlier answer was corrected"]
    for ex in examples:
        parts.append(
            f"Letter type: {ex['letter_type']}\n"
            f"Excerpt: {ex['masked_text'][:EXCERPT_CHARS]}\n"
            f"Field '{ex['field']}': the wrong answer was {json.dumps(ex['wrong'])}, "
            f"the correct answer is {json.dumps(ex['right'])}.")
    return "\n\n".join(parts) + "\n\n"


def build_messages(harness, letter_text, examples):
    content = (rules_block(harness.rules) + examples_block(examples)
               + f"## Letter\n{letter_text}")
    return [{"role": "user", "content": content}]


def _within_cap(llm, model, system, messages, cap):
    chars = len(system) + sum(len(m["content"]) for m in messages)
    if chars / 3 < cap * 0.7:      # clearly under the cap: skip the counting call
        return True
    return llm.count_tokens(model=model, system=system, messages=messages) <= cap


def extract(letter_text, harness, llm, memory=None, exclude_source=None):
    """Returns (prediction, info). prediction has sender/deadline/action/letter_type/confidence.
    info has the examples used, token usage and whether the cap was exceeded."""
    model = CONFIG["models"]["extraction"]
    cap = CONFIG["token_cap_per_letter"]

    examples = []
    if harness.use_memory and memory is not None:
        examples = memory.search(letter_text, k=harness.k, exclude_source=exclude_source)

    system = harness.extraction_prompt
    messages = build_messages(harness, letter_text, examples)
    while examples and not _within_cap(llm, model, system, messages, cap):
        examples = examples[:-1]
        messages = build_messages(harness, letter_text, examples)
    over_cap = not examples and not _within_cap(llm, model, system, messages, cap)

    reply = llm(model=model, system=system, messages=messages, max_tokens=2000,
                effort="low", schema=SCHEMA, purpose="extraction")
    pred = reply.data
    pred["deadline"] = normalize_date(pred.get("deadline"))
    pred["confidence"] = {f: max(0.0, min(1.0, float(pred["confidence"].get(f, 0))))
                          for f in FIELDS}
    info = {
        "examples": [{k: e[k] for k in ("id", "letter_type", "field", "similarity")}
                     for e in examples],
        "over_cap": over_cap,
        "usage": [reply.usage],
    }
    return pred, info
