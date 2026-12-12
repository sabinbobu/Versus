# Quiz Category Banks (Flags, Maps, Capitals, Open Trivia DB) — Design

**Date:** 2026-07-12
**Status:** Approved

## Problem

Quiz mode today has exactly one question source: free-text topic → OpenAI generation
(`backend/question_gen.py`), with `fallback_bank.py` as the offline fallback. Users want
curated, image-based quiz categories (flags, maps) like the ones popular on quiz sites —
picked from a dropdown — while keeping the AI custom-topic option.

Research outcome: trivia APIs with image questions (The Trivia API) gate images behind a
paid, non-commercial-licensed tier. Free open data makes self-generation the better path:

- Flag images: flagcdn.com (free CDN, keyed by ISO 3166-1 alpha-2 code, no key needed)
- Country outline images: mapsicon project via jsDelivr CDN (open source, hotlinkable)
- Country facts (name, capital, region): bundled dataset, committed to the repo
- Text question bank: Open Trivia DB API (free, no key; English only)

## Decisions (user-approved)

- Categories: World Flags, Country Shapes, Capitals, plus a curated set of 8 Open Trivia
  DB categories (General Knowledge, Film, Music, Science & Nature, Sports, History,
  Geography, Video Games). AI custom topic stays, and stays the default.
- Geography difficulty is tiered by country fame: easy = famous countries; medium adds
  mid-tier; hard includes obscure ones; mixed = random across all tiers. Easy questions
  also use easier decoys.
- Approach A: runtime generators from bundled open data + server-side OTDB fetch.
  (Rejected: pre-scraped static question files — fixed pool, repo bloat, stale snapshot;
  category → OpenAI prompt mapping — no images, needless API cost.)

## Architecture

### Question source id, carried in `topic`

The existing `topic` field (already plumbed through create/reconfigure/new-room, Room
state, and serialization) carries a reserved id instead of free text when a curated
category is chosen:

- `bank:flags`, `bank:shapes`, `bank:capitals`
- `otdb:<category_id>` (OTDB numeric ids, e.g. `otdb:9` General Knowledge, `otdb:11` Film)
- Anything else = free-text AI topic (unchanged behavior)

No API schema changes. The frontend maps ids → display labels (lobby header, forms).

### Backend

**New `backend/data/countries.json`** (committed): ~250 entries of
`{name, iso2, capital, region, tier}` where `tier` ∈ 1 (famous) / 2 (mid) / 3 (obscure).
Generated once at dev time from an open dataset; no runtime dependency for geography.

**New `backend/question_banks.py`:**

- `build_flag_questions(n, difficulty, exclude_hashes)` — question: "Which country's flag
  is this?", `image` = `https://flagcdn.com/w320/{iso2}.png`, options = country + 3
  same-region decoys, difficulty → allowed tiers (easy: tier 1; medium: tiers 1–2;
  hard: tiers 2–3; mixed: all).
- `build_shape_questions(...)` — same, image =
  `https://cdn.jsdelivr.net/gh/djaiss/mapsicon@master/all/{iso2}/vector.svg`.
- `build_capital_questions(...)` — text-only: "What is the capital of {country}?",
  options = capital + 3 decoy capitals from same-tier countries.
- `fetch_otdb_questions(category_id, n, difficulty)` — async GET to opentdb.com,
  HTML-entity decode, shuffle options, map to the internal question dict. On any
  failure (network, rate limit, empty), raise → caller falls back to `fallback_bank`
  exactly like the OpenAI failure path today.
- All questions produced in the existing question dict shape (`question`, `options[4]`,
  `correct_index`, `category`, `difficulty`, `explanation`, `hash`) plus optional
  `image` (URL string). Hashes dedupe rematches via the existing `served_hashes` flow.

**`game_engine.py` `Engine._generate`:** when `room.game_type == "quiz"` and
`room.topic` starts with `bank:` / `otdb:`, dispatch to `question_banks` instead of
`question_gen.generate_questions`. Sudden death in `_resolve_winner` does the same for
its single extra question.

**Serialization:** quiz branch of `Room.serialize` emits `qobj["image"]` when the
question has one (during `show_q` phases).

### Frontend

**`Setup.jsx` + `GameSettingsForm.jsx`:** the Topic input becomes a Category `<select>`
(styled to match the dark theme), grouped with `<optgroup>`:

- ✨ AI — Custom topic (default; selecting it reveals the existing free-text input,
  topic chips (Setup only), and language pills)
- 🌍 Geography — World Flags, Country Shapes, Capitals
- 📚 Question Bank — the 8 curated OTDB categories

Language pills render only for the AI option (banks/OTDB are English). Difficulty stays
visible for all quiz sources. A shared `CATEGORIES` module
(`frontend/src/lib/categories.js`) holds the id/label/group list plus an id→label
lookup used by the lobby header and both forms.

**`HostRoom.jsx`:** `Preview`, `QuizActive`, and `Reveal` render `state.question.image`
(when present) as a contained image (max-height ~35vh) above/beside the question text,
which drops to a smaller size to make room. Player phones unchanged — options already
render on the answer buttons.

## Error handling

- OTDB fetch failure → `fallback_bank` questions, `questions_ready` still becomes true
  (mirrors existing OpenAI failure behavior).
- Broken/slow image URL → host shows the question text regardless; `<img>` hidden via
  `onError`. Games never block on images.
- Geography generators are pure-local and cannot fail at runtime; a malformed
  countries.json entry is a dev-time problem caught by tests.

## Testing

- pytest: generator unit tests (option count, correct_index validity, no duplicate
  options, tier filtering, hash uniqueness) + an integration test creating a
  `bank:flags` room through the HTTP API and playing a round to reveal.
- OTDB path smoke-tested manually (live API) and covered by a fallback test with the
  network call stubbed/failing.
- Frontend: production build + manual pass on Setup dropdown, lobby label, host image
  rendering for flags and shapes.

## Out of scope

- Romanian localization of bank questions (AI path keeps language selection).
- Landmark/celebrity photo categories (licensing per-image; revisit later).
- Mixing multiple categories in one game.
