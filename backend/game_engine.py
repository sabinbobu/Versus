"""Server-authoritative game engine for Versus."""
import asyncio
import time
import uuid
import random
import string
import logging
from statistics import mean

import question_gen
import question_banks
import duel_games

logger = logging.getLogger("versus.engine")

PREVIEW_S = 3
REVEAL_S = 5
LEADERBOARD_S = 4
SUDDEN_DEATH_S = 15
LIVE_MOVE_MS = 200
REACT_WINDOW_MS = 2000  # scoring window for reaction taps (from light-on)

SIDE_COLORS = {"A": "#06B6D4", "B": "#EC4899"}


def now_ms() -> int:
    return int(time.time() * 1000)


def gen_code() -> str:
    return "".join(random.choices("ABCDEFGHJKLMNPQRSTUVWXYZ23456789", k=5))


class Room:
    def __init__(self, code, mode, topic, difficulty, num_questions,
                 time_per_question, language, game_type="quiz"):
        self.code = code
        self.mode = mode  # "1v1" | "team"
        self.game_type = game_type  # "quiz" | "reaction" | "memory" | "tap" | "sequence" | "grid" | duel_games.DUEL_TYPES
        self.topic = topic
        self.difficulty = difficulty
        self.num_questions = num_questions
        self.time_per_question = time_per_question
        self.language = language

        self.status = "lobby"          # lobby | playing | finished
        self.phase = "lobby"           # lobby|preview|active|reveal|leaderboard|sudden_death|podium
        self.questions = []
        self.questions_ready = False
        self.generating = True

        # reaction-mode transient state
        self.reaction_live = False
        self.reaction_lit_at = 0
        self.decoy_live = False
        self.decoy_index = -1
        self.phase_total_ms = 0

        # tap-mode transient state, and cross-type live progress (memory/sequence/grid)
        self.tap_counts = {}    # qi -> {token: int}
        self.progress = {}      # qi -> {token: int}

        self.live_sent_at = 0   # last broadcast of a move that didn't end a step
        self.duel = None        # current round of a two-player game (duel_games)

        # sides -> {name, players: {token: player}}
        self.sides = {
            "A": {"name": None, "players": {}},
            "B": {"name": None, "players": {}},
        }
        self.master_token = None  # first player to join the room; can start from phone

        self.current_index = -1
        self.phase_ends_at = 0
        self.remaining_ms = 0
        self.paused = False
        self.active_start_ms = 0
        self.empty_side = None
        self.auto_paused = False
        self.winner = None
        self.tiebreaker = None
        self.sudden_death_winner = None

        self.answers = {}       # qi -> {token: {choice,time_ms,correct,points}}
        self.q_points = {}      # qi -> {token: points}
        self.scored_indices = set()
        self.streaks = {}
        self.best_streak = {}
        self.resp_time = {}     # token -> total ms (answered)
        self.answered_count = {}
        self.served_hashes = set()

        self.connections = {}   # ws -> {role, token}
        self.task = None
        self.skip_flag = False
        self.created_at = now_ms()
        self.new_room_code = None
        self.new_room_tokens = {}

    # ---- player helpers ----
    def all_players(self):
        out = {}
        for s in ("A", "B"):
            out.update(self.sides[s]["players"])
        return out

    def side_of(self, token):
        for s in ("A", "B"):
            if token in self.sides[s]["players"]:
                return s
        return None

    def actor_side(self, token):
        """Side this player acts for in a two-player game: the first to join
        each side plays, anyone else watches."""
        for s in ("A", "B"):
            if next(iter(self.sides[s]["players"]), None) == token:
                return s
        return None

    def connected_players(self):
        return {t: p for t, p in self.all_players().items() if p["connected"]}

    def unique_name(self, side, base):
        base = base.strip()[:15] or "Player"
        existing = {p["name"].lower() for p in self.all_players().values()}
        if base.lower() not in existing:
            return base
        i = 2
        while f"{base} {i}".lower() in existing:
            i += 1
        return f"{base} {i}"

    # ---- scoring ----
    def player_total(self, token):
        return sum(self.q_points.get(qi, {}).get(token, 0) for qi in self.scored_indices)

    def side_members(self, side):
        return list(self.sides[side]["players"].keys())

    def side_total(self, side):
        members = self.side_members(side)
        if not members:
            return 0
        # Averaging would let watchers drag a two-player side's score down
        if self.mode == "team" and self.game_type not in duel_games.DUEL_TYPES:
            total = 0
            for qi in self.scored_indices:
                pts = [self.q_points.get(qi, {}).get(t, 0) for t in members]
                if pts:
                    total += round(mean(pts))
            if self.sudden_death_winner == side:
                total += 1
            return total
        return sum(self.player_total(t) for t in members)

    def side_resp_time(self, side):
        return sum(self.resp_time.get(t, 0) for t in self.side_members(side))

    def score_question(self, qi):
        q = self.questions[qi]
        gt = q.get("type", "quiz")
        T = self.time_per_question
        ans = self.answers.setdefault(qi, {})
        self.q_points.setdefault(qi, {})
        duel_scores = self.duel.scores() if gt in duel_games.DUEL_TYPES else {}

        tap_side_totals = None
        if gt == "tap":
            counts = self.tap_counts.get(qi, {})
            tap_side_totals = {
                s: sum(counts.get(t, 0) for t in self.side_members(s))
                for s in ("A", "B")
            }

        for token in self.all_players().keys():
            a = ans.get(token)
            correct = False
            base = 0
            resp = 0
            if a:
                resp = a.get("time_ms", 0)
            if gt == "reaction":
                if a and not a.get("false_start") and a["choice"] == q["correct_index"]:
                    correct = True
                    rt = a.get("react_ms", a.get("time_ms", REACT_WINDOW_MS))
                    frac = max(0.0, 1 - min(rt, REACT_WINDOW_MS) / REACT_WINDOW_MS)
                    base = 500 + round(500 * frac)
            elif gt == "memory":
                if a and a.get("done"):
                    correct = True
                    Td = q.get("duration_ms", T * 1000) / 1000.0
                    t = min(max(a["time_ms"] / 1000.0, 0.0), Td)
                    base = 500 + round(500 * (1 - t / Td))
                    base = max(0, base - a.get("mistakes", 0) * 25)
            elif gt == "sequence":
                if a:
                    reached = max(0, int(a.get("reached", 0)))
                    correct = reached >= 1
                    base = min(1000, reached * 100)
            elif gt == "grid":
                if not a:
                    streamed = self.progress.get(qi, {}).get(token)
                    if streamed:
                        a = {"choice": -1, "done": True, "hits": streamed, "bombs": 0, "time_ms": 0}
                        ans[token] = a
                if a:
                    hits = max(0, int(a.get("hits", 0)))
                    bombs = max(0, int(a.get("bombs", 0)))
                    base = max(0, min(1000, hits * 80 - bombs * 120))
                    correct = base > 0
            elif gt == "tap":
                my_taps = self.tap_counts.get(qi, {}).get(token, 0)
                side = self.side_of(token)
                other = "B" if side == "A" else "A"
                won_side = tap_side_totals[side] > tap_side_totals.get(other, 0)
                best_player_taps = max([self.tap_counts.get(qi, {}).get(t, 0)
                                         for t in self.all_players().keys()] or [0])
                base = round(500 * my_taps / max(1, best_player_taps))
                if won_side:
                    base += 300
                correct = won_side
                a = {"choice": -1, "taps": my_taps, "time_ms": 0}
                ans[token] = a
            elif gt in duel_games.DUEL_TYPES:
                side = self.actor_side(token)
                if side:
                    base = duel_scores[side]
                    correct = base > 0
                    a = ans[token] = {"choice": -1, "time_ms": 0}
            else:  # quiz
                if a and a["choice"] == q["correct_index"]:
                    correct = True
                    t = min(max(a["time_ms"] / 1000.0, 0.0), T)
                    base = 500 + round(500 * (1 - t / T))
            if correct and gt == "quiz" and qi == len(self.questions) - 1:
                base *= 2
            if correct:
                self.streaks[token] = self.streaks.get(token, 0) + 1
                s = self.streaks[token]
                bonus = min(300, (s - 2) * 100) if s >= 3 and gt not in duel_games.DUEL_TYPES else 0
                pts = base + bonus
            else:
                self.streaks[token] = 0
                pts = 0
            if a:
                a["correct"] = correct
                a["points"] = pts
                self.resp_time[token] = self.resp_time.get(token, 0) + resp
            self.q_points[qi][token] = pts
            self.best_streak[token] = max(self.best_streak.get(token, 0),
                                          self.streaks.get(token, 0))
        self.scored_indices.add(qi)
        self.served_hashes.add(q["hash"])

    # ---- serialization ----
    def _side_payload(self, s):
        players = []
        for token, p in self.sides[s]["players"].items():
            players.append({
                "id": p["id"],
                "name": p["name"],
                "connected": p["connected"],
                "is_captain": p["is_captain"],
                "is_master": p.get("is_master", False),
                "total": self.player_total(token),
                "streak": self.streaks.get(token, 0),
            })
        players.sort(key=lambda x: -x["total"])
        return {
            "name": self.sides[s]["name"],
            "color": SIDE_COLORS[s],
            "players": players,
            "total": self.side_total(s),
        }

    def _duel_payload(self, revealed):
        actors = {s: next(iter(self.sides[s]["players"].values())) for s in ("A", "B")}
        data = {
            "step": self.duel.step,
            "waiting": sorted(self.duel.waiting),
            "players": {s: {"id": p["id"], "name": p["name"]} for s, p in actors.items()},
            **self.duel.public(),
        }
        if revealed:
            data["reveal"] = self.duel.reveal()
        return data

    def serialize(self, token=None):
        """Room state for the shared screen. With a player's token, adds the
        `you` field holding what only that player may see."""
        reveal_phase = self.phase in ("reveal", "leaderboard", "podium")
        show_q = self.phase in ("active", "reveal", "leaderboard", "sudden_death")
        data = {
            "code": self.code,
            "mode": self.mode,
            "game_type": self.game_type,
            "topic": self.topic,
            "difficulty": self.difficulty,
            "language": self.language,
            "status": self.status,
            "phase": self.phase,
            "questions_ready": self.questions_ready,
            "generating": self.generating,
            "num_questions": self.num_questions,
            "total_questions": len(self.questions),
            "time_per_question": self.time_per_question,
            "current_index": self.current_index,
            "phase_ends_at": self.phase_ends_at,
            "phase_total_ms": self.phase_total_ms,
            "remaining_ms": self.remaining_ms,
            "paused": self.paused,
            "empty_side": self.empty_side,
            "can_start": (len(self.sides["A"]["players"]) >= 1
                          and len(self.sides["B"]["players"]) >= 1
                          and self.questions_ready),
            "sides": {s: self._side_payload(s) for s in ("A", "B")},
        }

        qi = self.current_index
        if 0 <= qi < len(self.questions) and self.phase != "lobby":
            q = self.questions[qi]
            qtype = q.get("type", "quiz")
            qobj = {
                "number": qi + 1,
                "category": q["category"],
                "difficulty": q["difficulty"],
                "type": qtype,
            }
            if qtype == "reaction":
                qobj["question"] = q["question"]
                qobj["reaction_live"] = self.reaction_live
                if self.decoy_live and not self.reaction_live:
                    qobj["decoy"] = self.decoy_index
                if self.reaction_live or reveal_phase:
                    qobj["target"] = q["correct_index"]
                    qobj["correct_index"] = q["correct_index"]
            elif qtype == "memory":
                qobj["question"] = q["question"]
                qobj["deck"] = q["deck"]
                qobj["pairs"] = q["pairs"]
                qobj["duration_ms"] = q.get("duration_ms", 0)
            elif qtype == "sequence":
                qobj["question"] = q["question"]
                qobj["sequence"] = q["sequence"]
                qobj["duration_ms"] = q.get("duration_ms", 0)
            elif qtype == "grid":
                qobj["question"] = q["question"]
                qobj["script"] = q["script"]
                qobj["duration_ms"] = q.get("duration_ms", 0)
            elif qtype == "tap":
                qobj["question"] = q["question"]
                qobj["duration_ms"] = q.get("duration_ms", 0)
                counts = self.tap_counts.get(qi, {})
                id_of_tap = {t: p["id"] for t, p in self.all_players().items()}
                data["tap_counts"] = {id_of_tap[t]: n for t, n in counts.items() if t in id_of_tap}
                data["tap_totals"] = {
                    s: sum(counts.get(t, 0) for t in self.side_members(s))
                    for s in ("A", "B")
                }
            elif qtype in duel_games.DUEL_TYPES:
                if show_q and self.duel:
                    qobj["question"] = q["question"]
                    qobj["options"] = q["options"]
                    data["duel"] = self._duel_payload(reveal_phase)
                    side = self.actor_side(token)
                    if side:
                        data["you"] = {"side": side, **self.duel.private(side)}
            else:  # quiz
                if show_q:
                    qobj["question"] = q["question"]
                    qobj["options"] = q["options"]
                    if "image" in q:
                        qobj["image"] = q["image"]
                if qi == len(self.questions) - 1:
                    qobj["double_points"] = True
                if reveal_phase:
                    qobj["correct_index"] = q["correct_index"]
                    qobj["explanation"] = q["explanation"]
            data["question"] = qobj

            ans = self.answers.get(qi, {})
            id_of = {t: p["id"] for t, p in self.all_players().items()}
            data["answered_ids"] = [id_of[t] for t in ans.keys() if t in id_of]
            data["connected_count"] = len(self.connected_players())

            if qtype in ("memory", "sequence", "grid") and self.phase in ("active", "reveal"):
                data["progress"] = {id_of[t]: n for t, n in self.progress.get(qi, {}).items() if t in id_of}

            if reveal_phase:
                dist = [0, 0, 0, 0]
                results = {}
                for t, a in ans.items():
                    if 0 <= a["choice"] < 4:
                        dist[a["choice"]] += 1
                    if t in id_of:
                        results[id_of[t]] = {
                            "choice": a["choice"],
                            "correct": a.get("correct", False),
                            "points": a.get("points", 0),
                            "time_ms": a.get("time_ms", 0),
                            "mistakes": a.get("mistakes"),
                            "false_start": a.get("false_start", False),
                            "done": a.get("done", False),
                            "taps": a.get("taps"),
                            "reached": a.get("reached"),
                            "hits": a.get("hits"),
                            "bombs": a.get("bombs"),
                        }
                data["distribution"] = dist
                data["results"] = results
                fastest = None
                for t, a in ans.items():
                    if a.get("correct") and t in id_of:
                        if fastest is None or a["time_ms"] < fastest["time_ms"]:
                            fastest = {"id": id_of[t],
                                       "name": self.all_players()[t]["name"],
                                       "time_ms": a["time_ms"]}
                data["fastest"] = fastest

        if self.phase == "podium":
            data["podium"] = self._podium_payload()

        if self.new_room_code:
            data["new_room"] = {"code": self.new_room_code, "tokens": self.new_room_tokens}

        return data

    def _podium_payload(self):
        players = []
        total_q = len(self.scored_indices) or 1
        for token, p in self.all_players().items():
            answered = [self.answers.get(qi, {}).get(token) for qi in self.scored_indices]
            answered = [a for a in answered if a]
            correct = sum(1 for a in answered if a.get("correct"))
            times = [a["time_ms"] for a in answered]
            players.append({
                "id": p["id"],
                "name": p["name"],
                "side": self.side_of(token),
                "total": self.player_total(token),
                "accuracy": round(100 * correct / total_q),
                "avg_time_ms": round(mean(times)) if times else 0,
                "best_streak": self.best_streak.get(token, 0),
            })
        players.sort(key=lambda x: -x["total"])
        together = {"together": {
            "score": self.side_total("A"),
            "max": 1000 * len(self.questions),
            "rounds": self.num_questions,
        }} if self.winner == "together" else {}
        return {
            **together,
            "winner": self.winner,
            "tiebreaker": self.tiebreaker,
            "sides": {s: self._side_payload(s) for s in ("A", "B")},
            "players": players,
        }


class Engine:
    def __init__(self, db=None):
        self.rooms = {}
        self.db = db

    def create_room(self, **kw):
        code = gen_code()
        while code in self.rooms:
            code = gen_code()
        room = Room(code=code, **kw)
        self.rooms[code] = room
        room.gen_task = asyncio.create_task(self._generate(room))
        return room

    def get(self, code):
        return self.rooms.get(code)

    async def _generate(self, room, exclude=None):
        room.generating = True
        room.questions_ready = False
        try:
            if room.game_type == "reaction":
                room.questions = self._build_reaction(room)
                room.questions_ready = True
            elif room.game_type == "memory":
                room.questions = self._build_memory(room)
                room.questions_ready = True
            elif room.game_type == "sequence":
                room.questions = self._build_sequence(room)
                room.questions_ready = True
            elif room.game_type == "grid":
                room.questions = self._build_grid(room)
                room.questions_ready = True
            elif room.game_type == "tap":
                room.questions = self._build_tap(room)
                room.questions_ready = True
            elif room.game_type in duel_games.DUEL_TYPES:
                room.questions = duel_games.build_rounds(
                    room.game_type, room.num_questions, room.language,
                    exclude or room.served_hashes)
                room.questions_ready = True
            else:
                room.questions = await self._quiz_questions(
                    room, room.num_questions, exclude or room.served_hashes)
                room.questions_ready = len(room.questions) >= 1
        except Exception as e:
            logger.error(f"generation error: {e}")
            room.questions_ready = False
        finally:
            room.generating = False
        await self.broadcast(room)

    async def _quiz_questions(self, room, n, exclude_hashes):
        """Quiz questions from whichever source room.topic names."""
        builder = {
            "bank:flags": question_banks.build_flag_questions,
            "bank:shapes": question_banks.build_shape_questions,
            "bank:capitals": question_banks.build_capital_questions,
        }.get(room.topic)
        if builder:
            return builder(n, room.difficulty, exclude_hashes)
        if room.topic.startswith("otdb:"):
            return await self._fetch_otdb(room, n, exclude_hashes)
        return await question_gen.generate_questions(
            room.topic, room.difficulty, n, room.language, exclude_hashes=exclude_hashes)

    async def _fetch_otdb(self, room, n, exclude_hashes):
        """Fetch quiz questions from Open Trivia DB for an 'otdb:<id>' topic.
        On any failure (bad category id, network error, empty result), falls
        back to the same offline bank used when OpenAI generation fails."""
        try:
            category_id = int(room.topic.split(":", 1)[1])
            qs = await question_banks.fetch_otdb_questions(
                category_id, n, room.difficulty)
            qs = [q for q in qs if q["hash"] not in exclude_hashes]
            if not qs:
                raise ValueError("OTDB returned no usable questions")
            return qs
        except Exception as e:
            logger.warning(f"OTDB fetch failed, falling back: {e}")
            return await question_gen.generate_questions(
                "General knowledge", room.difficulty, n,
                room.language, exclude_hashes=exclude_hashes)

    def _build_reaction(self, room):
        rounds = []
        for _ in range(room.num_questions):
            correct = random.randint(0, 3)
            delay_ms = random.randint(800, 2800)
            round_ = {
                "type": "reaction",
                "category": "Reaction",
                "difficulty": "-",
                "question": "Tap the shape the moment it lights up!",
                "options": ["", "", "", ""],
                "correct_index": correct,
                "delay_ms": delay_ms,
                "explanation": "",
                "hash": uuid.uuid4().hex,
            }
            if random.random() < 0.4:
                decoy = random.choice([i for i in range(4) if i != correct])
                round_["decoy_index"] = decoy
                round_["decoy_delay_ms"] = max(400, delay_ms - random.randint(600, 1400))
            rounds.append(round_)
        return rounds

    def _build_memory(self, room):
        pairs = {"easy": 4, "medium": 6, "hard": 10, "mixed": 6}.get(room.difficulty, 6)
        rounds = []
        for _ in range(room.num_questions):
            faces = list(range(pairs))
            deck = faces + faces
            random.shuffle(deck)
            rounds.append({
                "type": "memory",
                "category": "Memory",
                "difficulty": "-",
                "question": "Match all the pairs as fast as you can!",
                "options": ["", "", "", ""],
                "correct_index": -1,
                "deck": deck,
                "pairs": pairs,
                "duration_ms": min(70000, pairs * 7000 + 8000) + 2000,
                "explanation": "",
                "hash": uuid.uuid4().hex,
            })
        return rounds

    def _build_sequence(self, room):
        rounds = []
        for _ in range(room.num_questions):
            rounds.append({
                "type": "sequence",
                "category": "Sequence",
                "difficulty": "-",
                "question": "Repeat the pattern!",
                "options": ["", "", "", ""],
                "correct_index": -1,
                "sequence": [random.randint(0, 3) for _ in range(24)],
                "duration_ms": 45000,
                "explanation": "",
                "hash": uuid.uuid4().hex,
            })
        return rounds

    def _build_grid(self, room):
        rounds = []
        for _ in range(room.num_questions):
            script = []
            t = 500
            last_cell = -1
            while t < 18500:
                cell = random.randint(0, 15)
                while cell == last_cell:
                    cell = random.randint(0, 15)
                last_cell = cell
                script.append({
                    "cell": cell,
                    "at_ms": t,
                    "ttl_ms": 900,
                    "bomb": random.random() < 0.15,
                })
                t += 700
            rounds.append({
                "type": "grid",
                "category": "Grid Hunt",
                "difficulty": "-",
                "question": "Whack the lit cells, dodge the bombs!",
                "options": ["", "", "", ""],
                "correct_index": -1,
                "script": script,
                "duration_ms": 20000,
                "explanation": "",
                "hash": uuid.uuid4().hex,
            })
        return rounds

    def _build_tap(self, room):
        rounds = []
        for _ in range(room.num_questions):
            rounds.append({
                "type": "tap",
                "category": "Tap Battle",
                "difficulty": "-",
                "question": "MASH! Pull the rope to your side!",
                "options": ["", "", "", ""],
                "correct_index": -1,
                "duration_ms": 10000,
                "explanation": "",
                "hash": uuid.uuid4().hex,
            })
        return rounds

    # ---- connection management ----
    async def connect(self, room, ws, role, token):
        room.connections[ws] = {"role": role, "token": token}
        if role == "player" and token in room.all_players():
            self._mark_connected(room, token)
        await self.send_state(ws, room)
        await self.broadcast(room)

    def _mark_connected(self, room, token):
        """Mark a player online and auto-resume if the previously-empty side is back."""
        p = room.all_players().get(token)
        changed = False
        if p and not p["connected"]:
            p["connected"] = True
            changed = True
        if room.empty_side:
            e = self._check_empty(room)
            if e != room.empty_side:
                room.empty_side = e
                changed = True
            if not e and room.auto_paused:
                room.paused = False
                room.auto_paused = False
                room.phase_ends_at = now_ms() + room.remaining_ms
                changed = True
        return changed

    async def heartbeat(self, room, token):
        """Called on state polls carrying a player token; keeps player alive."""
        if token and self._mark_connected(room, token):
            await self.broadcast(room)

    async def disconnect(self, room, ws):
        info = room.connections.pop(ws, None)
        if info and info["role"] == "player":
            token = info["token"]
            p = room.all_players().get(token)
            if p:
                p["connected"] = False
            if room.status == "playing":
                empty = self._check_empty(room)
                if empty and not room.empty_side:
                    room.empty_side = empty
                    room.paused = True
                    room.auto_paused = True
        await self.broadcast(room)

    def _check_empty(self, room):
        if room.status != "playing":
            return None
        for s in ("A", "B"):
            members = room.sides[s]["players"]
            if members and not any(p["connected"] for p in members.values()):
                return s
        return None

    async def send_state(self, ws, room):
        try:
            await ws.send_json(room.serialize(room.connections.get(ws, {}).get("token")))
        except Exception:
            pass

    async def broadcast(self, room):
        public = room.serialize()
        dead = []
        for ws, info in list(room.connections.items()):
            personal = room.duel and info["token"]
            try:
                await ws.send_json(room.serialize(info["token"]) if personal else public)
            except Exception:
                dead.append(ws)
        for ws in dead:
            room.connections.pop(ws, None)

    # ---- join ----
    def join(self, room, side, name, token=None, team_name=None):
        if token and token in room.all_players():
            p = room.all_players()[token]
            p["connected"] = True
            return p, room.side_of(token)
        if room.status != "lobby":
            return None, "in_progress"
        side = side if side in ("A", "B") else "A"
        first_ever = len(room.all_players()) == 0
        is_captain = len(room.sides[side]["players"]) == 0
        new_token = uuid.uuid4().hex
        uname = room.unique_name(side, name)
        player = {
            "id": uuid.uuid4().hex[:8],
            "token": new_token,
            "name": uname,
            "connected": True,
            "is_captain": is_captain,
            "is_master": first_ever,
        }
        room.sides[side]["players"][new_token] = player
        if first_ever:
            room.master_token = new_token
        if room.mode == "team" and is_captain and team_name:
            room.sides[side]["name"] = team_name.strip()[:20]
        return player, side

    # ---- host controls ----
    def can_start(self, room):
        a = len(room.sides["A"]["players"])
        b = len(room.sides["B"]["players"])
        return a >= 1 and b >= 1 and room.questions_ready

    async def start(self, room):
        if room.status != "lobby" or not self.can_start(room):
            return False
        room.status = "playing"
        room.task = asyncio.create_task(self._run(room))
        return True

    async def pause(self, room):
        room.paused = True
        await self.broadcast(room)

    async def resume(self, room):
        if room.empty_side:
            empty = self._check_empty(room)
            room.empty_side = empty
            if empty:
                await self.broadcast(room)
                return
        room.paused = False
        room.auto_paused = False
        room.phase_ends_at = now_ms() + room.remaining_ms
        await self.broadcast(room)

    async def skip(self, room):
        room.skip_flag = True

    async def submit_answer(self, room, token, choice):
        if room.phase not in ("active", "sudden_death"):
            return False
        if room.paused or room.remaining_ms <= 0:
            return False
        qi = room.current_index
        p = room.all_players().get(token)
        if not p:
            return False
        room.answers.setdefault(qi, {})
        if token in room.answers[qi]:
            return False
        if not isinstance(choice, int) or choice < 0 or choice > 3:
            return False
        q = room.questions[qi]
        gt = q.get("type", "quiz")
        rec = {"choice": choice}
        if gt == "reaction":
            if not room.reaction_live:
                rec["false_start"] = True
                rec["time_ms"] = 999999
                rec["react_ms"] = 999999
            else:
                rt = max(0, now_ms() - room.reaction_lit_at)
                rec["react_ms"] = rt
                rec["time_ms"] = rt
        else:
            rec["time_ms"] = max(0, now_ms() - room.active_start_ms)
        room.answers[qi][token] = rec
        if room.phase == "sudden_death":
            ok = (not rec.get("false_start")) and choice == q["correct_index"]
            if ok and room.sudden_death_winner is None:
                room.sudden_death_winner = room.side_of(token)
                room.skip_flag = True
        await self.broadcast(room)
        return True

    async def submit_memory(self, room, token, mistakes):
        if room.phase != "active":
            return False
        if room.paused or room.remaining_ms <= 0:
            return False
        qi = room.current_index
        q = room.questions[qi]
        if q.get("type") != "memory":
            return False
        p = room.all_players().get(token)
        if not p:
            return False
        room.answers.setdefault(qi, {})
        if token in room.answers[qi]:
            return False
        t_ms = max(0, now_ms() - room.active_start_ms)
        room.answers[qi][token] = {
            "choice": -1, "done": True,
            "mistakes": max(0, int(mistakes or 0)), "time_ms": t_ms,
        }
        await self.broadcast(room)
        return True

    def _accepting_round_end(self, room, qi):
        """Grace window for types that self-report at/near round end (tap, grid):
        accept for the current question even if the active loop already exited,
        as long as it hasn't been scored yet."""
        return qi == room.current_index and qi not in room.scored_indices

    async def submit_progress(self, room, token, value):
        """Generic live-progress channel for memory/sequence/grid (pairs matched,
        level reached, hits so far) — broadcast so the host can render it live."""
        qi = room.current_index
        if not self._accepting_round_end(room, qi):
            return False
        p = room.all_players().get(token)
        if not p:
            return False
        q = room.questions[qi] if 0 <= qi < len(room.questions) else None
        if not q or q.get("type") not in ("memory", "sequence", "grid"):
            return False
        current = room.progress.setdefault(qi, {}).get(token, 0)
        room.progress[qi][token] = max(current, max(0, int(value or 0)))
        await self.broadcast(room)
        return True

    async def submit_taps(self, room, token, count):
        """Batched tap accumulation for Tap Battle. Never broadcasts — the
        custom _active_tap loop broadcasts running totals on its own cadence
        to keep WS traffic bounded regardless of tap rate."""
        qi = room.current_index
        if not self._accepting_round_end(room, qi):
            return False
        p = room.all_players().get(token)
        if not p:
            return False
        q = room.questions[qi] if 0 <= qi < len(room.questions) else None
        if not q or q.get("type") != "tap":
            return False
        n = max(0, min(30, int(count or 0)))
        side_counts = room.tap_counts.setdefault(qi, {})
        total_so_far = side_counts.get(token, 0)
        n = min(n, max(0, 400 - total_so_far))
        side_counts[token] = total_so_far + n
        return True

    async def submit_sequence(self, room, token, reached):
        qi = room.current_index
        if room.phase not in ("active", "sudden_death"):
            return False
        if room.paused or room.remaining_ms <= 0:
            return False
        q = room.questions[qi] if 0 <= qi < len(room.questions) else None
        if not q or q.get("type") != "sequence":
            return False
        p = room.all_players().get(token)
        if not p:
            return False
        room.answers.setdefault(qi, {})
        if token in room.answers[qi]:
            return False
        t_ms = max(0, now_ms() - room.active_start_ms)
        seq_len = len(q.get("sequence", []))
        room.answers[qi][token] = {
            "choice": -1, "done": True,
            "reached": max(0, min(int(reached or 0), seq_len)), "time_ms": t_ms,
        }
        await self.broadcast(room)
        return True

    async def submit_grid(self, room, token, hits, bombs):
        qi = room.current_index
        if not self._accepting_round_end(room, qi):
            return False
        q = room.questions[qi] if 0 <= qi < len(room.questions) else None
        if not q or q.get("type") != "grid":
            return False
        p = room.all_players().get(token)
        if not p:
            return False
        room.answers.setdefault(qi, {})
        if token in room.answers[qi]:
            return False
        t_ms = max(0, now_ms() - room.active_start_ms)
        room.answers[qi][token] = {
            "choice": -1, "done": True,
            "hits": max(0, int(hits or 0)), "bombs": max(0, int(bombs or 0)),
            "time_ms": t_ms,
        }
        await self.broadcast(room)
        return True

    async def submit_move(self, room, token, value):
        """A move in a two-player game; the round itself decides if it's legal."""
        if room.phase != "active" or not room.duel:
            return False
        if room.paused or room.remaining_ms <= 0:
            return False
        side = room.actor_side(token)
        if not side or not room.duel.move(side, value):
            return False
        if side in room.duel.waiting:  # still adjusting, e.g. dragging the dial
            if now_ms() - room.live_sent_at < LIVE_MOVE_MS:
                return True
            room.live_sent_at = now_ms()
        await self.broadcast(room)
        return True

    async def rematch(self, room):
        if room.task and not room.task.done():
            room.task.cancel()
        room.status = "lobby"
        room.phase = "lobby"
        room.current_index = -1
        room.answers = {}
        room.q_points = {}
        room.scored_indices = set()
        room.streaks = {}
        room.best_streak = {}
        room.resp_time = {}
        room.questions = []
        room.questions_ready = False
        room.winner = None
        room.tiebreaker = None
        room.sudden_death_winner = None
        room.empty_side = None
        room.paused = False
        room.reaction_live = False
        room.reaction_lit_at = 0
        room.decoy_live = False
        room.decoy_index = -1
        room.tap_counts = {}
        room.progress = {}
        room.duel = None
        room.gen_task = asyncio.create_task(self._generate(room, exclude=room.served_hashes))
        await self.broadcast(room)

    async def reconfigure(self, room, *, game_type, topic, difficulty,
                          num_questions, time_per_question, language):
        """New game in the SAME room: keep players/master, apply new settings."""
        if room.task and not room.task.done():
            room.task.cancel()
        room.game_type = game_type
        room.topic = topic
        room.difficulty = difficulty
        room.num_questions = num_questions
        room.time_per_question = time_per_question
        room.language = language
        room.status = "lobby"
        room.phase = "lobby"
        room.current_index = -1
        room.answers = {}
        room.q_points = {}
        room.scored_indices = set()
        room.streaks = {}
        room.best_streak = {}
        room.resp_time = {}
        room.questions = []
        room.questions_ready = False
        room.winner = None
        room.tiebreaker = None
        room.sudden_death_winner = None
        room.empty_side = None
        room.paused = False
        room.reaction_live = False
        room.reaction_lit_at = 0
        room.decoy_live = False
        room.decoy_index = -1
        room.tap_counts = {}
        room.progress = {}
        room.duel = None
        room.gen_task = asyncio.create_task(self._generate(room, exclude=room.served_hashes))
        await self.broadcast(room)

    async def new_room(self, old_room, *, mode, game_type, topic, difficulty,
                        num_questions, time_per_question, language):
        """Create a brand-new room and carry over currently-connected players
        (same side, same name) under fresh per-room tokens, so they don't need
        to re-scan a QR code. Only players connected at call time are carried."""
        new_room_obj = self.create_room(
            mode=mode, game_type=game_type, topic=topic, difficulty=difficulty,
            num_questions=num_questions, time_per_question=time_per_question,
            language=language)

        token_map = {}
        # Master first, so they retain is_master in the new room too.
        old_master_token = old_room.master_token
        ordered_tokens = [old_master_token] if old_master_token else []
        ordered_tokens += [t for t in old_room.all_players().keys() if t != old_master_token]

        for old_token in ordered_tokens:
            p = old_room.all_players().get(old_token)
            if not p or not p.get("connected"):
                continue
            side = old_room.side_of(old_token)
            new_player, _ = self.join(new_room_obj, side, p["name"])
            token_map[old_token] = new_player["token"]

        old_room.new_room_code = new_room_obj.code
        old_room.new_room_tokens = token_map
        await self.broadcast(old_room)
        return new_room_obj

    # ---- phase runner ----
    async def _wait(self, room, seconds, allow_early=False):
        room.remaining_ms = int(seconds * 1000)
        room.phase_total_ms = int(seconds * 1000)
        room.phase_ends_at = now_ms() + room.remaining_ms
        await self.broadcast(room)
        while room.remaining_ms > 0:
            await asyncio.sleep(0.1)
            if room.skip_flag:
                return "skip"
            if room.paused:
                continue
            room.remaining_ms -= 100
            if allow_early and self._all_answered(room):
                return "early"
        return "timeout"

    async def _active_reaction(self, room):
        q = room.questions[room.current_index]
        room.reaction_live = False
        room.reaction_lit_at = 0
        room.decoy_live = False
        room.decoy_index = -1
        T = room.time_per_question
        room.remaining_ms = int(T * 1000)
        room.phase_total_ms = int(T * 1000)
        room.phase_ends_at = now_ms() + room.remaining_ms
        await self.broadcast(room)
        lit_target = room.active_start_ms + q.get("delay_ms", 1000)
        decoy_target = None
        if q.get("decoy_index", -1) >= 0:
            decoy_target = room.active_start_ms + q.get("decoy_delay_ms", 0)
        while room.remaining_ms > 0:
            await asyncio.sleep(0.1)
            if room.skip_flag:
                return "skip"
            if room.paused:
                lit_target += 100
                if decoy_target is not None:
                    decoy_target += 100
                continue
            room.remaining_ms -= 100
            if decoy_target is not None and not room.decoy_live and not room.reaction_live and now_ms() >= decoy_target:
                room.decoy_live = True
                room.decoy_index = q["decoy_index"]
                await self.broadcast(room)
            if not room.reaction_live and now_ms() >= lit_target:
                room.reaction_live = True
                room.reaction_lit_at = now_ms()
                room.decoy_live = False
                await self.broadcast(room)
            if room.reaction_live and self._all_answered(room):
                return "early"
        return "timeout"

    async def _active_tap(self, room):
        T = room.questions[room.current_index].get("duration_ms", 10000) / 1000.0
        room.remaining_ms = int(T * 1000)
        room.phase_total_ms = int(T * 1000)
        room.phase_ends_at = now_ms() + room.remaining_ms
        await self.broadcast(room)
        tick = 0
        while room.remaining_ms > 0:
            await asyncio.sleep(0.1)
            if room.skip_flag:
                return "skip"
            if room.paused:
                continue
            room.remaining_ms -= 100
            tick += 1
            if tick % 2 == 0:
                await self.broadcast(room)
        return "timeout"

    async def _active_duel(self, room):
        while True:
            if await self._wait(room, room.duel.step_s, allow_early=True) == "skip":
                return "skip"
            if not room.duel.advance():
                return "done"

    def _all_answered(self, room):
        if room.duel:
            return not room.duel.waiting
        conn = room.connected_players()
        if not conn:
            return False
        ans = room.answers.get(room.current_index, {})
        return all(t in ans for t in conn.keys())

    async def _run(self, room):
        try:
            while room.current_index + 1 < len(room.questions):
                room.current_index += 1
                room.skip_flag = False
                room.duel = None

                room.phase = "preview"
                await self._wait(room, PREVIEW_S)
                if room.skip_flag:
                    room.skip_flag = False
                    continue

                room.phase = "active"
                room.reaction_live = False
                room.decoy_live = False
                room.decoy_index = -1
                room.answers.setdefault(room.current_index, {})
                room.active_start_ms = now_ms()
                gt = room.questions[room.current_index].get("type", "quiz")
                if gt == "reaction":
                    res = await self._active_reaction(room)
                elif gt == "tap":
                    res = await self._active_tap(room)
                elif gt in duel_games.DUEL_TYPES:
                    room.duel = duel_games.start_round(
                        room.questions[room.current_index], room.current_index)
                    res = await self._active_duel(room)
                elif gt in ("memory", "sequence", "grid"):
                    dur = room.questions[room.current_index].get("duration_ms",
                                                                  room.time_per_question * 1000) / 1000.0
                    res = await self._wait(room, dur, allow_early=True)
                else:
                    res = await self._wait(room, room.time_per_question, allow_early=True)
                if res == "skip":
                    room.skip_flag = False
                    room.answers[room.current_index] = {}
                    room.tap_counts[room.current_index] = {}
                    continue

                room.remaining_ms = 0
                if gt in ("tap", "grid"):
                    await asyncio.sleep(0.4)  # grace window for late self-reported submissions
                room.score_question(room.current_index)

                room.phase = "reveal"
                await self._wait(room, duel_games.REVEAL_S if room.duel else REVEAL_S)

                if room.game_type in duel_games.TOGETHER_TYPES:
                    continue  # nobody to rank

                room.phase = "leaderboard"
                await self._wait(room, LEADERBOARD_S)

            await self._resolve_winner(room)
            room.phase = "podium"
            room.status = "finished"
            room.remaining_ms = 0
            await self.broadcast(room)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"game loop error: {e}")

    async def _resolve_winner(self, room):
        room.duel = None
        if room.game_type in duel_games.TOGETHER_TYPES:
            room.winner = "together"
            return
        ta = room.side_total("A")
        tb = room.side_total("B")
        if ta != tb:
            room.winner = "A" if ta > tb else "B"
            room.tiebreaker = "score"
            return
        ra = room.side_resp_time("A")
        rb = room.side_resp_time("B")
        if ra != rb:
            room.winner = "A" if ra < rb else "B"
            room.tiebreaker = "response_time"
            return
        # sudden death
        room.tiebreaker = "sudden_death"
        round_ = None
        if room.game_type == "quiz":
            extra = await self._quiz_questions(room, 1, room.served_hashes)
            round_ = extra[0] if extra else None
        else:
            round_ = {
                "type": "reaction", "category": "Reaction", "difficulty": "-",
                "question": "Sudden death — tap the lit shape first!",
                "options": ["", "", "", ""],
                "correct_index": random.randint(0, 3), "delay_ms": 300,
                "explanation": "", "hash": uuid.uuid4().hex,
            }
        if round_:
            room.questions.append(round_)
            room.current_index = len(room.questions) - 1
            room.skip_flag = False
            room.phase = "sudden_death"
            room.answers.setdefault(room.current_index, {})
            room.active_start_ms = now_ms()
            if round_.get("type") == "reaction":
                room.reaction_live = True
                room.reaction_lit_at = now_ms()
            await self._wait(room, SUDDEN_DEATH_S, allow_early=True)
            room.remaining_ms = 0
        if room.sudden_death_winner:
            room.winner = room.sudden_death_winner
        else:
            room.winner = "tie"
