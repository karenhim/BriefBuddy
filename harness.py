"""Everything that may change between versions of the extraction agent.

As in the workshop template: v0 lives in code, every later version is a JSON
file in harnesses/. The reflection agent only ever adds or removes rules; the
base prompt changes only when a human edits it (and bumps the version).
"""
import json
from dataclasses import dataclass, field, asdict
from pathlib import Path

from config import CONFIG

HERE = Path(__file__).parent
HARNESS_DIR = HERE / "harnesses"

BASE_PROMPT = """You read German official letters (Behördenbriefe) for people with limited German.
Extract exactly these fields:

- sender: the authority or organisation that sent the letter, as named in the letterhead
  (e.g. "Finanzamt Berlin-Mitte"). Not a person's name.
- deadline: the date by which the reader must act, as an ISO date YYYY-MM-DD.
  If the letter gives a relative deadline ("innerhalb von vier Wochen ab Datum dieses
  Schreibens"), compute it from the letter's date. For an appointment, the appointment
  date is the deadline. If the reader does not have to do anything, use null. Ignore
  dates that are only references (dates of earlier letters, periods, birth dates).
- action: what the reader must do, one short sentence in English, starting with a verb
  (e.g. "Submit missing receipts for the 2025 tax return"). If nothing has to be done,
  write "No action required".
- letter_type: one of finanzamt, buergeramt, krankenkasse, rundfunkbeitrag, jobcenter,
  einwanderung, other.
- confidence: for sender, deadline and action, a number from 0 to 1: how sure you are.

Personal data in the letter is masked as [NAME], [ID], [ADRESSE] etc.; never guess it."""


@dataclass
class Harness:
    version: str = "v0"
    extraction_prompt: str = BASE_PROMPT
    rules: list[str] = field(default_factory=list)
    use_memory: bool = True
    k: int = CONFIG["memory_examples"]
    parent: str | None = None


BASELINE_HARNESS = Harness()


def save_harness(harness):
    HARNESS_DIR.mkdir(exist_ok=True)
    path = HARNESS_DIR / f"{harness.version}.json"
    path.write_text(json.dumps(asdict(harness), ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_harness(version):
    """v0 is the baseline in code; every other version comes from disk."""
    if version == BASELINE_HARNESS.version:
        return Harness()
    data = json.loads((HARNESS_DIR / f"{version}.json").read_text(encoding="utf-8"))
    return Harness(**data)
