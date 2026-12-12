import React, { useEffect, useState } from "react";
import { Check } from "lucide-react";

export const SIDE_COLOR = { A: "#06B6D4", B: "#EC4899" };

export const other = (side) => (side === "A" ? "B" : "A");

/** Two chips on the shared screen: who has moved and who we're waiting for. */
export function WaitingRow({ duel, busy, done = "Locked in" }) {
  return (
    <div className="flex justify-center gap-6 mb-8">
      {["A", "B"].map((s) => {
        const waiting = duel.waiting.includes(s);
        return (
          <div key={s} data-testid={`duel-status-${s}`} className="flex items-center gap-3 px-6 py-3 rounded-2xl border text-xl"
            style={{ borderColor: SIDE_COLOR[s] + "55", background: SIDE_COLOR[s] + "11" }}>
            <span className="font-black" style={{ color: SIDE_COLOR[s] }}>{duel.players[s].name}</span>
            <span className={waiting ? "text-white/40" : "text-white font-bold"}>{waiting ? busy : done}</span>
          </div>
        );
      })}
    </div>
  );
}

export function Locked({ title, children }) {
  return (
    <div className="flex-1 flex flex-col items-center justify-center text-center" data-testid="duel-locked">
      <Check size={56} className="text-green-400 mb-4" />
      <h2 className="text-3xl font-black font-heading mb-2">{title}</h2>
      <p className="text-white/50">{children}</p>
    </div>
  );
}

/** False for a moment after `key` changes, so a tap meant for the last step
 *  can't land on the next one. */
export function useArmed(key, ms = 600) {
  const [armedFor, setArmedFor] = useState(null);
  useEffect(() => {
    const t = setTimeout(() => setArmedFor(key), ms);
    return () => clearTimeout(t);
  }, [key, ms]);
  return armedFor === key;
}
