import { useRef, useState } from "react";
import { Study, TYRE_COLORS } from "@/lib/race";

const labels: Record<string, string> = {
  standard: "Standard · 32°C",
  cool: "Cool track · 15°C",
  hot: "Hot track · 52°C",
  no_hard_hot: "52°C · Mercedes out of hards",
  push: "Mercedes pushes pace",
  shower: "Shower then drying",
  drizzle: "Steady drizzle",
  vsc: "Virtual safety car",
  safety_car: "Safety car",
  incidents: "Incident demo",
  no_red_bull_duels: "Red Bull duels disabled",
};

export default function RaceStudy({ studies, driver, control }: {
  studies: Study[];
  driver: string;
  control: string;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [seed, setSeed] = useState(42);
  const rows = studies.filter(item => item.seed === seed && item.results[driver]);
  const baseline = rows.find(row => row.case === "standard")?.results[driver].fitted[0];

  const pairs = studies.filter(item => item.case === "no_red_bull_duels");
  const outcomes = pairs.flatMap(off => {
    const on = studies.find(item => item.seed === off.seed && item.case === "standard");
    if (!on) return [];
    return ["VER", "HAD"].flatMap(code => {
      const before = off.results[code].position;
      const after = on.results[code].position;
      return before && after ? [before - after] : [];
    });
  });
  return <>
    <button className={control} onClick={() => dialog.current?.showModal()}>Silverstone archive</button>
    <dialog ref={dialog} aria-labelledby="study-heading"
      className="m-auto max-h-[90dvh] w-[min(42rem,94vw)] overflow-y-auto rounded-xl border border-white/15 bg-neutral-950 p-4 text-neutral-100 backdrop:bg-black/75 sm:p-6">
      <div className="flex items-center justify-between gap-3">
        <div>
          <p className="text-xs font-bold uppercase tracking-wide text-neutral-400">Original Silverstone model · Archived runs</p>
          <h2 id="study-heading" className="mt-1 text-xl font-bold">{driver} · Race comparison</h2>
        </div>
        <button className={control} onClick={() => dialog.current?.close()}>Close</button>
      </div>
      <div className="my-4 flex flex-wrap items-center gap-2 text-xs">
        <span>Race seed</span>
        {[1, 7, 42].map(value => <button key={value} aria-pressed={seed === value}
          className={control + " aria-pressed:bg-red-700"} onClick={() => setSeed(value)}>{value}</button>)}
        <span className="ml-auto text-amber-300">Amber marks a different first stop</span>
      </div>
      <table className="w-full text-left text-xs sm:text-sm">
        <thead className="text-neutral-400"><tr>
          <th scope="col" className="pb-2">Scenario</th>
          <th scope="col" className="pb-2">Tyres fitted</th>
          <th scope="col" className="pb-2 text-right">Finish</th>
        </tr></thead>
        <tbody>{rows.map(row => {
          const result = row.results[driver];
          const first = result.fitted[0];
          const changed = first && (first[0] !== baseline?.[0] || first[1] !== baseline?.[1]);
          return <tr key={row.case} className="border-t border-white/10">
            <th scope="row" className={"py-2 pr-2 font-medium " + (changed ? "text-amber-300" : "")}>{labels[row.case]}</th>
            <td className="py-2">
              {result.fitted.map(([lap, tyre]) => <span key={lap} className="mr-3 inline-block whitespace-nowrap tabular-nums">
                L{lap} <span style={{ color: TYRE_COLORS[tyre] }}>{tyre[0] + tyre.slice(1).toLowerCase()}</span>
              </span>)}
              {!first && "—"}
            </td>
            <td className="text-right font-bold tabular-nums">{result.position ? "P" + result.position : "Out"}</td>
          </tr>;
        })}</tbody>
      </table>
      <div className="mt-3 rounded-md bg-neutral-900 px-3 py-2 text-xs text-neutral-300">
        <strong className="block text-white">Red Bull duels · {pairs.length} paired seeds · both drivers</strong>
        <span className="text-emerald-300">{outcomes.filter(d => d > 0).length} better finishes</span>
        {" · "}<span className="text-amber-300">{outcomes.filter(d => d < 0).length} worse</span>
        {" · "}{outcomes.filter(d => d === 0).length} unchanged
      </div>
      <p className="mt-3 text-xs leading-relaxed text-neutral-400">
        Each row uses the selected seed. Weather and safety car trials start at 330 race seconds. The shower ends at 1,020 seconds. The incident demo has its own crash schedule.
        The final row changes only Red Bull’s duel policy. Results are illustrative. Your current race continues independently.
      </p>
    </dialog>
  </>;
}
