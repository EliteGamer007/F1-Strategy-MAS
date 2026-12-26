"use client";

import { useMemo, useState } from "react";
import CircuitLab from "@/components/CircuitLab";
import RaceStudy from "@/components/RaceStudy";
import PitWall, { setups } from "@/components/PitWall";
import RadioFeed from "@/components/RadioFeed";
import TimingTower from "@/components/TimingTower";
import TrackMap from "@/components/TrackMap";
import { previewOutline, sendCommand, useRace } from "@/lib/race";

const TEAMS = ["McLaren", "Ferrari", "Red Bull", "Mercedes"];
const scenarios = {
  standard: "Standard race",
  mixed: "Changing shower · L4–11",
  shower: "Heavy shower · L4–11",
  vsc: "Virtual safety car · L4",
  incidents: "Incident demo · two Ferrari retirements",
};
const SPEEDS = [0.5, 1, 2, 4];

export default function RaceScreen() {
  const { track, state, feed, connected, studies, circuits, lab } = useRace();
  const teamColors = useMemo(
    () => Object.fromEntries((state?.cars ?? []).map((car) => [car.team, car.color])),
    [state?.cars],
  );

  const [busy, setBusy] = useState(false);
  const [reply, setReply] = useState("");
  const [panel, setPanel] = useState("Track");
  const [driver, setDriver] = useState("RUS");
  const [circuit, setCircuit] = useState("silverstone");
  const info = circuits[circuit];
  const outline = useMemo(() => info ? previewOutline(info.outline) : "", [info]);
  const [grid, setGrid] = useState("normal");
  const [starters, setStarters] = useState<Record<string, string>>({});
  const [seed, setSeed] = useState("");
  const [preset, setPreset] = useState("standard");
  const [profiles, setProfiles] = useState<Record<string, string>>({});
  const [temperature, setTemperature] = useState("32");
  const [settings, setSettings] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const ready = connected && !!state && !busy;
  const active = ready && state.started && !state.over;
  const currentTeam = state?.cars.find(c => c.code === driver)?.team ?? "";
  const panelClass = (name: string) => (panel === name ? "contents" : "hidden min-[1100px]:contents");
  const control = "max-w-full rounded-md border border-white/15 bg-neutral-900 px-3 py-2 text-xs font-semibold enabled:hover:bg-neutral-800 disabled:opacity-40";
  function selectDriver(code: string) {
    setDriver(code);
    setConfirm(false);
    setReply("");
  }

  async function run(command: string) {
    if (!ready) return;
    setBusy(true);
    setConfirm(false);
    try {
      const result = await sendCommand(command);
      if (result.startsWith("New race")) setSettings(false);
      if (result.startsWith("Lights out!") || result === "Race paused." || result === "Race resumed." ||
          result.startsWith("New race") || result.startsWith("Race speed is now")) {
        setReply("");
        return;
      }
      setReply(result);
    } catch {
      setReply("Could not confirm command. Check the connection and race state.");
    } finally {
      setBusy(false);
    }
  }

  // One button: start the race, pause it, or play it again.
  const playCommand = !state?.started ? "start" : state.running ? "pause" : "resume";

  return (
    <div className="flex min-h-screen flex-col gap-3 bg-neutral-950 p-3 text-white">
      <header className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl border border-white/10 bg-neutral-900/70 px-3 py-2 sm:px-5 sm:py-3">
        <div className="mr-auto">
          <h1 className="text-xl font-black tracking-tight">F1 Strategy Agents{state && " · " + (circuits[state.circuit]?.name ?? "Silverstone")}</h1>
          <p className="text-sm text-neutral-400">
            {state && scenarios[state.scenario]} · Seed {state?.seed} · 20-lap simulation
            {state?.grid === "reverse" ? " · Reverse grid" : state?.grid === "shuffle" ? " · Shuffled grid" : ""}
          </p>
          {!connected && <p className="text-sm text-amber-200">Reconnecting to race server…</p>}
        </div>
        {state && state.rain.label !== "dry" && (
          <span className="rounded-lg border border-sky-400/50 bg-sky-500/15 px-3 py-1.5 text-sm font-semibold text-sky-200">
            Rain: {state.rain.label}, {state.rain.trend}
          </span>
        )}
        {state && (
          <span className="text-2xl font-black">
            Lap {state.lap}
            <span className="text-base text-neutral-400"> / {state.total_laps}</span>
          </span>
        )}
        <div className="flex flex-wrap items-center gap-1 sm:gap-1.5">
          <button
            onClick={() => run(playCommand)}
            disabled={!ready || state?.over}
            className="mr-1 w-24 rounded-lg bg-red-600 px-2 py-2 text-sm sm:mr-3 sm:w-28 sm:text-base font-black text-white transition hover:bg-red-500 disabled:opacity-40"
          >
            {playCommand === "pause" ? "Pause" : state?.over ? "Finished" : state?.started ? "Resume" : "Start race"}
          </button>
          <span className="mr-1 hidden text-xs font-semibold sm:inline uppercase text-neutral-400">Speed</span>
          {SPEEDS.map((speed) => (
            <button
              key={speed}
              aria-pressed={state?.speed === speed}
              onClick={() => run(`speed ${speed}`)}
              disabled={!ready}
              className={`rounded-lg px-2 py-2 text-sm font-bold transition sm:px-3 ${
                state?.speed === speed ? "bg-red-600 text-white" : "bg-white/10 text-neutral-200 hover:bg-white/20"
              } disabled:opacity-40`}
            >
              ×{speed}
            </button>
          ))}
        </div>
      </header>

      <div className="flex flex-wrap items-center gap-2">
        <button className={control} disabled={!ready} aria-expanded={settings} onClick={() => {
          setSettings(!settings);
          setCircuit(state?.circuit ?? "silverstone");
          setGrid(state?.grid ?? "normal");
          setStarters(state?.starters ?? {});
          setSeed(String(state?.seed ?? 42));
          setPreset(state?.scenario ?? "standard");
          setTemperature(String(state?.track_c ?? 32));
          setProfiles(state?.profiles ?? {});
          setConfirm(false);
        }}>New race</button>
        {lab && state && <CircuitLab data={lab} driver={driver} current={state.circuit} circuits={circuits} control={control} />}
        <button className={control} disabled={!active} onClick={() => run("rain start")}>Start rain</button>
        <button className={control} disabled={!active} onClick={() => run("rain mixed")}>Changing shower</button>
        <button className={control} disabled={!active} onClick={() => run("rain damp")}>Drizzle</button>
        <button className={control} disabled={!active} onClick={() => run("rain stop")}>Stop rain</button>
        <button className={control} disabled={!active || state.flag !== "GREEN"} onClick={() => run("vsc")}>Virtual safety car</button>
        <select aria-label="Driver" value={driver} className={control + " xl:ml-auto"} onChange={e => selectDriver(e.target.value)}>
          {state?.cars.map(c => <option key={c.code} value={c.code}>{c.code} · {c.name}</option>)}
        </select>
        <button className={control} disabled={!ready} onClick={() => run("plan " + driver)}>View plan</button>
        <button className={control} disabled={!ready} onClick={() => run("why " + driver)}>Why change?</button>
        {state?.circuit === "silverstone" && studies.length > 0 && <RaceStudy studies={studies} driver={driver} control={control} />}
        <button className={control} disabled={!active || !state.cars.some(c => c.code === driver && ["RUNNING","PIT"].includes(c.state))}
          onClick={() => confirm ? run("crash " + driver) : setConfirm(true)}>
          {confirm ? "Confirm retirement of " + driver : "Simulate crash"}
        </button>
        {confirm && <button className={control} onClick={() => setConfirm(false)}>Cancel</button>}
      </div>
      {settings && <form className="flex shrink-0 flex-wrap items-center gap-3 rounded-lg border border-white/10 bg-neutral-900 p-3 text-sm" onSubmit={event => {
        event.preventDefault();
        const opening = Object.keys(starters).sort().map(code => starters[code][0]).join("") || "default";
        run(`restart ${seed} ${preset} ${temperature} ${TEAMS.map(t => profiles[t] ?? "standard").join(" ")} ${circuit} ${grid} ${opening}`);
      }}>
        <label>Circuit <select className={control} value={circuit} onChange={e => setCircuit(e.target.value)}>
          {Object.entries(circuits).sort(([, a], [, b]) => a.name.localeCompare(b.name)).map(([key, track]) => <option key={key} value={key}>{track.name}</option>)}
        </select></label>
        <label className="min-w-0">Scenario <select className={control} value={preset} onChange={e => setPreset(e.target.value)}>
          {Object.entries(scenarios).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
        </select></label>
        <label>Grid <select className={control} value={grid} onChange={e => setGrid(e.target.value)}>
          <option value="normal">Original</option>
          <option value="reverse">Reverse</option>
          <option value="shuffle">Shuffle by seed</option>
        </select></label>
        <label>Seed <input required inputMode="numeric" pattern="[0-9]{1,9}" maxLength={9} value={seed} onChange={e => setSeed(e.target.value)} className={control + " w-28"} /></label>
        <label>Track °C <input required type="number" min="15" max="55" value={temperature}
          onChange={e => setTemperature(e.target.value)} className={control + " w-20"} /></label>
        <button type="button" className={control} onClick={() => {
          setGrid("normal");
          setStarters({});
          setProfiles({});
          setTemperature("32");
        }}>Restore standard setup</button>
        {info && <div className="flex w-full flex-wrap items-center gap-x-6 gap-y-2 rounded-lg border border-white/10 bg-neutral-950 px-4 py-2 text-xs leading-5 tabular-nums text-neutral-300">
          <svg viewBox="0 0 160 88" className="h-20 w-36 shrink-0" role="img" aria-label={info.name + " layout"}>
            <polygon points={outline} fill="none" stroke="#f5f5f5" strokeWidth={2.8} strokeLinejoin="round" />
            <circle cx={outline.split(",")[0]} cy={outline.split(" ")[0].split(",")[1]} r={3.5} fill="#ef4444" />
          </svg>
          <div><strong className="block text-base text-white">{info.name}</strong>
            {(info.length / 1000).toFixed(2)} km model · {info.turns} turns<br />
            {info.event.slice(-4)} race sample · {info.layout} layout
          </div>
          <div><b className="block text-neutral-100">Pit loss · before crew changes</b>
            Green {info.pit.toFixed(2)} s · VSC {info.vsc.toFixed(2)} s · SC {info.sc.toFixed(2)} s<br />
            {info.stops < 4 ? "Reference loss · only " + info.stops + " usable stops" : info.stops + " green-flag stop samples"}
          </div>
          <div><b className="block text-neutral-100">Pace · {info.pace.toFixed(2)} s base lap</b>
            {info.wear ? <>Wear in seconds per lap of age<br />
              <b className="text-red-400">S</b> {info.wear.SOFT.toFixed(3)} · <b className="text-yellow-300">M</b> {info.wear.MEDIUM.toFixed(3)} · <b className="text-white">H</b> {info.wear.HARD.toFixed(3)}</> : "Silverstone sprint calibration"}
          </div>
        </div>}
        <div className="grid w-full gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {TEAMS.map(team => (
            <label key={team} className="grid gap-1 text-xs font-bold">{team}
              <select className={control + " min-w-0"} value={profiles[team] ?? "standard"}
                onChange={e => setProfiles({ ...profiles, [team]: e.target.value })}>
                {Object.entries(setups).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
              </select>
            </label>
          ))}
        </div>
        <details className="w-full rounded-md border border-white/10 p-2 text-xs">
          <summary className="cursor-pointer font-semibold">
            Starting tyres · {Object.keys(starters).length ? Object.keys(starters).sort().map(code => code + " " + starters[code][0]).join("   ·   ") : "Default grid on reset"}
          </summary>
          <p className="my-2 text-neutral-400">Choose the fitted set for each driver. The team setup determines the remaining spares.</p>
          {Object.keys(starters).length ? <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 2xl:grid-cols-8">
            {Object.keys(starters).sort().map(code => <label key={code} className="flex flex-wrap items-center gap-2 font-bold">
              {code}
              <select value={starters[code]} aria-label={code + " starting tyre"} className={control}
                onChange={e => setStarters({...starters, [code]: e.target.value})}>
                <option value="SOFT">Soft</option><option value="MEDIUM">Medium</option><option value="HARD">Hard</option>
              </select>
            </label>)}
          </div> : <button type="button" className={control} onClick={() => setStarters(state?.starters ?? {})}>Edit current grid tyres</button>}
        </details>
        <p className="mr-auto text-xs text-neutral-400">Illustrative setups for both drivers. Tyre saving adds 0.16 s per lap. Push pace saves 0.15 s before wear.</p>
        <button disabled={!ready} className={control + " bg-red-700"}>Reset grid and radio</button>
        <button type="button" className={control} onClick={() => setSettings(false)}>Cancel</button>
      </form>}
      {reply && <div role="status" className="flex max-h-36 shrink-0 items-start justify-between gap-4 overflow-auto rounded-md border border-white/15 bg-neutral-900 px-3 py-2 text-sm">
        <p className="whitespace-pre-line">{reply}</p>
        <button aria-label="Dismiss response" onClick={() => setReply("")}>Close</button>
      </div>}
      {state && <PitWall state={state} driver={driver} />}
      <div className="flex gap-1 border-b border-white/15 min-[1100px]:hidden">
        {["Track", "Timing", "Radio"].map(item => (
          <button key={item} aria-pressed={panel === item} onClick={() => setPanel(item)}
            className={"flex-1 border-b-2 pb-2 text-sm font-semibold " +
              (panel === item ? "border-red-500 text-white" : "border-transparent text-neutral-400")}>
            {item}
          </button>
        ))}
      </div>
      <main className="grid min-h-[420px] shrink-0 flex-1 grid-rows-[28rem] gap-3 min-[1100px]:grid-cols-[340px_minmax(0,1fr)_344px] min-[1100px]:grid-rows-[minmax(460px,1fr)] min-[1100px]:h-[max(460px,calc(100vh-305px))] min-[1100px]:flex-none 2xl:grid-cols-[360px_minmax(0,1fr)_420px]">
        <div className={panelClass("Timing")}>
          <TimingTower cars={state?.cars ?? []} driver={driver} onSelect={selectDriver} />
        </div>
        <div className={panelClass("Track")}>
        {track && state ? (
          <TrackMap key={state.circuit} track={track} state={state} driver={driver} />
        ) : (
          <section className="flex items-center justify-center rounded-xl border border-white/10 text-neutral-500">
            Loading the track…
          </section>
        )}
        </div>
        <div className={panelClass("Radio")}>
          <RadioFeed feed={feed} teamColors={teamColors} team={currentTeam} visible={panel === "Radio"} />
        </div>
      </main>
    </div>
  );
}
