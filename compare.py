"""Compare two runs on the gold letters both of them traced.

    python compare.py --baseline v0 --candidate v1      # did the new rules help?
    python compare.py --learning-gain v1                # v1 memory off vs. memory on

Writes comparisons/<a>_vs_<b>.json.
"""
import argparse
import json
from pathlib import Path

from extractor import FIELDS
from sweep import load_traces, tag_for

HERE = Path(__file__).parent
COMPARISON_DIR = HERE / "comparisons"


def paired_traces(baseline_tag, candidate_tag):
    a = {t["id"]: t for t in load_traces(baseline_tag)}
    b = {t["id"]: t for t in load_traces(candidate_tag)}
    shared = sorted(set(a) & set(b))
    if not shared:
        raise SystemExit(f"No gold letters traced by both {baseline_tag} and {candidate_tag}.")
    return [(a[i], b[i]) for i in shared]


def compare(baseline_tag, candidate_tag):
    pairs = paired_traces(baseline_tag, candidate_tag)
    n = len(pairs)
    fields = {}
    for f in FIELDS:
        before = [x["scores"][f]["correct"] for x, _ in pairs]
        after = [y["scores"][f]["correct"] for _, y in pairs]
        fields[f] = {
            "baseline_acc": round(sum(before) / n, 3),
            "candidate_acc": round(sum(after) / n, 3),
            "delta": round((sum(after) - sum(before)) / n, 3),
            "fixed": sum(1 for x, y in zip(before, after) if y and not x),
            "broken": sum(1 for x, y in zip(before, after) if x and not y),
        }
    overall = lambda key: round(sum(v[key] for v in fields.values()) / len(FIELDS), 3)
    result = {"baseline": baseline_tag, "candidate": candidate_tag, "n": n,
              "baseline_acc": overall("baseline_acc"), "candidate_acc": overall("candidate_acc"),
              "delta": round(overall("candidate_acc") - overall("baseline_acc"), 3),
              "fields": fields}
    COMPARISON_DIR.mkdir(exist_ok=True)
    (COMPARISON_DIR / f"{baseline_tag}_vs_{candidate_tag}.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8")
    return result


def format_report(r):
    head = f"{r['baseline']} -> {r['candidate']}   {r['n']} letters traced by both"
    lines = [head, "=" * len(head), f"{'field':<10}{'before':>9}{'after':>9}{'delta':>9}   fixed/broken"]
    for f, v in r["fields"].items():
        lines.append(f"{f:<10}{v['baseline_acc']:>9.1%}{v['candidate_acc']:>9.1%}"
                     f"{v['delta']:>+9.1%}   {v['fixed']}/{v['broken']}")
    lines.append(f"{'OVERALL':<10}{r['baseline_acc']:>9.1%}{r['candidate_acc']:>9.1%}"
                 f"{r['delta']:>+9.1%}")
    lines.append(f"\nOne letter = {1 / r['n']:.1%} per field. On a small gold set, read single-letter "
                 "changes as noise.")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--baseline", default="v0")
    parser.add_argument("--candidate", default="v1")
    parser.add_argument("--learning-gain", metavar="VERSION",
                        help="compare VERSION with memory off against memory on")
    args = parser.parse_args()

    if args.learning_gain:
        a, b = tag_for(args.learning_gain, False), tag_for(args.learning_gain, True)
    else:
        a, b = args.baseline, args.candidate
    print(format_report(compare(a, b)))


if __name__ == "__main__":
    main()
