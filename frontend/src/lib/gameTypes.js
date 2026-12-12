import { BookOpen, Zap, Brain, Waypoints, Crosshair, Swords, MessagesSquare, Gauge, Bomb } from "lucide-react";

// caps: which settings the game exposes. rounds: the lengths it offers.
const ROUNDS = [5, 10, 15];

export const GAME_TYPES = [
  { id: "knowme", group: "For two", label: "Know Me", desc: "Predict each other's answers", Icon: MessagesSquare, caps: { language: true }, rounds: ROUNDS },
  { id: "dial", group: "For two", label: "Dial", desc: "One clue, find the spot. You're a team", Icon: Gauge, caps: { language: true }, rounds: [5, 10] },
  { id: "mines", group: "For two", label: "Minefield", desc: "Hide mines, cross theirs, bank in time", Icon: Bomb, caps: {}, rounds: [3, 5] },

  { id: "quiz", group: "Classics", label: "Quiz", desc: "AI trivia on any topic", Icon: BookOpen, caps: { mode: true, topic: true, difficulty: true, tpq: true, language: true }, rounds: ROUNDS },
  { id: "reaction", group: "Classics", label: "Reaction", desc: "Tap the shape that lights up", Icon: Zap, caps: { mode: true, tpq: true }, rounds: ROUNDS },
  { id: "memory", group: "Classics", label: "Memory", desc: "Flip & match the pairs", Icon: Brain, caps: { mode: true, difficulty: true }, rounds: ROUNDS },
  { id: "sequence", group: "Classics", label: "Sequence", desc: "Repeat the growing pattern", Icon: Waypoints, caps: { mode: true }, rounds: ROUNDS },
  { id: "grid", group: "Classics", label: "Grid Hunt", desc: "Whack the moles, dodge bombs", Icon: Crosshair, caps: { mode: true }, rounds: ROUNDS },
  { id: "tap", group: "Classics", label: "Tap Battle", desc: "Tug of war — mash faster!", Icon: Swords, caps: { mode: true }, rounds: ROUNDS },
];

export const GAME_GROUPS = ["For two", "Classics"].map((name) => ({
  name,
  games: GAME_TYPES.filter((g) => g.group === name),
}));

export function gameType(id) {
  return GAME_TYPES.find((g) => g.id === id) || GAME_TYPES.find((g) => g.id === "quiz");
}

/** Keep the chosen length if the game offers it, else its first one. */
export function roundsFor(id, current) {
  const { rounds } = gameType(id);
  return rounds.includes(current) ? current : rounds[0];
}
