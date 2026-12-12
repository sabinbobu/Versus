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


# ---- Dial ----

def dial_guess(distance):
    r = new_round("dial")
    target = r.private("A")["target"]
    assert r.move("A", {"said": True}) and r.advance()
    pos = target + distance if target + distance <= 100 else target - distance
    assert r.move("B", {"lock": pos})
    assert not r.advance()
    return r.scores()


@pytest.mark.parametrize("distance,points", ((0, 1000), (4, 1000), (5, 600), (10, 600), (11, 300), (18, 300), (19, 0)))
def test_dial_points_by_distance_are_shared(distance, points):
    assert dial_guess(distance) == {"A": points, "B": points}


def test_dial_clue_giver_alternates():
    assert [new_round("dial", i).public()["giver"] for i in range(4)] == ["A", "B", "A", "B"]


def test_dial_target_only_reaches_the_clue_giver():
    r = new_round("dial")
    assert 5 <= r.private("A")["target"] <= 95
    for _ in range(2):
        assert "target" not in r.public()
        assert r.private("B") == {"target": None}
        r.advance()


def test_dial_steps_wait_for_one_player():
    r = new_round("dial")
    assert r.waiting == {"A"}
    assert not r.move("B", {"said": True})
    assert not r.move("A", {"lock": 50})
    r.move("A", {"said": True})
    r.advance()
    assert r.waiting == {"B"}
    assert not r.move("A", {"pos": 50})


def test_dial_live_position_then_lock():
    r = new_round("dial")
    r.advance()
    assert r.move("B", {"pos": 30}) and r.waiting == {"B"}
    assert r.public()["pos"] == 30
    assert r.move("B", {"lock": 40})
    assert not r.move("B", {"pos": 90})
    assert r.reveal()["pos"] == 40


def test_dial_timeout_uses_the_last_position_but_untouched_scores_nothing():
    moved = new_round("dial")
    moved.advance()
    moved.move("B", {"pos": moved.private("A")["target"]})
    moved.advance()
    assert moved.scores() == {"A": 1000, "B": 1000}
    for _ in range(50):
        idle = new_round("dial")
        idle.advance()
        idle.advance()
        assert idle.scores() == {"A": 0, "B": 0}
        assert idle.reveal()["pos"] is None


@pytest.mark.parametrize("junk", ({"pos": -1}, {"pos": 101}, {"lock": "5"}, {"lock": True}, {}, 50, None, [50]))
def test_dial_rejects_junk(junk):
    r = new_round("dial")
    r.advance()
    assert not r.move("B", junk)


# ---- Minefield ----

def minefield(index=0, a=(0, 1, 2), b=(0, 1, 2)):
    """A round past the hide step. `a` are the mines A laid for B to cross."""
    r = new_round("mines", index)
    assert r.move("A", {"mines": list(a), "done": True})
    assert r.move("B", {"mines": list(b), "done": True})
    assert not r.waiting and r.advance()
    return r


def test_mines_left_out_are_placed_at_random():
    r = new_round("mines")
    assert r.move("A", {"mines": [7]}) and r.waiting == {"A", "B"}
    r.advance()
    for side in "AB":
        mines = r.private(side)["mines"]
        assert len(set(mines)) == 3 and all(0 <= m <= 15 for m in mines)
    assert 7 in r.private("A")["mines"]


@pytest.mark.parametrize("junk", (
    {"mines": [1, 1]}, {"mines": [0, 1, 2, 3]}, {"mines": [16]}, {"mines": [-1]}, {"mines": [True]},
    {"mines": "012"}, {"mines": [[1]]}, {"mines": None}, {"cell": 3}, {"bank": True}, {}, None, [1, 2, 3]))
def test_mines_rejects_junk_while_hiding(junk):
    r = new_round("mines")
    assert not r.move("A", junk)
    assert r.private("A")["mines"] == []


def test_mines_cannot_move_after_locking():
    r = new_round("mines")
    r.move("A", {"mines": [1, 2, 3], "done": True})
    assert not r.move("A", {"mines": [4, 5, 6]})
    assert r.private("A")["mines"] == [1, 2, 3]


def test_mines_first_turn_alternates_by_round():
    assert [minefield(i).public()["turn"] for i in range(3)] == ["A", "B", "A"]


def test_mines_safe_steps_add_up_and_turns_alternate():
    r = minefield()
    assert r.waiting == {"A"}
    assert not r.move("B", {"cell": 5})
    assert r.move("A", {"cell": 5}) and not r.waiting
    assert r.advance() and r.waiting == {"B"}
    assert r.move("B", {"cell": 6}) and r.advance()
    assert not r.move("A", {"cell": 5})  # already stepped on
    assert r.move("A", {"cell": 6}) and r.advance()
    assert r.scores() == {"A": 200, "B": 100}


def test_mines_hit_empties_the_pot_and_the_other_continues_alone():
    r = minefield()
    for cell in (5, 5, 0):
        assert r.move(r.public()["turn"], {"cell": cell}) and r.advance()
    assert r.public()["boom"] == {"A": 0, "B": None}
    assert r.scores() == {"A": 0, "B": 100}
    for cell in (6, 7):
        assert r.waiting == {"B"}
        assert r.move("B", {"cell": cell}) and r.advance()
    assert r.move("B", {"bank": True}) and not r.advance()
    assert r.scores() == {"A": 0, "B": 300}


def test_mines_each_player_crosses_the_board_the_other_laid():
    r = minefield(a=(0, 1, 2), b=(13, 14, 15))
    assert r.move("A", {"cell": 0}) and r.advance()  # A's own mine, harmless to A
    assert r.move("B", {"cell": 0}) and r.advance()
    assert r.public()["boom"] == {"A": None, "B": 0}


def test_mines_timeout_keeps_the_pot():
    r = minefield()
    r.move("A", {"cell": 5})
    r.advance()
    r.advance()  # B never moves
    assert r.waiting == {"A"}
    assert not r.advance()  # neither does A
    assert r.scores() == {"A": 100, "B": 0}
    assert r.public()["done"] == ["A", "B"]


def test_mines_clearing_the_board_banks_by_itself():
    r = minefield()
    r.move("A", {"cell": 3})
    r.advance()
    r.move("B", {"bank": True})
    for cell in range(4, 16):
        assert r.advance() and r.waiting == {"A"}
        assert r.move("A", {"cell": cell})
    assert not r.advance()
    assert r.scores()["A"] == 1300


@pytest.mark.parametrize("junk", ({"cell": 16}, {"cell": -1}, {"cell": "5"}, {"cell": True}, {"bank": False},
                                  {"bank": 1}, {"mines": [1]}, {}, 5, None))
def test_mines_rejects_junk_while_crossing(junk):
    r = minefield()
    assert not r.move("A", junk)
    assert r.waiting == {"A"}


def test_mines_stay_with_the_player_who_laid_them_until_the_reveal():
    r = new_round("mines")
    r.move("A", {"mines": [3, 4, 5], "done": True})
    assert "mines" not in r.public()
    assert r.private("B") == {"mines": []}
    r.move("B", {"mines": [6, 7, 8], "done": True})
    r.advance()
    assert "mines" not in r.public()
    assert r.private("A") == {"mines": [3, 4, 5]} and r.private("B") == {"mines": [6, 7, 8]}
    assert r.reveal() == {"mines": {"A": [3, 4, 5], "B": [6, 7, 8]}}


def test_round_count():
    assert duel_games.round_count("mines", 3) == 3
    assert duel_games.round_count("mines", 5) == 5
    assert duel_games.round_count("mines", 15) == 3
    assert duel_games.round_count("dial", 5) == 5
    assert duel_games.round_count("dial", 15) == 10
    assert duel_games.round_count("quiz", 15) == 15
    assert duel_games.round_count("quiz", 3) == 10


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


def test_dial_ends_together_without_sudden_death_or_leaderboards(fast):
    async def go():
        engine, room, tokens, _, screen, _ = await make_room("dial")
        await engine.start(room)
        await asyncio.wait_for(room.task, 30)
        phases = {m["phase"] for m in screen.seen}
        assert "podium" in phases and not phases & {"sudden_death", "leaderboard"}
        assert room.winner == "together"
        assert screen.seen[-1]["podium"]["together"] == {"score": 0, "max": 2000, "rounds": 2}
        assert all("target" not in json.dumps(m) for m in screen.seen if m["phase"] == "active")
    asyncio.run(go())


def test_live_positions_are_broadcast_at_most_five_times_a_second(fast):
    async def go():
        engine, room, tokens, _, screen, _ = await make_room("dial")
        room.duel = duel_games.start_round(room.questions[0], 0)
        room.duel.advance()
        room.status, room.phase, room.current_index, room.remaining_ms = "playing", "active", 0, 9000
        before = len(screen.seen)
        for pos in range(30):
            assert await engine.submit_move(room, tokens["B"], {"pos": pos})
        assert len(screen.seen) - before <= 1
        assert await engine.submit_move(room, tokens["B"], {"lock": 77})
        assert screen.seen[-1]["duel"]["pos"] == 77
    asyncio.run(go())


def test_minefield_full_game_never_shows_a_mine_early(fast):
    async def go():
        engine, room, tokens, _, screen, phones = await make_room("mines", rounds=3)
        await engine.start(room)

        async def play(side, mines, cells):
            while room.phase != "podium":
                if room.duel and room.phase == "active":
                    if room.duel.step == "hide":
                        move = {"mines": mines, "done": True}
                    else:
                        left = [c for c in cells if c not in room.duel.steps[side]]
                        move = {"cell": left[0]} if left else {"bank": True}
                    await engine.submit_move(room, tokens[side], move)
                await asyncio.sleep(0.02)

        # A takes two safe steps and banks, B walks onto A's mine
        await asyncio.wait_for(asyncio.gather(play("A", [0, 1, 2], [5, 6]), play("B", [13, 14, 15], [5, 0])), 60)
        assert (room.side_total("A"), room.side_total("B"), room.winner) == (600, 0, "A")

        active = [m for m in screen.seen if m["phase"] == "active"]
        assert active and all('"mines":' not in json.dumps(m["duel"]) and "you" not in m for m in active)
        for side, own in (("A", [0, 1, 2]), ("B", [13, 14, 15])):
            for m in phones[tokens[side]].seen:
                if m["phase"] == "active":
                    assert m["you"]["mines"] in ([], own)
                    assert '"mines":' not in json.dumps(m["duel"])
    asyncio.run(go())
