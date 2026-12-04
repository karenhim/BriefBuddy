"""Settings: config.example.yaml holds every default, config.yaml overrides.

Unlike the workshop template, nothing fails at import time when config.yaml is
missing: the defaults are enough to run.
"""
from pathlib import Path

import yaml

HERE = Path(__file__).parent
DATA_DIR = HERE / "data"


def _merge(base, override):
    out = dict(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def load_config():
    cfg = yaml.safe_load((HERE / "config.example.yaml").read_text(encoding="utf-8"))
    local = HERE / "config.yaml"
    if local.exists():
        cfg = _merge(cfg, yaml.safe_load(local.read_text(encoding="utf-8")))
    return cfg


CONFIG = load_config()
