"""Turn the mistakes of a gold-set run into memory entries, as if users had corrected them.

    python seed_memory.py --harness v0

Useful before the pilot has real users: it fills memory so that
`sweep.py --no-memory` vs. `sweep.py` (and compare.py --learning-gain) measures
something. Each entry keeps its letter id as source_id, and the eval excludes a
letter's own corrections while testing it, so the gain comes only from *other*,
similar letters (leave-one-out), never from replaying the answer.
"""
import argparse

from analysis import mistakes
from memory import Memory
from privacy import mask
from sweep import load_gold, load_traces, tag_for


def seed(tag, memory, gold_path=None):
    texts = {e["id"]: e["text"] for e in (load_gold(gold_path) if gold_path else load_gold())}
    existing = {(c["source_id"], c["field"]) for c in memory.all()}
    added = 0
    for m in mistakes(load_traces(tag)):
        if (m["id"], m["field"]) in existing or m["id"] not in texts:
            continue
        memory.add(source_id=m["id"], letter_type=m["letter_type"],
                   masked_text=mask(texts[m["id"]]), field=m["field"],
                   wrong=m["predicted"], right=m["gold"])
        added += 1
    return added


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--harness", default="v0")
    args = parser.parse_args()
    memory = Memory()
    added = seed(tag_for(args.harness), memory)
    print(f"Added {added} corrections; memory now holds {memory.count()}.")


if __name__ == "__main__":
    main()
