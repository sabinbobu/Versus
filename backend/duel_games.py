"""Rules for the two-player games, keyed by side ("A"/"B"). No networking here.

A round is a list of steps. The engine runs each step until nobody is in
`waiting` or its time is up, then calls advance(). Anything returned by
public() is shown on the shared screen; private(side) only reaches that
side's phone.
"""
import hashlib
import json
import random
from pathlib import Path

REVEAL_S = 8

_PROMPTS = json.loads((Path(__file__).parent / "data" / "duel_prompts.json").read_text("utf-8"))


def _is_int(value, low, high):
    # bool is an int in Python, and phones send JSON we don't control
    return type(value) is int and low <= value <= high


def _other(side):
    return "B" if side == "A" else "A"


class KnowMe:
    """Both answer about themselves, then both predict the other."""
    LABEL = "Know Me"
    COUNTS = (5, 10, 15)
    SECONDS = {"own": 20, "predict": 20}

    @staticmethod
    def question(prompt, language):
        text, *options = prompt[language]
        return {"question": text, "options": options}

    def __init__(self, question, index):
        self.step = "own"
        self.waiting = {"A", "B"}
        self.own = {"A": None, "B": None}
        self.predict = {"A": None, "B": None}

    @property
    def step_s(self):
        return self.SECONDS[self.step]

    def move(self, side, value):
        if side not in self.waiting or not _is_int(value, 0, 3):
            return False
        getattr(self, self.step)[side] = value
        self.waiting.discard(side)
        return True

    def advance(self):
        if self.step == "predict":
            return False
        self.step = "predict"
        self.waiting = {"A", "B"}
        return True

    def public(self):
        return {}

    def private(self, side):
        return {"own": self.own[side], "predict": self.predict[side]}

    def reveal(self):
        return {"own": self.own, "predict": self.predict}

    def scores(self):
        def right(side):
            if self.predict[side] is None:
                return False
            theirs = self.own[_other(side)]
            return theirs is None or theirs == self.predict[side]

        a, b = right("A"), right("B")
        bonus = 250 if a and b else 0
        return {"A": 500 + bonus if a else 0, "B": 500 + bonus if b else 0}


class Dial:
    """One sees a hidden spot on a scale and says a clue aloud, the other finds
    it. Both get the same points: with two players, rewarding either one alone
    would reward the other for sabotage."""
    LABEL = "Dial"
    COUNTS = (5, 10)
    SECONDS = {"clue": 45, "guess": 30}
    POINTS = ((4, 1000), (10, 600), (18, 300))  # (max distance, points)

    @staticmethod
    def question(prompt, language):
        left, right = prompt[language]
        return {"question": f"{left} ↔ {right}", "options": [left, right],
                "target": random.randint(5, 95)}

    def __init__(self, question, index):
        self.target = question["target"]
        self.giver = "AB"[index % 2]
        self.pos = None
        self.step = "clue"
        self.waiting = {self.giver}

    @property
    def step_s(self):
        return self.SECONDS[self.step]

    def move(self, side, value):
        if side not in self.waiting or not isinstance(value, dict):
            return False
        if self.step == "clue":
            if value.get("said") is not True:
                return False
            self.waiting.clear()
            return True
        pos = value.get("lock", value.get("pos"))
        if not _is_int(pos, 0, 100):
            return False
        self.pos = pos
        if "lock" in value:
            self.waiting.clear()
        return True

    def advance(self):
        if self.step == "guess":
            return False
        self.step = "guess"
        self.waiting = {_other(self.giver)}
        return True

    def public(self):
        return {"giver": self.giver, "pos": self.pos}

    def private(self, side):
        return {"target": self.target if side == self.giver else None}

    def reveal(self):
        return {"target": self.target, "pos": self.pos}

    def scores(self):
        points = 0
        if self.pos is not None:
            distance = abs(self.pos - self.target)
            points = next((p for limit, p in self.POINTS if distance <= limit), 0)
        return {"A": points, "B": points}


class Mines:
    """Each lays mines on the board the other crosses, then they take turns:
    step for points or bank. Hitting a mine loses the round's points."""
    LABEL = "Minefield"
    COUNTS = (3, 5)
    SECONDS = {"hide": 30, "cross": 12}
    CELLS = 16
    MINES = 3
    STEP_POINTS = 100

    @staticmethod
    def question(prompt, language):
        return {"question": "", "options": []}

    def __init__(self, question, index):
        self.step = "hide"
        self.waiting = {"A", "B"}
        self.turn = "AB"[index % 2]
        self.mines = {"A": [], "B": []}  # keyed by who laid them
        self.steps = {"A": [], "B": []}  # safe cells, keyed by who crossed
        self.boom = {"A": None, "B": None}
        self.done = set()

    @property
    def step_s(self):
        return self.SECONDS[self.step]

    def move(self, side, value):
        if side not in self.waiting or not isinstance(value, dict):
            return False
        return self._hide(side, value) if self.step == "hide" else self._cross(side, value)

    def _hide(self, side, value):
        mines = value.get("mines")
        if (not isinstance(mines, list) or len(mines) > self.MINES
                or not all(_is_int(m, 0, self.CELLS - 1) for m in mines)
                or len(set(mines)) != len(mines)):
            return False
        self.mines[side] = mines
        if value.get("done") is True:
            self.waiting.discard(side)
        return True

    def _cross(self, side, value):
        if value.get("bank") is True:
            self.done.add(side)
        else:
            cell = value.get("cell")
            if not _is_int(cell, 0, self.CELLS - 1) or cell in self.steps[side]:
                return False
            if cell in self.mines[_other(side)]:
                self.boom[side] = cell
                self.done.add(side)
            else:
                self.steps[side].append(cell)
                if len(self.steps[side]) == self.CELLS - self.MINES:
                    self.done.add(side)
        self.waiting.discard(side)
        return True

    def advance(self):
        if self.step == "hide":
            for mines in self.mines.values():
                free = [c for c in range(self.CELLS) if c not in mines]
                mines += random.sample(free, self.MINES - len(mines))
            self.step = "cross"
        else:
            self.done |= self.waiting  # out of time banks what they have
            if len(self.done) == 2:
                return False
            if _other(self.turn) not in self.done:
                self.turn = _other(self.turn)
        self.waiting = {self.turn}
        return True

    def public(self):
        return {"turn": self.turn, "steps": self.steps, "boom": self.boom,
                "done": sorted(self.done), "pots": self.scores()}

    def private(self, side):
        return {"mines": self.mines[side]}

    def reveal(self):
        return {"mines": self.mines}

    def scores(self):
        return {s: 0 if self.boom[s] is not None else len(self.steps[s]) * self.STEP_POINTS
                for s in "AB"}


ROUNDS = {"knowme": KnowMe, "dial": Dial, "mines": Mines}
DUEL_TYPES = tuple(ROUNDS)
TOGETHER_TYPES = ("dial",)  # one shared score, no winner


def round_count(game_type, n):
    counts = ROUNDS[game_type].COUNTS if game_type in ROUNDS else (5, 10, 15)
    return n if n in counts else 10 if 10 in counts else counts[0]


def build_rounds(game_type, n, language, exclude_hashes):
    """n rounds, unseen prompts first. Repeats beat an empty game."""
    # Minefield has no prompts: the players write each round themselves
    prompts = _PROMPTS.get(game_type) or [{"en": [f"{game_type} {i}"]} for i in range(n)]
    hashes = {id(p): hashlib.sha256(p["en"][0].encode()).hexdigest()[:16] for p in prompts}
    pool = random.sample(prompts, len(prompts))
    pool.sort(key=lambda p: hashes[id(p)] in exclude_hashes)
    return [{
        "type": game_type,
        "category": ROUNDS[game_type].LABEL,
        "difficulty": "-",
        "correct_index": -1,
        "explanation": "",
        "hash": hashes[id(p)],
        **ROUNDS[game_type].question(p, language),
    } for p in pool[:n]]


def start_round(question, index):
    return ROUNDS[question["type"]](question, index)
