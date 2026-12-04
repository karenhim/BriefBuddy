"""Thin wrapper around the Anthropic SDK that logs tokens and cost per call.

Every request appends one line to data/usage.jsonl:
    {"ts", "purpose", "model", "input_tokens", "output_tokens", "cost_eur"}
That file is the source for "tokens and EUR per letter" and the weekly budget alert.
"""
import json
import time
from dataclasses import dataclass, field

from config import CONFIG, DATA_DIR

USAGE_PATH = DATA_DIR / "usage.jsonl"
FALLBACK_BETA = "server-side-fallback-2026-07-01"


@dataclass
class Reply:
    text: str
    data: dict | None = None            # parsed JSON when a schema was given
    usage: dict = field(default_factory=dict)


def cost_eur(model, input_tokens, output_tokens, cache_write=0, cache_read=0):
    prices = CONFIG["prices_usd_per_mtok"].get(model)
    if not prices:
        return 0.0
    p_in, p_out = prices
    usd = (input_tokens * p_in + cache_write * p_in * 1.25 + cache_read * p_in * 0.1
           + output_tokens * p_out) / 1_000_000
    return round(usd * CONFIG["eur_per_usd"], 6)


def log_usage(model, usage, purpose):
    cache_write = getattr(usage, "cache_creation_input_tokens", 0) or 0
    cache_read = getattr(usage, "cache_read_input_tokens", 0) or 0
    record = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "purpose": purpose,
        "model": model,
        "input_tokens": usage.input_tokens + cache_write + cache_read,
        "output_tokens": usage.output_tokens,
        "cost_eur": cost_eur(model, usage.input_tokens, usage.output_tokens, cache_write, cache_read),
    }
    DATA_DIR.mkdir(exist_ok=True)
    with USAGE_PATH.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")
    return record


class LLM:
    """Call with keyword arguments; returns a Reply.

    schema    -> structured output (output_config.format); Reply.data holds the dict
    effort    -> output_config.effort (low | medium | high | xhigh | max)
    fallbacks -> server-side refusal fallback (used for the Sonnet reflection call)
    """

    def __init__(self, client=None):
        self._client = client

    @property
    def client(self):
        if self._client is None:
            import anthropic
            self._client = anthropic.Anthropic()  # ANTHROPIC_API_KEY or `ant auth login`
        return self._client

    def __call__(self, *, model, messages, system=None, max_tokens=2000, effort=None,
                 schema=None, fallbacks=False, purpose=""):
        kwargs = {"model": model, "max_tokens": max_tokens, "messages": messages}
        if system:
            kwargs["system"] = system
        output_config = {}
        if effort:
            output_config["effort"] = effort
        if schema:
            output_config["format"] = {"type": "json_schema", "schema": schema}
        if output_config:
            kwargs["output_config"] = output_config

        if fallbacks:
            resp = self.client.beta.messages.create(
                betas=[FALLBACK_BETA], fallbacks="default", **kwargs)
        else:
            resp = self.client.messages.create(**kwargs)

        usage = log_usage(resp.model, resp.usage, purpose)
        if resp.stop_reason == "refusal":
            raise RuntimeError(f"{purpose}: model declined the request ({resp.stop_details})")
        if resp.stop_reason == "max_tokens":
            raise RuntimeError(f"{purpose}: reply cut off at max_tokens={max_tokens}")

        text = "".join(b.text for b in resp.content if b.type == "text").strip()
        return Reply(text=text, data=json.loads(text) if schema else None, usage=usage)

    def count_tokens(self, *, model, messages, system=None):
        kwargs = {"model": model, "messages": messages}
        if system:
            kwargs["system"] = system
        return self.client.messages.count_tokens(**kwargs).input_tokens
