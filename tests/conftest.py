import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from llm import Reply  # noqa: E402
from privacy import mask  # noqa: E402


class FakeLLM:
    """Stands in for llm.LLM: answers by purpose, no network.

    extraction: answers from `answers[letter id]`, found by the letter text. A
    deadline is only right if the prompt contains a rule mentioning 'bis zum'
    (or the letter has no 'bis zum'), which lets tests check the rule gate.
    """

    def __init__(self, gold, proposals=None):
        self.gold = gold
        self.proposals = proposals or []
        self.calls = []

    def _usage(self, purpose):
        return {"purpose": purpose, "model": "fake", "input_tokens": 100, "output_tokens": 20,
                "cost_eur": 0.0001}

    def __call__(self, *, model, messages, purpose="", **kw):
        self.calls.append(purpose)
        content = messages[0]["content"]
        if purpose == "extraction":
            entry = next(e for e in self.gold if mask(e["text"])[:40] in content)
            g = dict(entry["gold"])
            if "bis zum" in entry["text"] and "bis zum" not in content.split("## Letter")[0]:
                g["deadline"] = None  # the model misses the deadline without the rule
            data = {**g, "letter_type": entry["letter_type"],
                    "confidence": {"sender": 0.9, "deadline": 0.8, "action": 0.7}}
            return Reply(text="", data=data, usage=self._usage(purpose))
        if purpose == "judge":
            return Reply(text="", data={"same": True, "reason": "fake"}, usage=self._usage(purpose))
        if purpose == "reflection":
            return Reply(text="", data={"rules": self.proposals}, usage=self._usage(purpose))
        if purpose == "explainer":
            return Reply(text="One. Two. Three.", usage=self._usage(purpose))
        raise AssertionError(f"unexpected purpose {purpose}")

    def count_tokens(self, **kw):
        return 1000


@pytest.fixture
def fake_llm_cls():
    return FakeLLM


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    """Redirect every file the code writes into tmp_path."""
    import harness, llm, reflection, sweep
    monkeypatch.setattr(harness, "HARNESS_DIR", tmp_path / "harnesses")
    monkeypatch.setattr(sweep, "RUNS_PATH", tmp_path / "runs" / "runs.jsonl")
    monkeypatch.setattr(reflection, "RULES_DIR", tmp_path / "rules")
    monkeypatch.setattr(llm, "USAGE_PATH", tmp_path / "usage.jsonl")
    return tmp_path
