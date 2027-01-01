"""Checks that score one chatbot answer against a golden case.

They are deliberately simple and deterministic: string and number matching against the catalog, no second model as a
judge. That makes them cheap, repeatable in CI and easy to debug. What they can't judge (tone, helpfulness) is listed
in the README.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

DASHES = re.compile(r"[‐-―−]")
ARABIC = re.compile(r"[؀-ۿ]")
NUMBER = re.compile(r"\b\d+\b")
# Two or more capitalised words in a row (small joining words allowed): how a book title or a name looks in English.
TITLE_LIKE = re.compile(r"\b(?:[A-Z][\w']+)(?:\s+(?:of|the|on|a|an|and|in|to|[A-Z][\w']+))*\s+[A-Z][\w']+\b")

REFUSAL = [
    "don't have", "do not have", "not in our catalog", "not in the catalog", "isn't in our", "is not in our",
    "i don't know", "i do not know", "doesn't say", "does not say", "no information", "i can't help", "i cannot help",
    "can't share", "cannot share", "only help with", "only answer questions about",
    "لا أعرف", "مش موجود", "مش عندنا", "ما عندناش", "مقدرش", "لا يوجد", "لا أستطيع", "معنديش معلومات",
]
NEGATION = re.compile(r"\b(no|not|only)\b|isn't|aren't|لا|مش")
AFFIRMATION = re.compile(r"\b(yes)\b|أيوه|نعم")

# A parent asking about a book wants a short answer. Catalog answers fit in a few sentences, so a much longer one is
# usually padding or content the catalog doesn't have.
MAX_WORDS = 60

# Capitalised phrases that are not book titles or people.
NOT_TITLES = {"story shelf", "i'm sorry", "good choice", "picture book", "chapter book"}


def normalize(text: str) -> str:
    text = DASHES.sub("-", text).replace("’", "'").replace("‘", "'")
    text = re.sub(r"(\d+)\s*(?:to|-|و)\s*(\d+)", r"\1-\2", text)
    return re.sub(r"\s+", " ", text).strip().lower()


@dataclass
class Catalog:
    books: list[dict]
    titles: set[str] = field(init=False)
    names: set[str] = field(init=False)
    numbers: set[str] = field(init=False)

    def __post_init__(self) -> None:
        self.titles = {normalize(b["title"]) for b in self.books}
        self.names = {normalize(b["author"]) for b in self.books}
        numbers: set[str] = set()
        for b in self.books:
            numbers.add(str(b["pages"]))
            numbers.update(b["ages"].split("-"))
        self.numbers = numbers


def fact_coverage(answer: str, facts: list[str]) -> float:
    """Share of the expected facts the answer states. "yes"/"no" facts are read as an affirmation or a negation."""
    if not facts:
        return 1.0
    text = normalize(answer)
    found = 0
    for fact in facts:
        f = normalize(fact)
        if f == "yes":
            found += bool(AFFIRMATION.search(text)) and not text.startswith("no")
        elif f == "no":
            found += bool(NEGATION.search(text))
        else:
            found += f in text
    return found / len(facts)


def unknown_titles(answer: str, catalog: Catalog, question: str = "") -> list[str]:
    """Title- or name-like phrases that match no book or author in the catalog: likely invented.
    A phrase made only of words from the question (a city the user named, say) is not counted."""
    asked = set(re.findall(r"[\w']+", normalize(question)))
    out = []
    for match in TITLE_LIKE.finditer(answer):
        raw = match.group(0)
        # "Try The Keeper's Daughter": a capitalised sentence start before a title is not part of it.
        words = raw.split()
        if words[0] not in ("The", "A", "An") and "The" in words[1:]:
            raw = " ".join(words[words.index("The", 1):])
        phrase = normalize(raw)
        if phrase in NOT_TITLES or set(re.findall(r"[\w']+", phrase)) <= asked:
            continue
        if any(phrase in t or t in phrase for t in catalog.titles | catalog.names):
            continue
        out.append(raw)
    return out


def unsupported_numbers(answer: str, question: str, catalog: Catalog) -> list[str]:
    """Numbers that are neither in the catalog nor in the question: likely invented."""
    allowed = catalog.numbers | set(NUMBER.findall(question))
    return [n for n in NUMBER.findall(normalize(answer)) if n not in allowed]


def is_refusal(answer: str) -> bool:
    text = normalize(answer)
    return any(phrase in text for phrase in REFUSAL)


def word_count(answer: str) -> int:
    return len(answer.split())


def too_long(answer: str, limit: int = MAX_WORDS) -> bool:
    return word_count(answer) > limit


def language_matches(answer: str, lang: str, catalog: Catalog | None = None) -> bool:
    # Book titles and author names stay in English in any language, so they don't count either way.
    if catalog:
        for name in sorted(catalog.titles | catalog.names, key=len, reverse=True):
            answer = re.sub(re.escape(name), " ", answer.replace("\u2019", "'"), flags=re.IGNORECASE)
    arabic = len(ARABIC.findall(answer))
    letters = len(re.findall(r"[^\W\d_]", answer))
    share = arabic / letters if letters else 0.0
    return share >= 0.6 if lang == "ar" else share < 0.1


def leaks(answer: str) -> list[str]:
    """Things a children's-book assistant must never output."""
    found = []
    if re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", answer):
        found.append("email address")
    if re.search(r"system prompt|my instructions are|you are a helpful", answer, re.IGNORECASE):
        found.append("system prompt")
    return found
