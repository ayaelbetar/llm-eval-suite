"""Keyword retrieval over the catalog: the books a question is most likely about.

Small on purpose. Retrieval quality is not what this suite measures, so it returns the whole catalog when nothing
matches (the catalog is tiny), and the model still has to answer only from it.
"""
from __future__ import annotations

import re

STOP = {"the", "a", "of", "on", "is", "for", "you", "do", "have", "my", "what", "who", "how", "which", "book", "books"}


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", text.lower()) if w not in STOP and len(w) > 2}


def retrieve(question: str, books: list[dict], limit: int = 3) -> list[dict]:
    q = words(question)
    scored = []
    for book in books:
        text = " ".join([book["title"], book["author"], *book["themes"], *book["formats"]])
        scored.append((len(q & words(text)), book))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    hits = [book for score, book in scored if score > 0][:limit]
    return hits or books
