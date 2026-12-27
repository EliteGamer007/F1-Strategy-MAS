import { useMemo, useRef, useState } from "react";
import { previewOutline, CircuitInfo, Laboratory, PaceReport, Stop, TYRE_COLORS } from "@/lib/race";

const cases = [
  ["mixed", "point", "Changing shower", "Single path", "Forecast range"],
  ["shower", "single", "Heavy shower", "Single path", "Forecast range"],
  ["heat", "standard", "Track temperature", "32°C", "52°C"],
  ["vsc", "standard", "Virtual safety car", "Green flag", "VSC on lap 4"],
  ["mixed", "standard", "Wet vs dry", "Dry", "Changing shower"],
];

const tabs = ["Pit calls", "Real pace", "Pit cycles"];
const head = "text-xs text-neutral-400";
const note = "mt-3 text-xs leading-5 text-neutral-400";
const row = "border-t border-white/10";
const grid = "w-full text-right text-xs tabular-nums sm:text-sm [&_td]:px-1 [&_th]:px-1 [&_th]:py-2.5";

function stops(list: Stop[]) {
  return list.map(([lap, tyre]) => <span key={lap} className="mr-2 inline-block whitespace-nowrap">
    L{lap} <b title={tyre} style={{ color: TYRE_COLORS[tyre] }}>{tyre[0]}</b>
  </span>);
}

function eventName(event: string, circuits: CircuitInfo) {
  const [key, year] = event.split("-");
  return (circuits[key]?.name ?? key) + " ’" + year.slice(2);
}

function Pace({ report, circuits }: { report: PaceReport; circuits: CircuitInfo }) {
  const scores = [["All laps", report.all], ...Object.entries(report.events)] as [string, PaceReport["all"]][];
  return <>
    <table className={grid}>
      <caption className="py-3 text-left font-semibold">Next clean lap · mean absolute error in seconds</caption>
      <thead className={head}><tr><th className="text-left">Race</th><th>Laps</th><th>Last lap</th><th>Last 3 avg.</th><th>Model</th></tr></thead>
      <tbody>{scores.map(([event, score], i) => (
        <tr className={row + (i ? "" : " bg-white/5 font-bold")} key={event}>
          <th scope="row" className="text-left">{i ? eventName(event, circuits) : event}</th>
          <td>{score.laps}</td><td>{score.last.toFixed(3)}</td><td>{score.rolling3.toFixed(3)}</td>
          <td className={score.forecast <= score.last ? "text-emerald-300" : "text-amber-300"}>{score.forecast.toFixed(3)}</td>
        </tr>
      ))}</tbody>
    </table>
    <p className={note}>Lower is better. Green beats or ties the last lap. Amber trails it. Each estimate uses at least three preceding clean laps on the same stint. The historical model uses trends from three training races. The sprint uses accelerated tyre wear.</p>
  </>;
}

export default function CircuitLab({ data, driver, circuits, current, control }: {
  data: Laboratory; driver: string; circuits: CircuitInfo; current: string; control: string;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [tab, setTab] = useState(0);
  const [seed, setSeed] = useState(42);
  const [test, setTest] = useState(0);
  const [dev, setDev] = useState(false);
  const [variant, reference, , before, after] = cases[test];
  const outlines = useMemo(() => Object.fromEntries(Object.entries(circuits).map(([key, c]) =>
    [key, previewOutline(c.outline)])), [circuits]);
  const scores = data.rejoin_validation;
  const paired = data.team_trials;
  const runs = data.circuit_trials.filter(run => run.seed === seed);
  const rows = Object.entries(circuits).sort(([a, x], [b, y]) =>
    a === current ? -1 : b === current ? 1 : x.name.localeCompare(y.name)
  ).flatMap(([key, info]) => {
    const results = (scenario: string) => runs.find(r => r.circuit === key && r.case === scenario)?.results[driver];
    const a = results(reference), b = results(variant);
    if (!a || !b) return [];
    return [{ key, info, a, b, changed: String(a.fitted[0]) !== String(b.fitted[0]) }];
  });
  return <>
    <button className={control + " text-sky-200"} onClick={() => dialog.current?.showModal()}>Strategy lab</button>
    <dialog ref={dialog} aria-labelledby="lab-title"
      className="m-auto max-h-[90dvh] w-[min(49rem,96vw)] overflow-y-auto rounded-xl border border-white/15 bg-neutral-950 px-3 pb-5 text-neutral-100 backdrop:bg-black/75 sm:px-6">
      <div className="sticky top-0 z-10 border-b border-white/15 bg-neutral-950 pt-4">
        <div className="flex items-center justify-between gap-3">
          <div>
            <p className="text-[10px] font-bold uppercase tracking-widest text-neutral-400">Strategy lab · {tab ? "Historical timing" : "Recorded simulations"}</p>
            <h2 id="lab-title" className="mt-1 text-lg font-bold sm:text-xl">
              {tab === 0 ? driver + " · Compare strategies" : tab === 1 ? "How close was the pace estimate?" : "Who finished the out-lap ahead?"}
            </h2>
          </div>
          <button className={control} onClick={() => dialog.current?.close()}>Close</button>
        </div>
        <div className="mt-3 flex gap-5">
          {tabs.map((label, i) => <button className="border-b-2 border-transparent py-2 text-sm font-semibold text-neutral-400 aria-pressed:border-red-500 aria-pressed:text-white"
            key={label} aria-pressed={tab === i} onClick={() => {setTab(i); dialog.current?.scrollTo(0, 0);}}>{label}</button>)}
        </div>
      </div>
      {tab === 0 && <>
        <div className="my-3 flex flex-wrap items-center gap-2">
          <select className={control} value={test} onChange={e => setTest(Number(e.target.value))} aria-label="Comparison">
            {cases.map((c, i) => <option key={c[2]} value={i}>{c[2]}</option>)}
          </select>
          <span className="ml-auto text-xs text-neutral-400">Seed</span>
          {[1, 7, 42].map(s => <button key={s} aria-pressed={seed === s} className={control + " aria-pressed:bg-red-700"} onClick={() => setSeed(s)}>{s}</button>)}
        </div>
        <p className="text-sm"><b className="text-amber-300">{rows.filter(x => x.changed).length} of {rows.length}</b> first stops changed for {driver}.</p>
        <p className={note + " mb-3 mt-1"}>
          {test < 2 ? "Same seed and shower from lap 4 to 11. All four teams switch forecast methods." : test === 4 ? "Shower from lap 4 to 11 against the dry run." : "All other settings start at standard."}
          {" "}Stops show lap and compound. Finish shows both positions. Your race continues independently.
        </p>
        {test === 0 && paired && <details className="mb-2 rounded-md border border-white/10 bg-neutral-900 px-3 py-2 text-xs leading-5">
          <summary className="cursor-pointer font-bold text-sky-200">Separate test · change only Mercedes’ forecast</summary>
          <p className="pt-1 text-neutral-300">Across {paired.pairs} independently seeded showers, the two Mercedes cars averaged a faster finish in {paired.faster} pairs, slower in {paired.slower} and tied in {paired.pairs - paired.faster - paired.slower}. Mean difference per car was {Math.abs(paired.mean_saved).toFixed(2)} s {paired.mean_saved >= 0 ? "faster" : "slower"} with the forecast range. One pair per circuit, identical rain timing and rival policies within each pair.</p>
        </details>}
        <table className={grid + " text-left"}>
          <thead className={head}><tr>{["Circuit", before, after, "Finish"].map((name, i) =>
            <th key={name} className={i === 3 ? "text-right" : "text-left"}>{name}</th>)}</tr></thead>
          <tbody>{rows.map(({key, info, a, b, changed}) => <tr key={key} className={row + (key === current ? " bg-white/5" : "")}>
            <th scope="row" className={"text-left font-semibold " + (changed ? "text-amber-300" : "")}>
              <svg viewBox="0 0 160 88" className="mr-3 hidden h-6 w-11 text-neutral-400 sm:inline-block" aria-hidden="true">
                <polygon points={outlines[key]} fill="none" stroke="currentColor" strokeWidth={5} strokeLinejoin="round" />
              </svg>{info.name}
            </th>
            <td className="text-left">{stops(a.fitted)}</td><td className="text-left">{stops(b.fitted)}</td>
            <td className="whitespace-nowrap text-right">P{a.position} → P{b.position}</td>
          </tr>)}</tbody>
        </table>
      </>}
      {tab === 1 && <>
        <div className="mt-4 flex flex-wrap gap-2">
          <button className={control + " aria-pressed:bg-neutral-700"} aria-pressed={!dev} onClick={() => setDev(false)}>Confirmation · OpenF1</button>
          <button className={control + " aria-pressed:bg-neutral-700"} aria-pressed={dev} onClick={() => setDev(true)}>Development · FastF1</button>
        </div>
        <Pace report={dev ? data.pace_validation : data.confirmation} circuits={circuits} />
        <p className={note}>{dev ? "These races informed the estimator design." : "These races were scored after freezing the pace estimator."} Errors describe observed lap times. They cannot establish an optimal pit lap.</p>
      </>}
      {tab === 2 && <>
        <p className={note}>Compare a car that stopped with a trailing car that stayed out. Each method assumes a 21 s stop. The close group starts within 5 s of this threshold.</p>
        {[scores.near, scores.all].map((s, i) => <div key={i} className="mt-4">
          <h3 className="text-sm font-bold">{i ? "All pairs" : "Close calls"} · {s.pairs} rival comparisons across {s.stops} stops</h3>
          <table className={grid}>
            <thead className={head}><tr><th className="text-left">Method</th><th>Correct order</th><th>Mean gap error</th></tr></thead>
            <tbody>{[["Fixed gap", s.baseline, s.static_mae], ["Last-lap difference", s.persistence, s.last_mae], ["Adaptive pace", s.correct, s.forecast_mae]].map(([name, count, error]) =>
              <tr key={name} className={row}><th className="text-left font-medium" scope="row">{name}</th><td>{count} / {s.pairs}</td><td>{Number(error).toFixed(3)} s</td></tr>
            )}</tbody>
          </table>
        </div>)}
        <p className={note}>Actual dry stops with complete sectors, scored at the timing line after the out-lap. Rivals can share a stop. This replay uses a two-lap horizon. The live traffic warning estimates the nearer pit exit.</p>
      </>}
    </dialog>
  </>;
}
