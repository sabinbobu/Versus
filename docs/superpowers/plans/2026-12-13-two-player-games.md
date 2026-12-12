# Two-Player Games Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add Know Me, Dial and Minefield for two players in one room with a shared screen.

**Architecture:** Game rules are plain classes in `duel_games.py` keyed by side ("A"/"B"), with no networking. The engine runs one step at a time inside the existing `active` phase. Each connection gets the public state plus a `you` field for its own token only.

**Tech Stack:** FastAPI, React (CRA), Tailwind. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-13-two-player-games-design.md`

## Global Constraints

- Secrets never appear in `Room.serialize()` without a token, at any step before the reveal.
- The existing six games behave exactly as before.
- No streak bonus in the new games. Reveal lasts 8 seconds.
- Prompts and scales in English and Romanian, 40 each, with no gendered wording.
- Each side's first player plays; others watch (no `you`).

## Review Focus

- A phone refreshes mid-step: it gets the same secret and the same "already locked" state back.
- Junk moves (wrong type, out of range, out of turn, repeated): rejected, state unchanged.
- A third person joins, or a team room switches to one of these games: they watch, and don't dilute the side's score.
- Rematch or New Game mid-round: no leftover round state from the old game.
- Nobody moves at all: every step times out and the game still reaches the podium.

---

### Task 1: Engine support and Know Me rules

**Files:** Create `backend/duel_games.py`, `backend/data/duel_prompts.json`, `backend/tests/test_duel_games.py`. Modify `backend/game_engine.py`, `backend/server.py`.

**Interfaces (produced):**
- `DUEL_TYPES: tuple[str, ...]`, `REVEAL_S = 8`
- `build_rounds(game_type, n, language, exclude_hashes) -> list[dict]`
- `start_round(question: dict, index: int) -> round`
- Every round object: `step: str`, `step_s: int`, `waiting: set[str]`, `move(side, value) -> bool`,
  `advance() -> bool` (applies timeouts, False when the round is over), `public() -> dict`,
  `private(side) -> dict`, `reveal() -> dict`, `scores() -> dict[str, int]`
- `Room.duel`, `Room.actor_side(token) -> str | None`, `Room.serialize(token=None)`
- `Engine.submit_move(room, token, value) -> bool`; `move` over WebSocket and `POST /rooms/{code}/move`

- [ ] Tests for Know Me: one right = 500; both right = 750 each; partner never answered = 500; move rejected when repeated, out of range, or a bool; predictions don't show in `public()`
- [ ] Tests for the engine: full game with fake phones reaches the podium; nobody moves still reaches the podium; no broadcast to a tokenless connection contains `you`; watchers get no `you` and don't change the side total; rematch clears `duel`
- [ ] Run, see them fail, implement, run `pytest tests/test_duel_games.py` until green, commit

### Task 2: Know Me screens

**Files:** Create `frontend/src/lib/gameTypes.js`, `frontend/src/components/duel/KnowMe.jsx`, `frontend/src/components/duel/index.js`. Modify `Setup.jsx`, `GameSettingsForm.jsx`, `HostRoom.jsx`, `PlayerRoom.jsx`, `useRoomState.js`.

**Interfaces (produced):**
- `gameTypes.js`: `GAME_GROUPS`, `gameType(id) -> {id, label, desc, Icon, caps, rounds}`
- `duel/index.js`: `DUEL_VIEWS[type] = { Host, Reveal, Player, result(state, myId) }`
- `useRoomState` returns `sendMove(value)`

- [ ] Build the screens; production build compiles
- [ ] Play a full game in a browser with one shared screen and two phones, including a phone refresh mid-step
- [ ] Full backend suite, commit, PR, merge

### Task 3: Dial

**Files:** `duel_games.py`, `duel_prompts.json`, `game_engine.py` (shared ending, no leaderboard between rounds), tests, `duel/Dial.jsx`, `HostRoom.jsx` and `PlayerRoom.jsx` (shared ending).

- [ ] Tests: distance 4/10/18/19 gives 1000/600/300/0; clue-giver alternates; target only in the giver's `private()`; locked position wins over later moves; no guess at all gives 0; winner is `together` with no sudden death; live positions broadcast at most every 200 ms
- [ ] Implement, play a full game in a browser, PR, merge

### Task 4: Minefield

**Files:** `duel_games.py`, `game_engine.py`, `server.py` (3 or 5 rounds), tests, `duel/Mines.jsx`.

- [ ] Tests: unplaced mines filled at random to exactly 3; safe step +100; mine empties the pot and ends that player's run; bank and timeout keep it; the other player continues alone; first turn alternates by round; clearing all 13 safe cells banks automatically; mines absent from `public()` and from the crossing player's `private()`
- [ ] Implement, play a full game in a browser, PR, merge
