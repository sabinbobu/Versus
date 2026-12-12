/**
 * Quiz category registry and id↔label mapping.
 * Used by Setup.jsx, GameSettingsForm.jsx, and HostRoom.jsx lobby header.
 */

export const CATEGORIES = [
  // AI Custom (default)
  { id: "ai", label: "✨ Custom Topic (AI)", group: "AI" },

  // Geography
  { id: "bank:flags", label: "🚩 World Flags", group: "🌍 Geography" },
  { id: "bank:shapes", label: "🗺️ Country Shapes", group: "🌍 Geography" },
  { id: "bank:capitals", label: "🏛️ Capitals", group: "🌍 Geography" },

  // Open Trivia DB
  { id: "otdb:9", label: "📚 General Knowledge", group: "📚 Question Bank" },
  { id: "otdb:11", label: "🎬 Film", group: "📚 Question Bank" },
  { id: "otdb:12", label: "🎵 Music", group: "📚 Question Bank" },
  { id: "otdb:17", label: "🔬 Science & Nature", group: "📚 Question Bank" },
  { id: "otdb:21", label: "⚽ Sports", group: "📚 Question Bank" },
  { id: "otdb:23", label: "📖 History", group: "📚 Question Bank" },
  { id: "otdb:22", label: "🌎 Geography (OTDB)", group: "📚 Question Bank" },
  { id: "otdb:15", label: "🎮 Video Games", group: "📚 Question Bank" },
];

/**
 * Quick lookup: id → label
 * Used for displaying the chosen category in the lobby header.
 */
export const CATEGORY_LABELS = CATEGORIES.reduce((acc, cat) => {
  acc[cat.id] = cat.label;
  return acc;
}, {});

/**
 * Check if a topic id is a reserved bank/otdb id (vs. free-text AI topic).
 */
export function isBankCategory(topic) {
  return topic && (topic.startsWith("bank:") || topic.startsWith("otdb:"));
}

/**
 * Get the display label for a topic.
 * If it's a bank category, return the label; otherwise return the free-text topic.
 */
export function getCategoryLabel(topic) {
  if (!topic) return "No topic";
  if (isBankCategory(topic)) {
    return CATEGORY_LABELS[topic] || topic;
  }
  return topic;  // free-text
}
