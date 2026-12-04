"""One letter end to end: read -> mask -> extract -> explain -> result card + .ics.

    python pipeline.py path/to/letter.jpg
    python pipeline.py gold/samples/finanzamt_01.txt --lang de
    python pipeline.py letter.pdf --harness v2 --no-memory

The original file is only read, never copied. What is stored is the masked text
and the result (data/results/<id>.json), which correct.py needs for corrections.
"""
import argparse
import json
import time
import uuid

from config import CONFIG, DATA_DIR
from explainer import explain
from extractor import FIELDS, extract
from harness import load_harness
from ics import make_ics
from llm import LLM
from memory import Memory
from ocr import read_letter
from privacy import mask

RESULTS_DIR = DATA_DIR / "results"
ICS_DIR = DATA_DIR / "ics"


def process(path, harness, llm, memory, language=None):
    started = time.time()
    masked = mask(read_letter(path, llm))
    pred, info = extract(masked, harness, llm, memory)
    explanation, explain_usage = explain(masked, pred, llm, language)
    usage = info["usage"] + [explain_usage]

    result = {
        "id": uuid.uuid4().hex[:10],
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "harness_version": harness.version,
        "letter_type": pred["letter_type"],
        "prediction": {f: pred[f] for f in FIELDS},
        "confidence": pred["confidence"],
        "explanation": explanation,
        "examples_used": info["examples"],
        "over_token_cap": info["over_cap"],
        "masked_text": masked,
        "corrected": False,
        "tokens": sum(u["input_tokens"] + u["output_tokens"] for u in usage),
        "cost_eur": round(sum(u["cost_eur"] for u in usage), 6),
        "seconds": round(time.time() - started, 1),
        "ics": None,
    }
    if pred["deadline"]:
        ICS_DIR.mkdir(parents=True, exist_ok=True)
        ics_path = ICS_DIR / f"{result['id']}.ics"
        ics_path.write_text(make_ics(pred["deadline"], f"Deadline: {pred['action']}",
                                     f"{pred['sender']}\n{explanation['text']}"), encoding="utf-8")
        result["ics"] = str(ics_path)

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / f"{result['id']}.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def format_card(result):
    p, c = result["prediction"], result["confidence"]
    lines = [
        f"Result {result['id']}  ({result['letter_type']}, harness {result['harness_version']})",
        "-" * 60,
        f"Sender    {p['sender']}   [{c['sender']:.0%}]",
        f"Deadline  {p['deadline'] or '-'}   [{c['deadline']:.0%}]",
        f"Action    {p['action']}   [{c['action']:.0%}]",
        "",
        result["explanation"]["text"],
        f"({result['explanation']['label']})",
        "-" * 60,
        f"Calendar file: {result['ics'] or 'none (no deadline)'}",
        f"{result['tokens']} tokens, EUR {result['cost_eur']:.4f}, {result['seconds']}s",
        f"Wrong field? python correct.py {result['id']} --field deadline --value 2027-01-15",
    ]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("letter", help=".txt, .pdf, .jpg, .png or .webp")
    parser.add_argument("--harness", default="v0")
    parser.add_argument("--lang", choices=["en", "de"], default=CONFIG["explanation_language"])
    parser.add_argument("--no-memory", action="store_true", help="ignore past corrections")
    args = parser.parse_args()

    harness = load_harness(args.harness)
    if args.no_memory:
        harness.use_memory = False
    print(format_card(process(args.letter, harness, LLM(), Memory(), args.lang)))


if __name__ == "__main__":
    main()
