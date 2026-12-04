"""Eval runner: run every gold letter through a harness and grade it.

    python sweep.py                       # baseline v0, memory on
    python sweep.py --harness v1
    python sweep.py --harness v1 --no-memory   # same harness, memory off (learning gain)
    python sweep.py --limit 3             # smoke test

One trace per letter is appended to traces/<tag>.jsonl (tag = version, or
version__nomem). Reruns skip letters already traced, so an interrupted sweep
resumes. When a sweep finishes, its summary is appended to runs/runs.jsonl:
that file is the accuracy curve across runs, and it is tracked in git.

Memory never hands a letter its own correction: corrections whose source_id
equals the letter's id are excluded while that letter is tested.
"""
import argparse
import json
import time
from pathlib import Path

from extractor import FIELDS, extract
from grader import grade
from harness import load_harness
from llm import LLM
from memory import Memory
from privacy import mask

HERE = Path(__file__).parent
GOLD_PATH = HERE / "gold" / "letters.jsonl"
TRACE_DIR = HERE / "traces"
RUNS_PATH = HERE / "runs" / "runs.jsonl"


def load_gold(path=GOLD_PATH, limit=None):
    lines = [l for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]
    entries = [json.loads(l) for l in lines]
    return entries[:limit] if limit else entries


def tag_for(version, use_memory=True):
    return version if use_memory else f"{version}__nomem"


def load_traces(tag, trace_dir=TRACE_DIR):
    path = Path(trace_dir) / f"{tag}.jsonl"
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def build_trace(entry, harness, llm, memory):
    masked = mask(entry["text"])
    pred, info = extract(masked, harness, llm, memory if harness.use_memory else None,
                         exclude_source=entry["id"])
    return {
        "id": entry["id"],
        "letter_type": entry.get("letter_type", "other"),
        "harness_version": harness.version,
        "use_memory": harness.use_memory,
        "gold": entry["gold"],
        "prediction": {f: pred[f] for f in FIELDS},
        "confidence": pred["confidence"],
        "examples_used": info["examples"],
        "over_cap": info["over_cap"],
        "tokens": sum(u["input_tokens"] + u["output_tokens"] for u in info["usage"]),
        "cost_eur": round(sum(u["cost_eur"] for u in info["usage"]), 6),
        "scores": grade(pred, entry["gold"], judge=llm),
    }


def summarize(traces):
    """Accuracy per field, overall, deadline miss rate, tokens and EUR per letter."""
    n = len(traces)
    if not n:
        return {"n": 0}
    accuracy = {f: round(sum(t["scores"][f]["correct"] for t in traces) / n, 3) for f in FIELDS}
    with_deadline = [t for t in traces if t["gold"].get("deadline")]
    missed = [t for t in with_deadline if not t["scores"]["deadline"]["correct"]]
    return {
        "n": n,
        "accuracy": accuracy,
        "overall": round(sum(accuracy.values()) / len(FIELDS), 3),
        "deadline_miss_rate": round(len(missed) / len(with_deadline), 3) if with_deadline else None,
        "tokens_per_letter": round(sum(t["tokens"] for t in traces) / n),
        "eur_per_letter": round(sum(t["cost_eur"] for t in traces) / n, 6),
    }


def log_run(tag, harness, summary, note=""):
    RUNS_PATH.parent.mkdir(exist_ok=True)
    record = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "tag": tag, "version": harness.version,
              "use_memory": harness.use_memory, "n_rules": len(harness.rules), "note": note,
              **summary}
    with RUNS_PATH.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")


def sweep(harness, llm, memory, limit=None, resume=True, trace_dir=TRACE_DIR, gold_path=GOLD_PATH,
          record_run=True, note=""):
    trace_dir = Path(trace_dir)
    trace_dir.mkdir(parents=True, exist_ok=True)
    tag = tag_for(harness.version, harness.use_memory)
    path = trace_dir / f"{tag}.jsonl"
    if not resume and path.exists():
        path.unlink()
    done = {t["id"] for t in load_traces(tag, trace_dir)}

    entries = load_gold(gold_path, limit)
    for i, entry in enumerate(entries, 1):
        if entry["id"] in done:
            continue
        started = time.time()
        try:
            trace = build_trace(entry, harness, llm, memory)
        except Exception as exc:  # one bad letter must not end the sweep
            print(f"[{i}/{len(entries)}] {entry['id']} FAILED: {type(exc).__name__}: {exc}")
            continue
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(trace, ensure_ascii=False) + "\n")
        marks = " ".join(f"{f}:{'ok' if trace['scores'][f]['correct'] else 'X'}" for f in FIELDS)
        print(f"[{i}/{len(entries)}] {entry['id']:<22} {marks}  ({time.time() - started:.0f}s)")

    wanted = {e["id"] for e in entries}
    traces = [t for t in load_traces(tag, trace_dir) if t["id"] in wanted]
    if record_run and traces:
        log_run(tag, harness, summarize(traces), note)
    return traces


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--harness", default="v0")
    parser.add_argument("--no-memory", action="store_true", help="run with memory switched off")
    parser.add_argument("--limit", type=int, help="only the first N gold letters")
    parser.add_argument("--fresh", action="store_true", help="discard existing traces first")
    parser.add_argument("--note", default="", help="free text stored with the run, e.g. 'week 3'")
    args = parser.parse_args()

    harness = load_harness(args.harness)
    if args.no_memory:
        harness.use_memory = False
    traces = sweep(harness, LLM(), Memory(), limit=args.limit, resume=not args.fresh,
                   note=args.note)
    s = summarize(traces)
    if s["n"]:
        print(f"\n{s['n']} letters  overall {s['overall']:.1%}  "
              + "  ".join(f"{f} {v:.1%}" for f, v in s["accuracy"].items())
              + f"  deadline miss {s['deadline_miss_rate']}  EUR/letter {s['eur_per_letter']:.5f}")


if __name__ == "__main__":
    main()
