# Two-Player Games (Know Me, Dial, Minefield): Design

**Date:** 2026-12-13
**Status:** Awaiting approval

## Why

Five of the six current games are solo games played side by side: nothing one player does
changes the other's round. The aim is an evening game for two people in the same room where
the fun comes from reading each other.

**Setting (decided):** same room, one laptop or TV as the shared screen, one phone each.

**This fails if** either person spends long stretches waiting, or if the secrets show up on
the shared screen.

## The games

### 1. Know Me (versus)

Both players act at the same time, so nobody waits.

1. **You:** a prompt with 4 options. Each phone: "What's *your* answer?"
2. **Them:** same prompt. Each phone: "What did *they* pick?"
3. **Reveal:** the shared screen shows both answers and both predictions.

Scoring: 500 for a right prediction, plus 250 each when both are right. Speed doesn't count.
If a player never gives their own answer, the other gets the 500.

    You're free on Sunday morning. What happens?
    P1 picked  Sleep in      P2 predicted  Sleep in      +750
    P2 picked  Long walk     P1 predicted  Long walk     +750

### 2. Dial (together, not versus)

One player sees a hidden spot on a scale, says a clue out loud, and the other turns the dial.
The clue-giver alternates each round.

    Overrated  |--------------[ target ]-----|  Underrated
    Clue, spoken: "Pineapple pizza"

**Dial has to be cooperative.** With two players, if the guesser scores, the clue-giver wins by
giving a bad clue. If the clue-giver scores, the guesser wins by missing. Any split rewards
sabotage, so both share one score and play against their own best.

Distance from the target on a 0-100 scale: up to 4 gives 1000, up to 10 gives 600, up to 18
gives 300, otherwise 0. The end screen shows the shared total and the best so far for that
number of rounds, kept in the shared screen's browser.

### 3. Minefield (versus)

1. **Hide (30s):** each player puts 3 mines on the 4x4 board the *other* will cross. Any mine
   not placed in time is placed at random.
2. **Cross:** players alternate turns (12s each). On your turn, step on a cell or bank.
   - Safe: +100 to your pot.
   - Mine: you lose the pot and you're out for the round.
   - Bank, or run out of time: you keep the pot and you're done.
3. When one player is done, the other continues alone. The round ends when both are done.

The first turn alternates each round. With a flat +100, picking blindly stops being worth it
after about 4 safe steps, so going further means trusting your read of the other person.

The shared screen shows both boards, steps and pots. Mines appear only at the reveal.

## Goals

- All three playable start to finish with one shared screen and two phones.
- Prompts and scales in English and Romanian: 40 Know Me prompts and 40 Dial scales at launch.
- Secrets reach only the phone they belong to, not just hidden by the page.
- Rematch, New Game, pause, skip and reconnect work as they do today.

## Not included

- Playing apart, or without a shared screen.
- Team versions. Each side's first player plays; anyone else who joined watches.
- AI-written prompts, and a web editor for prompts.
- Changes to the existing six games.

## Approaches

| Approach | Trade-off |
|---|---|
| **A. Add steps and private data to the current engine (picked)** | Reuses the lobby, timers, pause, reconnect, leaderboard and podium. The engine gets one new concept. |
| B. A separate engine and pages for these games | Cleaner isolation, but duplicates rooms, reconnect and the podium. |
| C. Keep secrets on the phones and have phones report results | Least server work, but a refresh loses the secret and phones decide the score. |

## How it's built

**Private data.** `Room.serialize()` stays the public view. A new `you` field is added only for
the connection or poll carrying that player's token. This changes `send_state`, `broadcast` and
`GET /rooms/{code}/state`. The shared screen has no token, so it never receives `you`.

**Steps.** A round stays in the existing `active` phase and gains a public `step`: its name, who
it is waiting on, and its own timer. A step ends when everyone it waits on has moved, or on
timeout. Game rules live in a new `backend/duel_games.py` with no networking, so they can be
tested without a server.

**Moves.** One new message and endpoint, `move` / `POST /rooms/{code}/move`, taking
`{token, value}`. The server rejects a move that is out of turn, repeated, or not valid for the
current step. Dial positions are broadcast at most 5 times a second.

**Screens.** One file per game in `frontend/src/components/duel/`, each with a shared-screen view
and a phone view. The game list and per-game settings are currently copied in `Setup.jsx` and
`GameSettingsForm.jsx`; they move to one shared file, because every new game would otherwise be
added twice.

**Setup.** The three games sit first, under "For two". They hide Mode and Difficulty and show
Language. Rounds: Know Me 5/10/15, Dial 5/10, Minefield 3/5. The server accepts 3 for Minefield.

**Endings.** Know Me and Minefield use the current podium; a tie goes to the existing reaction
sudden death. Dial skips the winner and tiebreak and shows the shared result.

**Reveal time.** 8 seconds for these games instead of 5, because there is more to read and
argue about.

## Testing

- Unit tests for each game's rules: scoring edges, timeouts, turn order, random mine placement.
- A test that no public payload contains an unrevealed answer, target or mine, at every step.
- Reconnect mid-step returns the same `you`.
- A full game of each, played in a browser with one shared screen and two phone-sized windows.

## Delivery

One pull request per game, each finished before the next:

1. Private data, steps, and Know Me
2. Dial, with the cooperative ending
3. Minefield

## Calls made here that are easy to change

- Both players answer and predict in the same Know Me round, instead of swapping roles.
- Dial clues are spoken, not typed.
- All point values and timers above.
