"""Unit tests for question_banks and its dispatch in game_engine (no server needed)."""
import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import game_engine
import question_banks

BUILDERS = {
    "flags": question_banks.build_flag_questions,
    "shapes": question_banks.build_shape_questions,
    "capitals": question_banks.build_capital_questions,
}
DIFFICULTIES = ("easy", "medium", "hard", "mixed")


@pytest.mark.parametrize("bank", BUILDERS)
@pytest.mark.parametrize("difficulty", DIFFICULTIES)
@pytest.mark.parametrize("n", (1, 5, 10, 15))
def test_returns_exactly_n_valid_questions(bank, difficulty, n):
    for _ in range(20):
        qs = BUILDERS[bank](n, difficulty, set())
        assert len(qs) == n
        assert len({q["hash"] for q in qs}) == n
        for q in qs:
            assert len(set(q["options"])) == 4
            assert 0 <= q["correct_index"] < 4
            assert q["options"][q["correct_index"]] in q["explanation"]


@pytest.mark.parametrize("bank", BUILDERS)
@pytest.mark.parametrize("difficulty", DIFFICULTIES)
def test_rematches_never_run_dry(bank, difficulty):
    seen = set()
    for _ in range(30):
        qs = BUILDERS[bank](15, difficulty, seen)
        assert len(qs) == 15
        seen |= {q["hash"] for q in qs}


@pytest.mark.parametrize("bank", BUILDERS)
def test_rematch_prefers_unseen_questions(bank):
    first = {q["hash"] for q in BUILDERS[bank](15, "mixed", set())}
    second = {q["hash"] for q in BUILDERS[bank](15, "mixed", first)}
    assert not first & second


def test_difficulty_limits_the_answer_tier():
    tier = {c["name"]: c["tier"] for c in question_banks.COUNTRIES}
    allowed = {"easy": {1}, "medium": {1, 2}, "hard": {2, 3}, "mixed": {1, 2, 3}}
    for difficulty, tiers in allowed.items():
        for q in question_banks.build_flag_questions(15, difficulty, set()):
            assert tier[q["options"][q["correct_index"]]] in tiers


def test_only_picture_banks_carry_an_image():
    assert "flagcdn.com" in question_banks.build_flag_questions(1, "easy", set())[0]["image"]
    assert "mapsicon" in question_banks.build_shape_questions(1, "easy", set())[0]["image"]
    assert "image" not in question_banks.build_capital_questions(1, "easy", set())[0]


def test_shapes_skip_countries_without_an_outline():
    qs = question_banks.build_shape_questions(len(question_banks.COUNTRIES), "mixed", set())
    codes = {q["image"].split("/")[-2] for q in qs}
    assert len(codes) == len(question_banks.COUNTRIES) - 4
    assert not codes & {"fm", "mh", "ps", "tv"}


def _room(topic):
    return game_engine.Room(code="TEST1", mode="1v1", topic=topic, difficulty="easy",
                            num_questions=5, time_per_question=10, language="en")


def test_sudden_death_stays_in_the_chosen_bank(monkeypatch):
    async def no_ai(*a, **k):
        raise AssertionError("bank topic was sent to the AI generator")

    async def no_wait(self, room, seconds, allow_early=False):
        return "timeout"

    monkeypatch.setattr(game_engine.question_gen, "generate_questions", no_ai)
    monkeypatch.setattr(game_engine.Engine, "_wait", no_wait)
    room = _room("bank:flags")
    asyncio.run(game_engine.Engine()._resolve_winner(room))
    assert room.tiebreaker == "sudden_death"
    assert room.questions[-1]["category"] == "Flags"


def test_otdb_failure_falls_back_to_offline_questions(monkeypatch):
    async def boom(*a, **k):
        raise RuntimeError("otdb down")

    async def fallback(topic, difficulty, n, language, exclude_hashes=None):
        return [{"hash": str(i), "topic": topic} for i in range(n)]

    monkeypatch.setattr(game_engine.question_banks, "fetch_otdb_questions", boom)
    monkeypatch.setattr(game_engine.question_gen, "generate_questions", fallback)
    room = _room("otdb:11")
    asyncio.run(game_engine.Engine()._generate(room))
    assert room.questions_ready
    assert len(room.questions) == 5
    assert room.questions[0]["topic"] == "General knowledge"
