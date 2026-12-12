import React, { useEffect, useRef, useState } from "react";
import { Locked, SIDE_COLOR, other, useArmed } from "./shared";

// Widths match the server's scoring bands (distance either side of the target).
const BANDS = [
  { reach: 18, color: "#164e63" },
  { reach: 10, color: "#0891b2" },
  { reach: 4, color: "#FFD700" },
];

function Scale({ target, pos, big }) {
  return (
    <div className={`relative w-full rounded-2xl bg-white/10 overflow-hidden ${big ? "h-32" : "h-20"}`} data-testid="dial-scale">
      {target !== null && target !== undefined && BANDS.map(({ reach, color }) => {
        const left = Math.max(0, target - reach);
        return (
          <div key={reach} className="absolute inset-y-0" data-testid={`dial-band-${reach}`}
            style={{ left: `${left}%`, width: `${Math.min(100, target + reach) - left}%`, background: color }} />
        );
      })}
      {pos !== null && pos !== undefined && (
        <div className="absolute inset-y-0 w-1.5 -ml-[3px] bg-white transition-[left] duration-200 ease-linear" data-testid="dial-needle"
          style={{ left: `${pos}%`, boxShadow: "0 0 0 2px #05050A" }} />
      )}
    </div>
  );
}

function Ends({ options, big }) {
  return (
    <div className={`flex justify-between gap-6 font-black font-heading mb-3 ${big ? "text-3xl" : "text-sm"}`}>
      <span>{options[0]}</span><span className="text-right">{options[1]}</span>
    </div>
  );
}

const Name = ({ duel, side }) => <span style={{ color: SIDE_COLOR[side] }}>{duel.players[side].name}</span>;

export function Host({ state }) {
  const { duel, question } = state;
  const guesser = other(duel.giver);
  return (
    <div className="flex-1 flex flex-col justify-center w-full max-w-6xl mx-auto">
      <h2 className="text-[3vw] leading-tight text-center font-black font-heading mb-14" data-testid="duel-step">
        {duel.step === "clue"
          ? <><Name duel={duel} side={duel.giver} />, say a clue out loud</>
          : <><Name duel={duel} side={guesser} />, find the spot</>}
      </h2>
      <Ends options={question.options} big />
      <Scale pos={duel.step === "guess" ? duel.pos ?? 50 : null} big />
    </div>
  );
}

const VERDICTS = { 1000: "Dead on!", 600: "So close!", 300: "In the area", 0: "Miles off" };

const pointsOf = (state) => state.results?.[state.duel.players.A.id]?.points ?? 0;

export function Reveal({ state }) {
  const { duel, question } = state;
  const points = pointsOf(state);
  return (
    <div className="flex-1 flex flex-col justify-center w-full max-w-6xl mx-auto">
      <h2 className="text-6xl text-center font-black font-heading mb-3" data-testid="dial-verdict">
        {duel.reveal.pos === null ? "No guess" : VERDICTS[points]}
      </h2>
      <p className="text-3xl text-center font-bold text-green-400 mb-14">+{points}</p>
      <Ends options={question.options} big />
      <Scale target={duel.reveal.target} pos={duel.reveal.pos} big />
      <p className="text-center text-2xl mt-14">
        Together: <span className="font-black font-heading" data-testid="dial-total">{state.sides.A.total}</span>
      </p>
    </div>
  );
}

function Guess({ state, sendMove }) {
  const { duel, question } = state;
  const [pos, setPos] = useState(duel.pos ?? 50);
  const latest = useRef(pos);
  const sent = useRef(duel.pos);

  // Stream the drag to the shared screen without sending every pixel.
  useEffect(() => {
    const id = setInterval(() => {
      if (latest.current !== sent.current && (sent.current !== null || latest.current !== 50)) {
        sent.current = latest.current;
        sendMove({ pos: latest.current });
      }
    }, 250);
    return () => clearInterval(id);
  }, [sendMove]);

  const turn = (e) => {
    latest.current = Number(e.target.value);
    setPos(latest.current);
  };

  return (
    <div className="flex-1 flex flex-col justify-center">
      <h2 className="text-2xl font-black font-heading text-center mb-10" data-testid="duel-step">
        Where would <Name duel={duel} side={duel.giver} /> put it?
      </h2>
      <Ends options={question.options} />
      <input type="range" min="0" max="100" value={pos} onChange={turn} data-testid="dial-input"
        aria-label={`${question.options[0]} to ${question.options[1]}`} className="dial-range mb-12" />
      <button data-testid="dial-lock" onClick={() => sendMove({ lock: latest.current })}
        className="w-full py-5 rounded-2xl font-black text-lg text-black bg-white active:scale-95 transition-transform">
        Lock it in
      </button>
    </div>
  );
}

export function Player({ state, sendMove }) {
  const { duel, question, you } = state;
  const giving = you.side === duel.giver;
  const armed = useArmed(`${question.number}-${duel.step}`);

  if (giving) {
    const clue = duel.step === "clue";
    return (
      <div className="flex-1 flex flex-col justify-center">
        <h2 className="text-2xl font-black font-heading text-center mb-3" data-testid="duel-step">
          {clue ? "Say a clue out loud" : "Keep a straight face"}
        </h2>
        <p className="text-white/60 text-center mb-10">
          {clue ? "Name one thing that belongs right on the yellow line. No numbers." : <><Name duel={duel} side={other(you.side)} /> is turning the dial.</>}
        </p>
        <Ends options={question.options} />
        <Scale target={you.target} pos={clue ? null : duel.pos} />
        {clue && (
          <button data-testid="dial-said" disabled={!armed} onClick={() => sendMove({ said: true })}
            className="w-full mt-12 py-5 rounded-2xl font-black text-lg text-black bg-white active:scale-95 transition-transform disabled:opacity-40">
            I've said it
          </button>
        )}
      </div>
    );
  }
  if (duel.step === "clue") {
    return (
      <div className="flex-1 flex flex-col justify-center">
        <h2 className="text-2xl font-black font-heading text-center mb-3" data-testid="duel-step">Listen up</h2>
        <p className="text-white/60 text-center mb-10"><Name duel={duel} side={duel.giver} /> is thinking of a clue.</p>
        <Ends options={question.options} />
        <Scale />
      </div>
    );
  }
  if (!duel.waiting.includes(you.side)) return <Locked title="Locked in">Look up for the answer.</Locked>;
  return <Guess key={question.number} state={state} sendMove={sendMove} />;
}

export function result(state) {
  const { duel } = state;
  return {
    title: duel.reveal.pos === null ? "No guess" : VERDICTS[pointsOf(state)],
    sub: `Together: ${state.sides.A.total}`,
  };
}
