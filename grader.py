"""Field-by-field scoring against the gold labels. No LLM judges sender or deadline.

Keeps the template's return shape {field: {"score": 1..4, "reason": str}} so the
1-4 statistics still work: 4 = correct, 1 = wrong. Each entry also carries
"correct": bool, which is what accuracy is computed from.

  sender    normalised exact match; a more specific prediction is also correct
            ("Finanzamt Berlin-Mitte, Sachgebiet 3" for gold "Finanzamt Berlin-Mitte")
  deadline  exact ISO date match; null == null counts as correct
  action    free text, so exact match is meaningless: a small LLM judge decides
            whether both say the same thing. Without a judge (offline tests),
            content-word overlap >= 0.5 decides.
"""
import re
from datetime import date, datetime

from config import CONFIG

FIELDS = ("sender", "deadline", "action")
NO_ACTION = "no action required"

_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})
_STOP = set("""a an the to for of and or in on at by your you with from this that is are be
der die das den dem des ein eine einen und oder zu zum zur für von im in am an bei ihr ihre
ihren sie bitte""".split())


def normalize(text):
    text = (text or "").lower().translate(_UMLAUTS)
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())


def normalize_date(value):
    """ISO date string or None. Accepts YYYY-MM-DD, DD.MM.YYYY and empty/null-ish values."""
    if value is None:
        return None
    if isinstance(value, (date, datetime)):
        return value.strftime("%Y-%m-%d")
    value = str(value).strip()
    if value.lower() in ("", "null", "none", "n/a", "-"):
        return None
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d.%m.%y", "%Y/%m/%d"):
        try:
            return datetime.strptime(value, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return None


def _words(text):
    return {w.rstrip("s") for w in normalize(text).split() if w not in _STOP and len(w) > 1}


def word_overlap(a, b):
    wa, wb = _words(a), _words(b)
    if not wa or not wb:
        return 0.0
    common = len(wa & wb)
    return 2 * common / (len(wa) + len(wb))


def sender_correct(pred, gold):
    p, g = normalize(pred), normalize(gold)
    return bool(g) and (p == g or set(g.split()) <= set(p.split()))


JUDGE_PROMPT = """Two descriptions of what the reader of an official letter must do.
Do they require the same action from the reader? Small wording differences do not matter;
a missing or different key detail (which document, which year, which appointment) does.
If one says nothing has to be done and the other names a task, they differ.

A: {a}
B: {b}"""

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {"same": {"type": "boolean"}, "reason": {"type": "string"}},
    "required": ["same", "reason"],
    "additionalProperties": False,
}


def action_correct(pred, gold, judge=None):
    if normalize(pred) == normalize(gold):
        return True, "identical"
    no_p, no_g = normalize(pred).startswith(NO_ACTION), normalize(gold).startswith(NO_ACTION)
    if no_p != no_g:
        return False, "one says no action is required, the other names a task"
    if judge is None:
        overlap = word_overlap(pred, gold)
        return overlap >= 0.5, f"word overlap {overlap:.2f}"
    reply = judge(model=CONFIG["models"]["judge"], max_tokens=1000, effort="low",
                  schema=JUDGE_SCHEMA, purpose="judge",
                  messages=[{"role": "user", "content": JUDGE_PROMPT.format(a=gold, b=pred)}])
    return bool(reply.data["same"]), reply.data["reason"]


def _entry(correct, reason):
    return {"score": 4 if correct else 1, "correct": correct, "reason": reason}


def grade(pred, gold, judge=None):
    """Score one prediction against one gold label."""
    scores = {}
    ok = sender_correct(pred.get("sender"), gold.get("sender"))
    scores["sender"] = _entry(ok, f"predicted {pred.get('sender')!r}, gold {gold.get('sender')!r}")

    p_date, g_date = normalize_date(pred.get("deadline")), normalize_date(gold.get("deadline"))
    scores["deadline"] = _entry(p_date == g_date, f"predicted {p_date}, gold {g_date}")

    ok, why = action_correct(pred.get("action", ""), gold.get("action", ""), judge)
    scores["action"] = _entry(ok, f"{why} | predicted {pred.get('action')!r}, "
                                  f"gold {gold.get('action')!r}")
    return scores
