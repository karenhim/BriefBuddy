# Behördenbrief Lite

Turns a photo or PDF of a German official letter (Finanzamt, Bürgeramt, Krankenkasse,
Rundfunkbeitrag, Jobcenter, Landesamt für Einwanderung) into one result card:

| Field | Example |
|---|---|
| Sender | Finanzamt Berlin-Mitte |
| Deadline | 2027-01-15 (plus an `.ics` calendar file) |
| Required action | Submit the missing receipts for the 2025 income tax return |
| Plain explanation | 3 sentences in simple English or German, labelled as AI-generated |

It gets more accurate with every user correction. The model is never fine-tuned. Learning
happens through **stored corrections, retrieval of similar past cases, and generated rules
that are only kept if the gold set confirms them.**

Built on the workshop template `09_Self_Improving_Agents`, with the same loop:
**measure → diagnose → mutate → re-measure → compare**, every step saved to disk.

## Architecture

```
photo / PDF ─► ocr.py ─► privacy.py ─► extractor.py ───────────► explainer.py ─► result card + .ics
               (vision)   (mask PII)    │  ▲  ▲                    (3 sentences)     (pipeline.py)
                                        │  │  └ rules  ◄── reflection.py (weekly, Sonnet)
                                        │  └ 3 similar corrections ◄── memory.py ◄── correct.py
                                        ▼                                            (user + consent)
                              sweep.py (gold set) ─► grader.py ─► runs/runs.jsonl ─► viewer.py
```

| Agent / part | File | Model |
|---|---|---|
| OCR | `ocr.py` | `claude-haiku-5-5` vision (text layer of digital PDFs is read directly) |
| 1. Extraction agent | `extractor.py` | `claude-haiku-5-5`, structured JSON output, confidence per field |
| 2. Explainer agent | `explainer.py` | `claude-haiku-5-5` |
| 3. Memory | `memory.py` | SQLite + TF-IDF similarity (no model) |
| 4. Reflection agent | `reflection.py` | `claude-sonnet-5-5`, with server-side refusal fallback |
| 5. Eval runner | `sweep.py`, `grader.py`, `analysis.py`, `compare.py` | `claude-haiku-5-5` only as the judge for the free-text action field |

Which model runs where is set in `config.example.yaml`.

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows; macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
pytest                            # offline tests, no API key needed

ant auth login                    # or set ANTHROPIC_API_KEY
```

To change a setting, copy `config.example.yaml` to `config.yaml` and edit only the keys you
need. `config.yaml` is git-ignored.

## Using it

```bash
# one letter
python pipeline.py gold/samples/finanzamt_01.txt
python pipeline.py ~/Downloads/brief.jpg --lang de

# a field was wrong: correct it (asks for consent before anything is stored)
python correct.py <result_id> --field deadline --value 2027-01-15
```

## The self-learning loop

```bash
python sweep.py --note "baseline week 3"   # 1. measure: v0 on the gold set, memory on
python analysis.py --harness v0            # 2. diagnose: accuracy per field, mistakes, cost
python reflection.py --from v0 --to v1     # 3. mutate: Sonnet proposes rules, each one is gated
python compare.py --baseline v0 --candidate v1    # 4. compare
python sweep.py --harness v1 --no-memory   # 5. learning gain: same harness, memory off ...
python compare.py --learning-gain v1       #    ... vs. memory on
python viewer.py                           # dashboard: accuracy curve across all runs
```

Rule gate: `reflection.py` re-runs the whole gold set for each candidate rule. A rule is kept
only if overall field accuracy does not drop (`--strict`: only if it rises). Every decision is
logged with its measured accuracy in `rules/<version>.json` and shown in the dashboard.

Before real users exist, `python seed_memory.py --harness v0` turns the mistakes of a
gold-set run into memory entries (as if users had corrected them), so the learning gain can
be measured from day one.

**No leaking answers.** Every correction remembers which letter it came from. While a letter
is tested, its own corrections are excluded from retrieval (leave-one-out). Memory can only
help through *other, similar* letters.

## Metrics

| Metric | How measured | Where |
|---|---|---|
| Field accuracy | sender: normalised exact match; deadline: exact ISO date (null = null); action: LLM judge "same required action?" | `sweep.py`, `grader.py` |
| Deadline miss rate | letters with a gold deadline where none or a wrong one was found | `sweep.summarize` |
| Learning gain | accuracy with memory on vs. off, same harness, same letters | `compare.py --learning-gain` |
| Correction rate | share of real results a user corrected | `analysis.py --pilot` |
| Explanation quality | 1–5 rating by 2 team members on 20 letters | manual (not automated) |
| Cost | tokens and € per letter, logged per request in `data/usage.jsonl`; weekly budget alert | `llm.py`, `analysis.py` |

Each finished sweep appends one line to `runs/runs.jsonl`. That file is the accuracy curve for
the progress presentations, so **commit it**. It holds only numbers, never letter text.

## Gold set

`gold/letters.jsonl` has one letter per line:

```json
{"id": "finanzamt_01", "letter_type": "finanzamt", "source": "synthetic",
 "text": "Finanzamt Berlin-Mitte\n...",
 "gold": {"sender": "Finanzamt Berlin-Mitte", "deadline": "2027-01-15",
          "action": "Submit the missing receipts for the 2025 income tax return"}}
```

- `deadline` is an ISO date or `null` (nothing to do). `action` is in English and starts with
  a verb. If there is no task, it is `"No action required"`.
- The 12 letters shipped here are **synthetic and fictitious** (made-up people, IDs and
  insurer). They exist so the loop runs from day one. Replace or extend them with up to 50
  real letters, **anonymised by hand** before they are committed. The automatic masking is a
  safety net, not a guarantee.
- `gold/samples/*.txt` are the same letters as plain files, for trying `pipeline.py`.
- `correct.py` appends user-corrected letters with `"source": "user"`. Review them before the
  final evaluation: only the corrected field was checked by a person.

## Privacy (DSGVO) and AI Act

- **Masking first.** `privacy.mask()` runs right after OCR, before extraction, storage or
  retrieval. It masks names after Herr/Frau, the recipient address block, street addresses,
  postcodes, IBAN, tax numbers and IDs, file numbers, e-mail, phone numbers and birth dates.
  It is regex-based and cannot catch a bare name on its own line.
- **Originals are never stored.** `pipeline.py` reads the file and keeps only the masked text
  and the result (`data/results/`).
- **Consent.** A correction is used for learning or testing only after explicit consent
  (`correct.py`). Without consent it only counts toward the correction rate.
- **Transparency (Art. 50 AI Act).** Every explanation carries an "AI-generated, not legal
  advice" label.
- **Data leaves the machine.** The letter text and image go to the Anthropic API. Before a
  pilot with real users, check the data-processing terms and EU processing options
  (`inference_geo`) and record the decision.
- Everything under `data/` is git-ignored.

## Token budget

- Hard cap per extraction prompt (`token_cap_per_letter`, default 4000). If the prompt is too
  long, retrieved examples are dropped first. The letter itself is never cut: a prompt still
  over the cap is flagged `over_cap`.
- At most 3 retrieved examples (`memory_examples`).
- Every request is logged with tokens and €. `analysis.py` warns when the last 7 days cost
  more than `weekly_budget_eur`.

## Project layout

```
config.py / config.example.yaml   settings (config.yaml overrides, optional)
llm.py          Anthropic client wrapper, usage + cost log
ocr.py          file -> text
privacy.py      masking
harness.py      versioned extraction setup: base prompt, rules, memory on/off, k
extractor.py    extraction agent
explainer.py    explainer agent
memory.py       corrections store + similarity search
pipeline.py     one letter end to end (CLI)
correct.py      user correction with consent (CLI)
grader.py       field scoring
sweep.py        eval runner -> traces/, runs/runs.jsonl
analysis.py     metrics, mistakes, pilot correction rate, budget
reflection.py   rule proposal + gold-set gate -> harnesses/, rules/
compare.py      paired comparison, learning gain
seed_memory.py  bootstrap memory from gold-set mistakes
viewer.py       dashboard/index.html
tests/          offline tests with a fake LLM
```

Tracked in git: code, `gold/`, `harnesses/`, `rules/`, `runs/`. Derived and regenerable:
`traces/`, `analysis/`, `comparisons/`, `dashboard/`. Private: `data/`.

## Known limits

- The model's output varies from run to run (sampling can't be fixed on current models). On a
  50-letter gold set, one letter is 2 percentage points per field. Treat single-letter changes
  in the rule gate as noise, or use `--strict`.
- The action judge is itself a model. Spot-check its verdicts in `traces/*.jsonl` (`reason`).
- Relative deadlines that depend on delivery ("ein Monat nach Bekanntgabe") are ambiguous.
  The gold set labels them `null` when the reader doesn't have to act.

## Next steps (out of scope for this core)

FastAPI backend, React (Vite) upload, result-card and correction UI, PostgreSQL + pgvector
in place of SQLite + TF-IDF (`memory.Memory` keeps the same interface), simple login, and
Tesseract as an offline OCR fallback.
