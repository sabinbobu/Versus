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
    SECONDS = {"own": 20, "predict": 20}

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


ROUNDS = {"knowme": KnowMe}
DUEL_TYPES = tuple(ROUNDS)


def _knowme_question(prompt, language):
    text, *options = prompt[language]
    return {"question": text, "options": options}


def build_rounds(game_type, n, language, exclude_hashes):
    """n rounds, unseen prompts first. Repeats beat an empty game."""
    prompts = _PROMPTS[game_type]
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
        **_knowme_question(p, language),
    } for p in pool[:n]]


def start_round(question, index):
    return ROUNDS[question["type"]](question, index)
