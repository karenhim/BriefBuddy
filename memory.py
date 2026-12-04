"""Correction memory: every consented user correction, searchable by similarity.

Stored in SQLite (data/memory.db). Similarity is TF-IDF over character
n-grams, which runs instantly on a laptop and is good enough to find "another
Finanzamt letter about missing receipts". To swap in real embeddings or
pgvector later, replace `_rank` and keep the public methods.

A correction remembers which letter it came from (source_id). The eval runner
excludes corrections from the letter being tested, so the learning gain is not
inflated by the memory simply handing back the answer.
"""
import sqlite3
import time
from pathlib import Path

from config import DATA_DIR

DEFAULT_PATH = DATA_DIR / "memory.db"

SCHEMA = """CREATE TABLE IF NOT EXISTS corrections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT,
    letter_type TEXT,
    masked_text TEXT NOT NULL,
    field TEXT NOT NULL,
    wrong TEXT,
    right TEXT,
    created_at TEXT NOT NULL
)"""


class Memory:
    def __init__(self, path=DEFAULT_PATH):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute(SCHEMA)

    def add(self, *, source_id, letter_type, masked_text, field, wrong, right):
        self.db.execute(
            "INSERT INTO corrections (source_id, letter_type, masked_text, field, wrong, right,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (source_id, letter_type, masked_text, field,
             None if wrong is None else str(wrong), None if right is None else str(right),
             time.strftime("%Y-%m-%dT%H:%M:%S")))
        self.db.commit()

    def all(self):
        return [dict(r) for r in self.db.execute("SELECT * FROM corrections ORDER BY id")]

    def count(self):
        return self.db.execute("SELECT COUNT(*) FROM corrections").fetchone()[0]

    def search(self, text, k=3, exclude_source=None):
        """The k stored corrections whose letter is most similar to `text`."""
        rows = [r for r in self.all() if exclude_source is None or r["source_id"] != exclude_source]
        if not rows or k <= 0:
            return []
        scores = _rank(text, [r["masked_text"] for r in rows])
        ranked = sorted(zip(scores, range(len(rows))), key=lambda p: -p[0])
        return [dict(rows[i], similarity=round(float(s), 3)) for s, i in ranked[:k] if s > 0]


def _rank(query, documents):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity

    vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), lowercase=True)
    matrix = vectorizer.fit_transform(documents + [query])
    return cosine_similarity(matrix[-1], matrix[:-1])[0]
