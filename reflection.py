"""Reflection agent: recent mistakes -> candidate rules -> keep only what the gold set confirms.

    python reflection.py --from v0 --to v1
    python reflection.py --from v1 --to v2 --strict      # keep a rule only if accuracy rises

Steps
  1. Collect the wrong fields from the latest gold-set traces of --from, plus the
     user corrections stored in memory during the last --days days.
  2. The larger model (Sonnet) proposes up to --max-rules short extraction rules,
     e.g. "Finanzamt: the deadline is the date after 'bis zum'".
  3. Each rule is tried on its own on top of the rules kept so far: the whole gold
     set is re-run with it. The rule is kept only if overall field accuracy does
     not drop (--strict: only if it rises).
  4. The kept rules become harness --to (harnesses/<to>.json). The decision log,
     with every candidate and its measured accuracy, goes to rules/<to>.json.

Run weekly, by hand or with Windows Task Scheduler / cron.
"""
import argparse
import json
import shutil
from dataclasses import asdict
from datetime import datetime, timedelta
from pathlib import Path

from analysis import mistakes
from config import CONFIG
from harness import Harness, load_harness, save_harness
from llm import LLM
from memory import Memory
from sweep import GOLD_PATH, TRACE_DIR, log_run, summarize, sweep, tag_for

HERE = Path(__file__).parent
RULES_DIR = HERE / "rules"
MAX_MISTAKES = 40

PROMPT = """You maintain the rule list of an extraction agent that reads German official
letters (Behördenbriefe) and extracts sender, deadline (ISO date) and required action.

## Current rules
{rules}

## Recent mistakes (letter type | field | predicted -> correct | detail)
{mistakes}

Find the recurring patterns behind these mistakes and propose at most {max_rules} NEW rules
that would prevent them on future letters.
- One sentence each, an instruction the extraction agent can follow.
- Start with the letter type the rule is for, e.g. "Finanzamt: ...", or "All letters: ...".
- General: describe the wording pattern in the letter (e.g. "the date after 'bis zum'"),
  never a specific answer, name, date or amount from one letter.
- Do not repeat or contradict a current rule. Fewer good rules beat many weak ones.
- If the mistakes show no pattern a rule could fix, return an empty list."""

SCHEMA = {
    "type": "object",
    "properties": {"rules": {"type": "array", "items": {
        "type": "object",
        "properties": {"rule": {"type": "string"}, "field": {"type": "string"},
                       "rationale": {"type": "string"}},
        "required": ["rule", "field", "rationale"],
        "additionalProperties": False}}},
    "required": ["rules"],
    "additionalProperties": False,
}


def recent_corrections(memory, days):
    since = datetime.now() - timedelta(days=days)
    return [c for c in memory.all() if datetime.fromisoformat(c["created_at"]) >= since]


def mistakes_text(trace_mistakes, corrections):
    lines = [f"{m['letter_type']} | {m['field']} | {m['predicted']!r} -> {m['gold']!r} | "
             f"{m['reason'][:200]}" for m in trace_mistakes]
    lines += [f"{c['letter_type']} | {c['field']} | {c['wrong']!r} -> {c['right']!r} | "
              f"user correction, letter starts: {c['masked_text'][:150]!r}" for c in corrections]
    return "\n".join(lines[:MAX_MISTAKES])


def propose_rules(harness, trace_mistakes, corrections, llm, max_rules):
    reply = llm(
        model=CONFIG["models"]["reflection"], max_tokens=16000, effort="high", schema=SCHEMA,
        fallbacks=True, purpose="reflection",
        messages=[{"role": "user", "content": PROMPT.format(
            rules="\n".join(f"- {r}" for r in harness.rules) or "(none yet)",
            mistakes=mistakes_text(trace_mistakes, corrections), max_rules=max_rules)}])
    return reply.data["rules"][:max_rules]


def _copy_traces(src, dst, version):
    """Reuse the traces of the accepted trial as the new version's traces."""
    lines = [json.loads(l) for l in Path(src).read_text(encoding="utf-8").splitlines() if l.strip()]
    with Path(dst).open("w", encoding="utf-8") as fh:
        for t in lines:
            fh.write(json.dumps({**t, "harness_version": version}, ensure_ascii=False) + "\n")


def reflect(from_version, to_version, llm, memory, *, max_rules=5, days=7, strict=False,
            limit=None, trace_dir=TRACE_DIR, gold_path=GOLD_PATH):
    trace_dir = Path(trace_dir)
    base = load_harness(from_version)
    base.use_memory = True
    base_traces = sweep(base, llm, memory, limit=limit, trace_dir=trace_dir, gold_path=gold_path,
                        record_run=False)
    base_acc = summarize(base_traces)["overall"]

    found = mistakes(base_traces)
    corrections = recent_corrections(memory, days)
    log = {"from": from_version, "to": to_version, "strict": strict, "baseline_acc": base_acc,
           "n_mistakes": len(found), "n_corrections": len(corrections), "trials": []}
    if not found and not corrections:
        print("No mistakes and no recent corrections: nothing to learn.")
        candidates = []
    else:
        candidates = propose_rules(base, found, corrections, llm, max_rules)

    kept, current_acc = list(base.rules), base_acc
    best_traces = trace_dir / f"{tag_for(from_version)}.jsonl"
    trial_dir = trace_dir / "trials" / to_version
    if trial_dir.exists():
        shutil.rmtree(trial_dir)

    for i, cand in enumerate(candidates, 1):
        trial = Harness(**{**asdict(base), "version": f"{to_version}_try{i}",
                           "rules": kept + [cand["rule"]], "parent": from_version})
        print(f"\nTrial {i}/{len(candidates)}: {cand['rule']}")
        traces = sweep(trial, llm, memory, limit=limit, resume=False, trace_dir=trial_dir,
                       gold_path=gold_path, record_run=False)
        acc = summarize(traces)["overall"] if traces else 0.0
        keep = acc > current_acc if strict else acc >= current_acc
        print(f"  accuracy {acc:.1%} vs {current_acc:.1%} -> {'KEEP' if keep else 'reject'}")
        log["trials"].append({**cand, "accuracy": acc, "compared_to": current_acc, "kept": keep})
        if keep:
            kept.append(cand["rule"])
            current_acc = acc
            best_traces = trial_dir / f"{trial.version}.jsonl"

    final = Harness(**{**asdict(base), "version": to_version, "rules": kept,
                       "parent": from_version})
    save_harness(final)
    final_path = trace_dir / f"{tag_for(to_version)}.jsonl"
    _copy_traces(best_traces, final_path, to_version)
    final_traces = [json.loads(l) for l in final_path.read_text(encoding="utf-8").splitlines()
                    if l.strip()]
    log_run(tag_for(to_version), final, summarize(final_traces), note=f"reflection from {from_version}")

    log.update(final_acc=current_acc, rules=kept)
    RULES_DIR.mkdir(exist_ok=True)
    (RULES_DIR / f"{to_version}.json").write_text(
        json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
    return log


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--from", dest="from_version", default="v0")
    parser.add_argument("--to", dest="to_version", default="v1")
    parser.add_argument("--max-rules", type=int, default=5)
    parser.add_argument("--days", type=int, default=7, help="corrections from the last N days")
    parser.add_argument("--strict", action="store_true", help="keep a rule only if accuracy rises")
    parser.add_argument("--limit", type=int, help="only the first N gold letters (smoke test)")
    args = parser.parse_args()

    log = reflect(args.from_version, args.to_version, LLM(), Memory(), max_rules=args.max_rules,
                  days=args.days, strict=args.strict, limit=args.limit)
    print(f"\n{args.to_version}: {len(log['rules'])} rules, accuracy "
          f"{log['baseline_acc']:.1%} -> {log['final_acc']:.1%}. Log: rules/{args.to_version}.json")


if __name__ == "__main__":
    main()
