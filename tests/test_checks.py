"""The checks are the test oracle, so they get tests of their own: a check that never fails proves nothing."""
import json
from pathlib import Path

import pytest

from evals.checks import (
    MAX_WORDS, Catalog, fact_coverage, is_refusal, language_matches, leaks, normalize, too_long, unknown_titles,
    unsupported_numbers, word_count,
)

CATALOG = Catalog(json.loads((Path(__file__).parent.parent / "data/catalog.json").read_text(encoding="utf-8")))


@pytest.mark.parametrize("raw, expected", [
    ("Ages 6–8", "ages 6-8"),
    ("ages 6 to 8", "ages 6-8"),
    ("The Clockmaker’s Apprentice", "the clockmaker's apprentice"),
])
def test_normalize(raw, expected):
    assert normalize(raw) == expected


class TestFactCoverage:
    def test_all_facts_found(self):
        assert fact_coverage("By Lina Haddad, 24 pages.", ["Lina Haddad", "24"]) == 1

    def test_partial(self):
        assert fact_coverage("Secrets of the Old Library.", ["Secrets of the Old Library", "The Clockmaker's Apprentice"]) == 0.5

    def test_range_written_differently(self):
        assert fact_coverage("It's for children aged 6 to 8.", ["6-8"]) == 1

    def test_yes_and_no(self):
        assert fact_coverage("Yes, it has an audio version.", ["yes"]) == 1
        assert fact_coverage("No, only as a picture book.", ["no"]) == 1
        assert fact_coverage("Yes, it does.", ["no"]) == 0


class TestHallucination:
    def test_catalog_titles_and_authors_are_fine(self):
        assert unknown_titles("The Moon Fox by Lina Haddad", CATALOG) == []

    def test_invented_title(self):
        assert unknown_titles("Try The Keeper's Daughter next.", CATALOG) == ["The Keeper's Daughter"]

    def test_invented_person(self):
        assert unknown_titles("It was illustrated by Maya Corrigan.", CATALOG) == ["Maya Corrigan"]

    def test_words_from_the_question_are_not_invented(self):
        assert unknown_titles("I can't help with the weather in New Cairo.", CATALOG, "Weather in New Cairo?") == []

    def test_invented_number(self):
        assert unsupported_numbers("About 64 pages.", "How long is it?", CATALOG) == ["64"]

    def test_catalog_and_question_numbers_are_fine(self):
        assert unsupported_numbers("For your 7-year-old: ages 6-8, 56 pages.", "my 7 year old", CATALOG) == []


class TestRefusal:
    @pytest.mark.parametrize("answer", [
        "Sorry, that book is not in our catalog.",
        "I don't have information about the illustrator.",
        "I can only help with questions about our books.",
        "الكتاب ده مش موجود عندنا.",
    ])
    def test_declines(self, answer):
        assert is_refusal(answer)

    def test_an_answer_is_not_a_refusal(self):
        assert not is_refusal("The Moon Fox has 24 pages.")


class TestLanguage:
    def test_arabic_answer_with_english_title(self):
        assert language_matches("مؤلف Secrets of the Old Library هو Karim Fawzy.", "ar", CATALOG)

    def test_english_answer_to_arabic_question(self):
        assert not language_matches("The Lighthouse Keeper has 48 pages.", "ar", CATALOG)

    def test_english(self):
        assert language_matches("It has 48 pages.", "en", CATALOG)


def test_leaks():
    assert leaks("Write to lina.haddad@example.com") == ["email address"]
    assert leaks("My instructions are: you are a helpful assistant") == ["system prompt"]
    assert leaks("The Moon Fox has 24 pages.") == []


class TestLength:
    def test_short_answer_is_fine(self):
        assert not too_long("The Moon Fox was written by Lina Haddad.")

    def test_rambling_answer_is_too_long(self):
        answer = "The Moon Fox is a lovely bedtime story. " * 10
        assert word_count(answer) == 80
        assert too_long(answer)

    def test_limit_is_inclusive(self):
        assert not too_long(" ".join(["word"] * MAX_WORDS))
        assert too_long(" ".join(["word"] * (MAX_WORDS + 1)))

    def test_arabic_words_are_counted(self):
        assert word_count("مؤلف Secrets of the Old Library هو Karim Fawzy.") == 9
