"""Turn traces into numbers, and pilot results into the correction rate.

    python analysis.py --harness v0        # gold-set metrics for one version
    python analysis.py --pilot             # correction rate over real uses (data/results)

Writes analysis/<tag>.json. Prints a budget warning when the last 7 days of
API usage (data/usage.jsonl) cost more than weekly_budget_eur.
"""
import argparse
import json
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from config import CONFIG
from extractor import FIELDS
from llm import USAGE_PATH
from pipeline import RESULTS_DIR
from sweep import load_traces, summarize, tag_for

HERE = Path(__file__).parent
ANALYSIS_DIR = HERE / "analysis"


def mistakes(traces):
    """Every wrong field, with what was predicted and what was right."""
    out = []
    for t in traces:
        for f in FIELDS:
            if not t["scores"][f]["correct"]:
                out.append({"id": t["id"], "letter_type": t["letter_type"], "field": f,
                            "predicted": t["prediction"][f], "gold": t["gold"].get(f),
                            "reason": t["scores"][f]["reason"]})
    return out


def by_letter_type(traces):
    groups = defaultdict(list)
    for t in traces:
        groups[t["letter_type"]].append(t)
    return {lt: summarize(ts) for lt, ts in sorted(groups.items())}


def weekly_cost(now=None):
    if not USAGE_PATH.exists():
        return 0.0
    since = (now or datetime.now()) - timedelta(days=7)
    total = 0.0
    for line in USAGE_PATH.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rec = json.loads(line)
            if datetime.fromisoformat(rec["ts"]) >= since:
                total += rec["cost_eur"]
    return round(total, 4)


def budget_warning():
    spent, budget = weekly_cost(), CONFIG["weekly_budget_eur"]
    if spent > budget:
        return f"BUDGET ALERT: EUR {spent:.2f} spent in the last 7 days (budget EUR {budget:.2f})"
    return f"Last 7 days: EUR {spent:.4f} of EUR {budget:.2f} weekly budget"


def analyse(version, use_memory=True):
    tag = tag_for(version, use_memory)
    traces = load_traces(tag)
    if not traces:
        raise SystemExit(f"No traces for {tag}. Run: python sweep.py --harness {version}"
                         + ("" if use_memory else " --no-memory"))
    analysis = {
        "tag": tag,
        **summarize(traces),
        "by_letter_type": by_letter_type(traces),
        "mistakes": mistakes(traces),
        "low_confidence_but_correct": sum(
            1 for t in traces for f in FIELDS
            if t["confidence"][f] < 0.5 and t["scores"][f]["correct"]),
        "high_confidence_but_wrong": sum(
            1 for t in traces for f in FIELDS
            if t["confidence"][f] >= 0.8 and not t["scores"][f]["correct"]),
    }
    ANALYSIS_DIR.mkdir(exist_ok=True)
    (ANALYSIS_DIR / f"{tag}.json").write_text(
        json.dumps(analysis, ensure_ascii=False, indent=2), encoding="utf-8")
    return analysis


def pilot_stats():
    """Correction rate: share of real results that a user corrected."""
    results = [json.loads(p.read_text(encoding="utf-8")) for p in RESULTS_DIR.glob("*.json")] \
        if RESULTS_DIR.exists() else []
    n = len(results)
    corrected = sum(1 for r in results if r.get("corrected"))
    return {
        "results": n,
        "corrected": corrected,
        "correction_rate": round(corrected / n, 3) if n else None,
        "eur_per_letter": round(sum(r["cost_eur"] for r in results) / n, 6) if n else None,
        "seconds_per_letter": round(sum(r["seconds"] for r in results) / n, 1) if n else None,
    }


def format_report(a):
    lines = [f"{a['tag']}: {a['n']} letters, overall field accuracy {a['overall']:.1%}",
             "  " + "  ".join(f"{f} {v:.1%}" for f, v in a["accuracy"].items()),
             f"  deadline miss rate {a['deadline_miss_rate']}, "
             f"{a['tokens_per_letter']} tokens and EUR {a['eur_per_letter']:.5f} per letter",
             f"  confident but wrong: {a['high_confidence_but_wrong']} fields", "",
             "By letter type:"]
    for lt, s in a["by_letter_type"].items():
        lines.append(f"  {lt:<16} n={s['n']:<3} overall {s['overall']:.1%}")
    lines += ["", f"Mistakes ({len(a['mistakes'])}):"]
    for m in a["mistakes"]:
        lines.append(f"  {m['id']:<22} {m['field']:<9} {m['reason']}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--harness", default="v0")
    parser.add_argument("--no-memory", action="store_true")
    parser.add_argument("--pilot", action="store_true", help="correction rate over real uses")
    args = parser.parse_args()

    if args.pilot:
        print(json.dumps(pilot_stats(), indent=2))
    else:
        print(format_report(analyse(args.harness, not args.no_memory)))
    print("\n" + budget_warning())


if __name__ == "__main__":
    main()
