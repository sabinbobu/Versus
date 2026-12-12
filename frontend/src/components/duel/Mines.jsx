import React, { useState } from "react";
import { Bomb, Footprints } from "lucide-react";
import { Locked, SIDE_COLOR, WaitingRow, other, useArmed } from "./shared";

const MINES = 3;
const CELLS = Array.from({ length: 16 }, (_, i) => i);

const Name = ({ duel, side }) => <span style={{ color: SIDE_COLOR[side] }}>{duel.players[side].name}</span>;

/** The board `side` crosses. Pass `mines` only when this viewer may see them. */
function Board({ duel, side, mines = [], onCell, disabled, testid }) {
  const boom = duel.boom[side];
  return (
    <div className="grid grid-cols-4 grid-rows-4 gap-[4%] w-full min-h-0 aspect-square" data-testid={testid}>
      {CELLS.map((i) => {
        const stepped = duel.steps[side].includes(i);
        const mine = mines.includes(i) || boom === i;
        let look = { background: "rgba(255,255,255,0.1)" };
        if (stepped) look = { background: SIDE_COLOR[side], color: "#05050A" };
        else if (boom === i) look = { background: "#FF3355", color: "#fff" };
        else if (mine) look = { background: "rgba(255,51,85,0.2)", color: "#FF3355" };
        const label = `Cell ${i + 1}${stepped ? ", safe" : mine ? ", mine" : ""}`;
        const icon = stepped ? <Footprints className="w-1/2 h-1/2" /> : mine ? <Bomb className="w-1/2 h-1/2" /> : null;
        const cls = "min-w-0 min-h-0 rounded-[18%] flex items-center justify-center";
        return onCell ? (
          <button key={i} data-testid={`mines-cell-${i}`} aria-label={label} disabled={disabled || stepped || boom === i}
            onClick={() => onCell(i)} className={`${cls} active:scale-90 transition-transform`} style={look}>{icon}</button>
        ) : (
          <div key={i} role="img" aria-label={label} className={cls} style={look}>{icon}</div>
        );
      })}
    </div>
  );
}

function status(duel, side) {
  if (duel.boom[side] !== null) return "Boom!";
  if (duel.done.includes(side)) return "Banked";
  return duel.turn === side ? "Choosing…" : "Up next";
}

function Boards({ duel, mines }) {
  return (
    <div className="flex justify-center gap-[8vw] w-full">
      {["A", "B"].map((s) => {
        const active = !mines && duel.turn === s && !duel.done.includes(s);
        return (
          <div key={s} className="text-center transition-opacity" style={{ width: "42vh", opacity: active || mines ? 1 : 0.5 }} data-testid={`mines-board-${s}`}>
            <div className="flex items-baseline justify-between mb-4">
              <span className="text-2xl font-black font-heading truncate"><Name duel={duel} side={s} /></span>
              <span className="text-2xl font-black font-heading" data-testid={`mines-pot-${s}`}>{duel.pots[s]}</span>
            </div>
            <Board duel={duel} side={s} mines={mines?.[other(s)]} />
            <p className="text-lg font-bold mt-4 text-white/70" data-testid={`mines-status-${s}`}>{status(duel, s)}</p>
          </div>
        );
      })}
    </div>
  );
}

export function Host({ state }) {
  const { duel } = state;
  if (duel.step === "hide") {
    return (
      <div className="flex-1 flex flex-col items-center justify-center text-center">
        <h2 className="text-[4vw] leading-tight font-black font-heading mb-4" data-testid="duel-step">Hide your mines</h2>
        <p className="text-2xl text-white/60 mb-12">Three each, on the board the other one has to cross.</p>
        <WaitingRow duel={duel} busy="Hiding…" done="Ready" />
      </div>
    );
  }
  return (
    <div className="flex-1 flex flex-col justify-center mb-4">
      <Boards duel={duel} />
    </div>
  );
}

export function Reveal({ state }) {
  const { duel } = state;
  return (
    <div className="flex-1 flex flex-col justify-center">
      <h2 className="text-4xl text-center font-black font-heading mb-10">Here's where they were</h2>
      <Boards duel={duel} mines={duel.reveal.mines} />
    </div>
  );
}

function Hide({ state, sendMove }) {
  const { duel, you } = state;
  const them = other(you.side);
  const [mines, setMines] = useState(you.mines);

  // Every change is sent, so running out of time keeps what was placed.
  const toggle = (i) => {
    const next = mines.includes(i) ? mines.filter((m) => m !== i) : [...mines, i];
    if (next.length > MINES) return;
    setMines(next);
    sendMove({ mines: next });
  };

  const left = MINES - mines.length;
  return (
    <div className="flex-1 flex flex-col justify-center">
      <h2 className="text-2xl font-black font-heading text-center mb-2" data-testid="duel-step">
        Where will <Name duel={duel} side={them} /> step?
      </h2>
      <p className="text-white/60 text-center mb-6">{left ? `Hide ${left} more. Tap again to move one.` : "All set. Tap one to move it."}</p>
      <Board duel={duel} side={them} mines={mines} onCell={toggle} testid="mines-hide-board" />
      <button data-testid="mines-ready" disabled={left > 0} onClick={() => sendMove({ mines, done: true })}
        className="w-full mt-8 py-5 rounded-2xl font-black text-lg text-black bg-white active:scale-95 transition-transform disabled:opacity-30">
        Ready
      </button>
    </div>
  );
}

function Cross({ state, sendMove }) {
  const { duel, question, you } = state;
  const them = other(you.side);
  const armed = useArmed(`${question.number}-cross`);
  const myTurn = armed && duel.waiting.includes(you.side);
  const pot = duel.pots[you.side];
  const out = duel.done.includes(you.side);

  let title = myTurn || duel.turn === you.side ? "Step or bank?" : <><Name duel={duel} side={them} />'s turn</>;
  if (out) title = duel.boom[you.side] !== null ? "Boom!" : `${pot} banked`;

  return (
    <div className="flex-1 flex flex-col justify-center">
      <h2 className="text-2xl font-black font-heading text-center mb-5" data-testid="duel-step">{title}</h2>
      <div className={`transition-opacity ${myTurn ? "" : "opacity-40"}`}>
        <Board duel={duel} side={you.side} onCell={(cell) => sendMove({ cell })} disabled={!myTurn} testid="mines-cross-board" />
      </div>
      {!out && (
        <button data-testid="mines-bank" disabled={!myTurn || pot === 0} onClick={() => sendMove({ bank: true })}
          className="w-full mt-5 py-4 rounded-2xl font-black text-lg text-black bg-white active:scale-95 transition-transform disabled:opacity-30">
          {pot === 0 ? "Nothing to bank yet" : `Bank ${pot}`}
        </button>
      )}
      <div className="flex items-center gap-4 mt-6">
        <div className="w-28 shrink-0"><Board duel={duel} side={them} mines={you.mines} testid="mines-their-board" /></div>
        <p className="text-white/60"><Name duel={duel} side={them} /> on your mines: {duel.boom[them] !== null ? "boom!" : duel.pots[them]}</p>
      </div>
    </div>
  );
}

export function Player({ state, sendMove }) {
  const { duel, question, you } = state;
  if (duel.step === "cross") return <Cross state={state} sendMove={sendMove} />;
  if (!duel.waiting.includes(you.side)) {
    return <Locked title="Mines hidden">Waiting for {duel.players[other(you.side)].name}…</Locked>;
  }
  return <Hide key={question.number} state={state} sendMove={sendMove} />;
}

export function result(state) {
  const { duel, you } = state;
  if (duel.boom[you.side] !== null) return { title: "Boom!" };
  return { title: duel.steps[you.side].length ? "Out alive" : "Never moved" };
}
