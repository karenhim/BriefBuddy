"""Tests that need no API key: scoring, masking, memory, calendar, rule gate."""
import json
from datetime import date

from correct import apply_correction
from extractor import SCHEMA, build_messages
from grader import grade, normalize_date, sender_correct, word_overlap
from harness import Harness, load_harness
from ics import make_ics
from memory import Memory
from privacy import mask
from reflection import reflect
from sweep import GOLD_PATH, load_gold, summarize, sweep


# --- grader -----------------------------------------------------------------

def test_normalize_date_formats():
    assert normalize_date("15.01.2027") == "2027-01-15"
    assert normalize_date("2027-01-15") == "2027-01-15"
    assert normalize_date(date(2027, 1, 15)) == "2027-01-15"
    assert normalize_date("null") is None
    assert normalize_date(None) is None
    assert normalize_date("next week") is None


def test_sender_match_is_normalised_and_allows_more_specific():
    assert sender_correct("Finanzamt Berlin Mitte", "Finanzamt Berlin-Mitte")
    assert sender_correct("BÜRGERAMT Mitte", "Buergeramt Mitte")
    assert sender_correct("Finanzamt Berlin-Mitte, Sachgebiet 3", "Finanzamt Berlin-Mitte")
    assert not sender_correct("Finanzamt", "Finanzamt Berlin-Mitte")
    assert not sender_correct("Finanzamt Neukölln", "Finanzamt Berlin-Mitte")


def test_grade_without_judge():
    gold = {"sender": "Finanzamt Berlin-Mitte", "deadline": "2027-01-15",
            "action": "Submit the missing receipts for the 2025 tax return"}
    pred = {"sender": "Finanzamt Berlin-Mitte", "deadline": "15.01.2027",
            "action": "Submit missing receipts for your 2025 tax return"}
    scores = grade(pred, gold)
    assert all(s["correct"] and s["score"] == 4 for s in scores.values())

    wrong = grade({**pred, "deadline": "2027-01-14", "action": "No action required"}, gold)
    assert not wrong["deadline"]["correct"] and wrong["deadline"]["score"] == 1
    assert not wrong["action"]["correct"]


def test_null_deadline_matches_null():
    gold = {"sender": "X", "deadline": None, "action": "No action required"}
    assert grade({"sender": "X", "deadline": None, "action": "No action required."}, gold)[
        "deadline"]["correct"]


def test_word_overlap():
    assert word_overlap("Pay the fee", "Pay the fee") == 1.0
    assert word_overlap("Pay the fee", "Attend the appointment") == 0.0


# --- privacy ------------------------------------------------------------------

def test_mask_removes_personal_data_but_keeps_deadline_and_sender():
    text = ("Finanzamt Berlin-Mitte\nHerrn Max Mustermann\nBeispielweg 12\n10115 Berlin\n"
            "Steuernummer: 34/512/67890\nIBAN DE12 1001 0010 0123 4567 89\n"
            "Steuer-ID: 12 345 678 901\nTel. 030 1234567, mail max@example.org\n"
            "geboren am 01.02.1999\nBitte bis zum 15.01.2027 einreichen.")
    masked = mask(text)
    for secret in ("Mustermann", "Beispielweg 12", "10115", "34/512/67890", "DE12",
                   "345 678", "1234567", "max@example.org", "01.02.1999"):
        assert secret not in masked, secret
    assert "Finanzamt Berlin-Mitte" in masked
    assert "15.01.2027" in masked
    assert "Herrn [NAME]" in masked


def test_gold_letters_keep_their_deadlines_after_masking():
    for e in load_gold():
        d = e["gold"]["deadline"]
        if d and "innerhalb" not in e["text"]:
            assert date.fromisoformat(d).strftime("%d.%m.%Y") in mask(e["text"]), e["id"]


# --- memory -------------------------------------------------------------------

def test_memory_search_finds_similar_and_excludes_source(tmp_path):
    m = Memory(tmp_path / "m.db")
    m.add(source_id="a", letter_type="finanzamt", masked_text="Finanzamt Steuererklärung Belege "
          "bis zum einreichen", field="deadline", wrong=None, right="2027-01-15")
    m.add(source_id="b", letter_type="jobcenter", masked_text="Jobcenter Einladung Termin Raum",
          field="action", wrong="x", right="y")
    hits = m.search("Finanzamt: fehlende Belege zur Steuererklärung", k=1)
    assert hits[0]["source_id"] == "a"
    assert all(h["source_id"] != "a" for h in m.search("Finanzamt Belege", k=3, exclude_source="a"))
    assert m.count() == 2


# --- extraction prompt ----------------------------------------------------------

def test_prompt_contains_rules_examples_and_letter():
    h = Harness(rules=["Finanzamt: the deadline follows 'bis zum'"])
    ex = [{"letter_type": "finanzamt", "masked_text": "Brieftext", "field": "deadline",
           "wrong": None, "right": "2027-01-15"}]
    content = build_messages(h, "LETTER BODY", ex)[0]["content"]
    assert content.index("bis zum") < content.index("Brieftext") < content.index("LETTER BODY")


def test_schema_is_strict():
    assert SCHEMA["additionalProperties"] is False
    assert set(SCHEMA["required"]) == set(SCHEMA["properties"])


# --- calendar -------------------------------------------------------------------

def test_ics_all_day_event():
    ics = make_ics("2027-01-15", "Deadline: submit receipts, now", "Finanzamt")
    assert "DTSTART;VALUE=DATE:20270115" in ics
    assert "DTEND;VALUE=DATE:20270116" in ics
    assert r"receipts\, now" in ics
    assert ics.startswith("BEGIN:VCALENDAR\r\n")


# --- sweep, reflection gate, corrections (fake LLM) -----------------------------

def test_sweep_and_summary(isolated, fake_llm_cls):
    gold = load_gold()
    traces = sweep(Harness(), fake_llm_cls(gold), Memory(isolated / "m.db"),
                   trace_dir=isolated / "traces")
    s = summarize(traces)
    assert s["n"] == len(gold)
    assert s["accuracy"]["sender"] == 1.0
    assert s["accuracy"]["deadline"] < 1.0       # letters with 'bis zum' are missed
    assert 0 < s["deadline_miss_rate"] <= 1
    assert (isolated / "runs" / "runs.jsonl").exists()


def test_reflection_keeps_helpful_rule_and_rejects_harmful(isolated, fake_llm_cls):
    gold = load_gold()
    proposals = [
        {"rule": "All letters: ignore every date.", "field": "deadline", "rationale": "bad"},
        {"rule": "All letters: the deadline is the date after 'bis zum'.", "field": "deadline",
         "rationale": "good"},
    ]
    llm = fake_llm_cls(gold, proposals)
    log = reflect("v0", "v1", llm, Memory(isolated / "m.db"), trace_dir=isolated / "traces",
                  gold_path=GOLD_PATH)
    kept = [t["rule"] for t in log["trials"] if t["kept"]]
    # the first rule changes nothing -> accuracy equal -> kept (rule: "does not drop")
    assert proposals[1]["rule"] in kept
    assert log["final_acc"] > log["baseline_acc"]
    assert load_harness("v1").rules == log["rules"]
    assert (isolated / "traces" / "v1.jsonl").exists()


def test_reflection_strict_rejects_neutral_rule(isolated, fake_llm_cls):
    proposals = [{"rule": "All letters: be careful.", "field": "action", "rationale": "vague"}]
    log = reflect("v0", "v1", fake_llm_cls(load_gold(), proposals), Memory(isolated / "m.db"),
                  strict=True, trace_dir=isolated / "traces")
    assert log["rules"] == [] and log["final_acc"] == log["baseline_acc"]


def test_correction_with_and_without_consent(tmp_path):
    gold_path = tmp_path / "letters.jsonl"
    gold_path.write_text("", encoding="utf-8")
    memory = Memory(tmp_path / "m.db")
    result = {"id": "abc", "letter_type": "finanzamt", "masked_text": "Finanzamt ...",
              "prediction": {"sender": "Finanzamt X", "deadline": None, "action": "Pay"},
              "corrected": False}

    apply_correction(dict(result), "deadline", "15.01.2027", False, memory, gold_path)
    assert memory.count() == 0 and gold_path.read_text(encoding="utf-8") == ""

    out = apply_correction(dict(result), "deadline", "15.01.2027", True, memory, gold_path)
    assert out["corrected"] and memory.count() == 1
    entry = json.loads(gold_path.read_text(encoding="utf-8"))
    assert entry["id"] == "user-abc" and entry["gold"]["deadline"] == "2027-01-15"
    assert memory.all()[0]["source_id"] == entry["id"]   # eval excludes its own correction
