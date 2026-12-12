"""Question generators for quiz category banks.

Provides generators for geography (flags, shapes, capitals) and OTDB fetch.
All generators return questions in the standard shape:
  {question, options[4], correct_index, category, difficulty, explanation, hash, [image]}
"""
import json
import hashlib
import random
import httpx
from pathlib import Path


# Load countries at module import time
_COUNTRIES_PATH = Path(__file__).parent / "data" / "countries.json"
with open(_COUNTRIES_PATH) as f:
    COUNTRIES = json.load(f)

# mapsicon has no outline for these (404), so they can't be Country Shapes answers
_NO_OUTLINE = {"FM", "MH", "PS", "TV"}

# Build region → countries lookup for decoy generation
_BY_REGION = {}
for c in COUNTRIES:
    region = c["region"]
    if region not in _BY_REGION:
        _BY_REGION[region] = []
    _BY_REGION[region].append(c)


def _question_hash(question_text: str, correct_option: str) -> str:
    """Generate a SHA256 hash of the question for dedup."""
    combined = f"{question_text}|{correct_option}"
    return hashlib.sha256(combined.encode()).hexdigest()[:16]


def _filter_by_tier(countries: list, difficulty: str) -> list:
    """Filter countries by difficulty tier.

    easy: tier 1 (famous)
    medium: tiers 1-2
    hard: tiers 2-3
    mixed: all tiers
    """
    if difficulty == "easy":
        return [c for c in countries if c["tier"] == 1]
    elif difficulty == "medium":
        return [c for c in countries if c["tier"] in (1, 2)]
    elif difficulty == "hard":
        return [c for c in countries if c["tier"] in (2, 3)]
    else:  # mixed
        return countries


def _pick_decoys(target: dict, n: int, difficulty: str) -> list:
    """Pick n decoy countries from the same region, different tier if hard mode."""
    region = target["region"]
    candidates = _BY_REGION[region]

    # Filter by tier for fairness
    if difficulty == "easy":
        # Easy: pick from tier 1 (same as target)
        candidates = [c for c in candidates if c["tier"] == 1 and c["iso2"] != target["iso2"]]
    elif difficulty == "hard":
        # Hard: pick from tier 3 (harder than target), then tier 2
        tier3 = [c for c in candidates if c["tier"] == 3 and c["iso2"] != target["iso2"]]
        tier2 = [c for c in candidates if c["tier"] == 2 and c["iso2"] != target["iso2"]]
        candidates = tier3 + tier2
    else:
        # Medium/mixed: any tier except target
        candidates = [c for c in candidates if c["iso2"] != target["iso2"]]

    picked = random.sample(candidates, min(n, len(candidates)))
    # Some regions have too few countries in the tier; widen rather than drop the question.
    for pool in (_BY_REGION[region], COUNTRIES):
        rest = [c for c in pool if c is not target and c not in picked]
        picked += random.sample(rest, min(n - len(picked), len(rest)))
    return picked


def _pick_countries(n: int, difficulty: str, exclude_hashes: set, hash_of, skip=()) -> list:
    """Pick n countries, unseen ones first. Repeats beat an empty set, which
    would leave the lobby waiting for questions forever."""
    pool = [c for c in _filter_by_tier(COUNTRIES, difficulty) if c["iso2"].upper() not in skip]
    random.shuffle(pool)
    pool.sort(key=lambda c: hash_of(c) in exclude_hashes)
    return pool[:n]


def build_flag_questions(n: int, difficulty: str, exclude_hashes: set) -> list:
    """Generate 'Which country's flag is this?' questions.

    Args:
        n: number of questions
        difficulty: 'easy', 'medium', 'hard', or 'mixed'
        exclude_hashes: set of hashes to skip (for dedup)

    Returns:
        List of question dicts with optional 'image' URL
    """
    questions = []

    def hash_of(c):
        return _question_hash(f"Flag of {c['name']}", c["iso2"])

    for country in _pick_countries(n, difficulty, exclude_hashes, hash_of):
        decoys = _pick_decoys(country, 3, difficulty)

        options = [country] + decoys
        random.shuffle(options)
        correct_index = options.index(country)

        q_hash = hash_of(country)

        questions.append({
            "question": f"Which country's flag is this?",
            "options": [c["name"] for c in options],
            "correct_index": correct_index,
            "category": "Flags",
            "difficulty": difficulty,
            "explanation": f"The flag belongs to {country['name']}.",
            "hash": q_hash,
            "image": f"https://flagcdn.com/w320/{country['iso2'].lower()}.png",
        })

    return questions


def build_shape_questions(n: int, difficulty: str, exclude_hashes: set) -> list:
    """Generate 'Which country's outline is this?' questions.

    Args:
        n: number of questions
        difficulty: 'easy', 'medium', 'hard', or 'mixed'
        exclude_hashes: set of hashes to skip

    Returns:
        List of question dicts with 'image' URLs (country outlines)
    """
    questions = []

    def hash_of(c):
        return _question_hash(f"Shape of {c['name']}", c["iso2"])

    for country in _pick_countries(n, difficulty, exclude_hashes, hash_of, _NO_OUTLINE):
        decoys = _pick_decoys(country, 3, difficulty)

        options = [country] + decoys
        random.shuffle(options)
        correct_index = options.index(country)

        q_hash = hash_of(country)

        questions.append({
            "question": "Which country's outline is this?",
            "options": [c["name"] for c in options],
            "correct_index": correct_index,
            "category": "Country Shapes",
            "difficulty": difficulty,
            "explanation": f"The outline is {country['name']}.",
            "hash": q_hash,
            "image": f"https://cdn.jsdelivr.net/gh/djaiss/mapsicon@master/all/{country['iso2'].lower()}/vector.svg",
        })

    return questions


def build_capital_questions(n: int, difficulty: str, exclude_hashes: set) -> list:
    """Generate 'What is the capital of...?' questions.

    Args:
        n: number of questions
        difficulty: 'easy', 'medium', 'hard', or 'mixed'
        exclude_hashes: set of hashes to skip

    Returns:
        List of question dicts (no image)
    """
    questions = []

    def hash_of(c):
        return _question_hash(f"Capital of {c['name']}", c["capital"])

    for country in _pick_countries(n, difficulty, exclude_hashes, hash_of):
        decoys = _pick_decoys(country, 3, difficulty)

        options = [country] + decoys
        random.shuffle(options)
        correct_index = options.index(country)

        q_hash = hash_of(country)

        questions.append({
            "question": f"What is the capital of {country['name']}?",
            "options": [c["capital"] for c in options],
            "correct_index": correct_index,
            "category": "Capitals",
            "difficulty": difficulty,
            "explanation": f"The capital of {country['name']} is {country['capital']}.",
            "hash": q_hash,
        })

    return questions


async def fetch_otdb_questions(category_id: int, n: int, difficulty: str) -> list:
    """Fetch questions from Open Trivia DB.

    Args:
        category_id: OTDB category ID (e.g. 9 for General Knowledge)
        n: number of questions
        difficulty: 'easy', 'medium', 'hard', or 'mixed' (maps to OTDB difficulty)

    Returns:
        List of question dicts in standard shape

    Raises:
        httpx.HTTPError if the request fails
    """
    # Map our difficulty to OTDB's
    otdb_diff = None if difficulty == "mixed" else difficulty

    params = {
        "amount": n,
        "category": category_id,
        "type": "multiple",
    }
    if otdb_diff:
        params["difficulty"] = otdb_diff

    async with httpx.AsyncClient() as client:
        r = await client.get("https://opentdb.com/api.php", params=params, timeout=10)
        r.raise_for_status()
        data = r.json()

    if data.get("response_code") != 0:
        raise ValueError(f"OTDB error: response_code {data.get('response_code')}")

    questions = []
    for item in data.get("results", []):
        # HTML entity decode
        import html
        q_text = html.unescape(item["question"])
        correct = html.unescape(item["correct_answer"])
        incorrect = [html.unescape(w) for w in item["incorrect_answers"]]

        options = [correct] + incorrect
        random.shuffle(options)
        correct_index = options.index(correct)

        q_hash = _question_hash(q_text, correct)

        # Map category ID to name
        cat_name = {
            9: "General Knowledge",
            10: "Books",
            11: "Film",
            12: "Music",
            13: "Musical & Theatres",
            14: "Television",
            15: "Video Games",
            16: "Board Games",
            17: "Science & Nature",
            18: "Science: Computers",
            19: "Science: Mathematics",
            20: "Mythology",
            21: "Sports",
            22: "Geography",
            23: "History",
            24: "Politics",
            25: "Art",
            26: "Celebrities",
            27: "Animals",
            28: "Vehicles",
            29: "Entertainment: Comics",
            30: "Sports: Football",
        }.get(category_id, f"Category {category_id}")

        questions.append({
            "question": q_text,
            "options": options,
            "correct_index": correct_index,
            "category": cat_name,
            "difficulty": item.get("difficulty", "mixed"),
            "explanation": f"The correct answer is {correct}.",
            "hash": q_hash,
        })

    return questions
