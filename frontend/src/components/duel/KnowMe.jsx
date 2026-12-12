import React from "react";
import { ANSWERS, ShapeIcon } from "../Shapes";
import { Locked, SIDE_COLOR, WaitingRow, other, useArmed } from "./shared";

export function Host({ state }) {
  const { duel, question } = state;
  const own = duel.step === "own";
  return (
    <>
      <div className="flex-1 flex flex-col items-center justify-center">
        <p className="text-2xl font-bold text-cyan-400 mb-4" data-testid="duel-step">
          {own ? "Answer for yourself" : "Now predict each other"}
        </p>
        <h2 className="text-[3.5vw] leading-tight text-center max-w-6xl font-black font-heading mb-8" data-testid="host-question">{question.question}</h2>
      </div>
      <div className="grid grid-cols-2 gap-5 mb-8">
        {question.options.map((opt, i) => (
          <div key={i} className="h-20 flex items-center gap-5 px-8 rounded-2xl font-bold text-2xl"
            style={{ background: ANSWERS[i].color, color: ANSWERS[i].text }}>
            <ShapeIcon index={i} size={32} /><span>{opt}</span>
          </div>
        ))}
      </div>
      <WaitingRow duel={duel} busy={own ? "Choosing…" : "Predicting…"} />
    </>
  );
}

function Pick({ index, options, none }) {
  if (index === null) return <span className="text-white/40 text-2xl">{none}</span>;
  return (
    <span className="inline-flex items-center gap-3 px-5 py-3 rounded-xl font-bold text-2xl"
      style={{ background: ANSWERS[index].color, color: ANSWERS[index].text }}>
      <ShapeIcon index={index} size={24} />{options[index]}
    </span>
  );
}

export function Reveal({ state }) {
  const { duel, question, results = {} } = state;
  const { own, predict } = duel.reveal;
  const both = ["A", "B"].every((s) => results[duel.players[s].id]?.correct);
  return (
    <div className="flex-1 flex flex-col items-center justify-center w-full max-w-6xl mx-auto">
      <h2 className="text-[2.6vw] leading-tight text-center font-black font-heading mb-10">{question.question}</h2>
      <div className="grid grid-cols-2 gap-8 w-full">
        {["A", "B"].map((s) => {
          const guesser = other(s);
          const r = results[duel.players[guesser].id];
          return (
            <div key={s} className="rounded-3xl p-8 bg-white/5" data-testid={`knowme-reveal-${s}`}>
              <p className="text-xl mb-3"><span className="font-black" style={{ color: SIDE_COLOR[s] }}>{duel.players[s].name}</span> picked</p>
              <Pick index={own[s]} options={question.options} none="No answer" />
              <p className="text-xl mt-8 mb-3"><span className="font-black" style={{ color: SIDE_COLOR[guesser] }}>{duel.players[guesser].name}</span> predicted</p>
              <Pick index={predict[guesser]} options={question.options} none="No prediction" />
              <p className={`text-3xl font-black font-heading mt-8 ${r?.correct ? "text-green-400" : "text-white/40"}`}>
                {r?.correct ? `+${r.points} for ${duel.players[guesser].name}` : "Not quite"}
              </p>
            </div>
          );
        })}
      </div>
      {both && <p className="text-2xl font-black text-yellow-400 mt-8" data-testid="knowme-both">Both right. Bonus included!</p>}
    </div>
  );
}

export function Player({ state, sendMove }) {
  const { duel, question, you } = state;
  const them = duel.players[other(you.side)].name;
  const armed = useArmed(`${question.number}-${duel.step}`);
  const own = duel.step === "own";

  if (you[duel.step] !== null) {
    return <Locked title="Locked in">Waiting for {them}…</Locked>;
  }
  return (
    <div className="flex-1 flex flex-col">
      <p className="text-white/60 text-center mb-1">{question.question}</p>
      <h2 className="text-2xl font-black font-heading text-center mb-5" data-testid="duel-step">
        {own ? "What's your answer?" : <>What did <span style={{ color: SIDE_COLOR[other(you.side)] }}>{them}</span> pick?</>}
      </h2>
      <div className={`flex flex-col gap-3 flex-1 transition-opacity ${armed ? "" : "opacity-30"}`}>
        {question.options.map((opt, i) => (
          <button key={i} data-testid={`duel-option-${i}`} disabled={!armed} onClick={() => sendMove(i)}
            className="w-full flex-1 max-h-32 rounded-3xl flex items-center gap-4 px-6 text-left font-black text-lg leading-tight active:scale-95 transition-transform"
            style={{ background: ANSWERS[i].color, color: ANSWERS[i].text }}>
            <ShapeIcon index={i} size={32} /><span>{opt}</span>
          </button>
        ))}
      </div>
      {!own && you.own !== null && <p className="text-center text-white/40 text-sm mt-4">You picked: {question.options[you.own]}</p>}
    </div>
  );
}

export function result(state, myResult) {
  const { duel, you } = state;
  const them = duel.players[other(you.side)].name;
  return { title: myResult.correct ? `You know ${them}!` : `${them} surprised you` };
}
