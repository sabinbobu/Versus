"""Two-player games: rules, and the engine around them (no server needed)."""
import asyncio
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import duel_games
import game_engine


def new_round(game_type, index=0):
    question = duel_games.build_rounds(game_type, 1, "en", set())[0]
    return duel_games.start_round(question, index)


# ---- prompts ----

@pytest.mark.parametrize("game_type", duel_games.DUEL_TYPES)
def test_build_rounds_prefers_unseen_then_repeats(game_type):
    seen = set()
    for _ in range(6):
        rounds = duel_games.build_rounds(game_type, 15, "en", seen)
        assert len(rounds) == 15
        assert len({r["hash"] for r in rounds}) == 15
        seen |= {r["hash"] for r in rounds}


def test_prompts_follow_the_language():
    en = {r["question"] for r in duel_games.build_rounds("knowme", 40, "en", set())}
    ro = {r["question"] for r in duel_games.build_rounds("knowme", 40, "ro", set())}
    assert len(en) == len(ro) == 40
    assert not en & ro


# ---- Know Me ----

def play_knowme(own, predicted):
    r = new_round("knowme")
    for side, choice in own.items():
        assert r.move(side, choice)
    assert r.advance()
    for side, choice in predicted.items():
        assert r.move(side, choice)
    assert not r.advance()
    return r


def test_knowme_one_right_prediction():
    r = play_knowme({"A": 0, "B": 1}, {"A": 1, "B": 3})
    assert r.scores() == {"A": 500, "B": 0}


def test_knowme_both_right_gets_the_bonus():
    r = play_knowme({"A": 0, "B": 1}, {"A": 1, "B": 0})
    assert r.scores() == {"A": 750, "B": 750}


def test_knowme_missing_answer_gives_the_other_player_the_points():
    r = play_knowme({"A": 2}, {"A": 0, "B": 0})
    assert r.scores() == {"A": 500, "B": 0}


def test_knowme_nobody_moves():
    assert play_knowme({}, {}).scores() == {"A": 0, "B": 0}


def test_knowme_step_waits_for_both():
    r = new_round("knowme")
    assert r.step == "own" and r.waiting == {"A", "B"}
    r.move("A", 0)
    assert r.waiting == {"B"}
    r.move("B", 0)
    assert r.waiting == set()


@pytest.mark.parametrize("junk", (-1, 4, True, "1", None, 1.0, [1], {"cell": 1}))
def test_knowme_rejects_junk(junk):
    r = new_round("knowme")
    assert not r.move("A", junk)
    assert r.waiting == {"A", "B"}


def test_knowme_rejects_a_second_answer():
    r = new_round("knowme")
    assert r.move("A", 0)
    assert not r.move("A", 1)
    assert r.private("A")["own"] == 0


def test_knowme_keeps_choices_private():
    r = new_round("knowme")
    before = r.public()
    r.move("A", 3)
    assert {**r.public(), "waiting": None} == {**before, "waiting": None}
    assert r.private("A")["own"] == 3
    assert 3 not in r.private("B").values()


# ---- engine ----

class Phone:
    """Stands in for a WebSocket and records everything it was sent."""
    def __init__(self):
        self.seen = []

    async def send_json(self, payload):
        self.seen.append(json.loads(json.dumps(payload)))


@pytest.fixture
def fast(monkeypatch):
    monkeypatch.setattr(game_engine, "PREVIEW_S", 0.1)
    monkeypatch.setattr(game_engine, "LEADERBOARD_S", 0.1)
    monkeypatch.setattr(game_engine, "SUDDEN_DEATH_S", 0.2)
    monkeypatch.setattr(duel_games, "REVEAL_S", 0.1)
    for cls in duel_games.ROUNDS.values():
        monkeypatch.setattr(cls, "SECONDS", {k: 0.4 for k in cls.SECONDS})


async def make_room(game_type, rounds=2, mode="1v1", extra=()):
    engine = game_engine.Engine()
    room = engine.create_room(mode=mode, game_type=game_type, topic="", difficulty="mixed",
                              num_questions=rounds, time_per_question=10, language="en")
    await room.gen_task
    tokens = {s: engine.join(room, s, f"P{s}")[0]["token"] for s in ("A", "B")}
    watchers = [engine.join(room, s, "Watcher")[0]["token"] for s in extra]
    screen = Phone()
    phones = {t: Phone() for t in [*tokens.values(), *watchers]}
    await engine.connect(room, screen, "host", None)
    for t, ws in phones.items():
        await engine.connect(room, ws, "player", t)
    return engine, room, tokens, watchers, screen, phones


@pytest.mark.parametrize("game_type", duel_games.DUEL_TYPES)
def test_game_reaches_the_podium_when_nobody_moves(fast, game_type):
    async def go():
        engine, room, *_ = await make_room(game_type)
        assert await engine.start(room)
        await asyncio.wait_for(room.task, 30)
        assert room.phase == "podium"
    asyncio.run(go())


def test_knowme_full_game(fast):
    async def go():
        engine, room, tokens, _, screen, phones = await make_room("knowme")
        await engine.start(room)

        async def play(side, own, predict):
            while room.phase != "podium":
                if room.duel and room.phase == "active":
                    await engine.submit_move(room, tokens[side], own if room.duel.step == "own" else predict)
                await asyncio.sleep(0.02)

        await asyncio.wait_for(asyncio.gather(play("A", 0, 1), play("B", 1, 2)), 30)
        assert room.side_total("A") == 1000  # two rounds at 500, no streak bonus
        assert room.side_total("B") == 0
        assert room.winner == "A"

        active = [m for m in screen.seen if m["phase"] == "active"]
        assert active and all("you" not in m for m in screen.seen)
        assert all("own" not in m["duel"] and "reveal" not in m["duel"] for m in active)
        revealed = [m for m in screen.seen if m["phase"] == "reveal"]
        assert revealed[0]["duel"]["reveal"]["own"] == {"A": 0, "B": 1}
        assert any(m.get("you", {}).get("own") == 0 for m in phones[tokens["A"]].seen)
        assert not any(m.get("you", {}).get("own") == 0 for m in phones[tokens["B"]].seen)
    asyncio.run(go())


def test_reconnecting_phone_gets_its_own_state_back(fast):
    async def go():
        engine, room, tokens, *_ = await make_room("knowme")
        room.duel = duel_games.start_round(room.questions[0], 0)
        room.status, room.phase, room.current_index, room.remaining_ms = "playing", "active", 0, 1000
        assert await engine.submit_move(room, tokens["A"], 2)
        fresh = Phone()
        await engine.connect(room, fresh, "player", tokens["A"])
        assert fresh.seen[0]["you"]["own"] == 2
        assert fresh.seen[0]["duel"]["waiting"] == ["B"]
        assert "own" not in room.serialize(tokens["B"])["you"] or room.serialize(tokens["B"])["you"]["own"] is None
    asyncio.run(go())


def test_watchers_see_no_secrets_and_do_not_dilute_the_score(fast):
    async def go():
        engine, room, tokens, watchers, *_ = await make_room("knowme", mode="team", extra=("A",))
        room.duel = duel_games.start_round(room.questions[0], 0)
        room.status, room.phase, room.current_index, room.remaining_ms = "playing", "active", 0, 1000
        assert "you" not in room.serialize(watchers[0])
        assert not await engine.submit_move(room, watchers[0], 1)
        for value in (0, 0):
            await engine.submit_move(room, tokens["A"], value)
            await engine.submit_move(room, tokens["B"], value)
            room.duel.advance()
        room.score_question(0)
        assert room.side_total("A") == room.side_total("B") == 750
    asyncio.run(go())


def test_moves_are_refused_while_paused_or_outside_a_round(fast):
    async def go():
        engine, room, tokens, *_ = await make_room("knowme")
        assert not await engine.submit_move(room, tokens["A"], 0)
        room.duel = duel_games.start_round(room.questions[0], 0)
        room.status, room.phase, room.current_index, room.remaining_ms = "playing", "active", 0, 1000
        room.paused = True
        assert not await engine.submit_move(room, tokens["A"], 0)
        assert not await engine.submit_move(room, "someone-else", 0)
    asyncio.run(go())


def test_rematch_and_new_game_clear_the_round(fast):
    async def go():
        engine, room, *_ = await make_room("knowme")
        room.duel = duel_games.start_round(room.questions[0], 0)
        await engine.rematch(room)
        assert room.duel is None
        await room.gen_task
        room.duel = duel_games.start_round(room.questions[0], 0)
        await engine.reconfigure(room, game_type="reaction", topic="", difficulty="mixed",
                                 num_questions=5, time_per_question=10, language="en")
        assert room.duel is None
        await room.gen_task
    asyncio.run(go())
