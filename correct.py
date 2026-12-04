"""Correct one field of a result. With consent, it becomes a memory entry and a test case.

    python correct.py <result_id> --field deadline --value 2027-01-15
    python correct.py <result_id> --field action --value "Send the enrolment certificate"
    python correct.py <result_id> --field deadline --value none      # letter has no deadline

Without consent the result is only marked as corrected (it still counts for the
correction rate), and nothing is learned from it. With consent:
  - memory gets {masked letter, wrong value, right value, letter type}
  - gold/letters.jsonl gets the letter as a new test case (source "user"), with the
    corrected field and the other fields as predicted. Review these entries before
    the final evaluation: uncorrected fields are only as right as the model was.
"""
import argparse
import json
import time

from extractor import FIELDS
from grader import normalize_date
from memory import Memory
from pipeline import RESULTS_DIR
from sweep import GOLD_PATH, load_gold

CONSENT_TEXT = ("May this masked letter and your correction be stored to improve the app and "
                "to test it? Personal data is masked; you can ask for deletion at any time. [y/N] ")


def apply_correction(result, field, value, consent, memory, gold_path=GOLD_PATH):
    right = normalize_date(value) if field == "deadline" else value
    wrong = result["prediction"][field]
    result.setdefault("corrections", []).append(
        {"field": field, "wrong": wrong, "right": right, "consent": consent,
         "at": time.strftime("%Y-%m-%dT%H:%M:%S")})
    result["corrected"] = True
    if not consent:
        return result

    memory.add(source_id=f"user-{result['id']}", letter_type=result["letter_type"],
               masked_text=result["masked_text"], field=field, wrong=wrong, right=right)

    entries = load_gold(gold_path) if gold_path.exists() else []
    gold_id = f"user-{result['id']}"
    entry = next((e for e in entries if e["id"] == gold_id), None)
    if entry is None:
        entry = {"id": gold_id, "letter_type": result["letter_type"], "source": "user",
                 "text": result["masked_text"],
                 "gold": {f: result["prediction"][f] for f in FIELDS}}
        entries.append(entry)
    entry["gold"][field] = right
    gold_path.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries),
                         encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("result_id")
    parser.add_argument("--field", required=True, choices=FIELDS)
    parser.add_argument("--value", required=True, help="the right value ('none' = no deadline)")
    parser.add_argument("--consent", action="store_true", help="consent given, don't ask")
    args = parser.parse_args()

    path = RESULTS_DIR / f"{args.result_id}.json"
    if not path.exists():
        raise SystemExit(f"No result {args.result_id} in {RESULTS_DIR}")
    result = json.loads(path.read_text(encoding="utf-8"))
    consent = args.consent or input(CONSENT_TEXT).strip().lower() in ("y", "yes", "j", "ja")

    apply_correction(result, args.field, args.value, consent, Memory())
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Saved to memory and gold set." if consent else "Marked as corrected; nothing stored.")


if __name__ == "__main__":
    main()
