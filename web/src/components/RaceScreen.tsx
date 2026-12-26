"use client";

import { useMemo, useState } from "react";
import RaceStudy from "@/components/RaceStudy";
import PitWall, { setups } from "@/components/PitWall";
import RadioFeed from "@/components/RadioFeed";
import TimingTower from "@/components/TimingTower";
import TrackMap from "@/components/TrackMap";
import { sendCommand, useRace } from "@/lib/race";

const TEAMS = ["McLaren", "Ferrari", "Red Bull", "Mercedes"];
const SPEEDS = [0.5, 1, 2, 4];

export default function RaceScreen() {
  const { track, state, feed, connected, studies } = useRace();
  const teamColors = useMemo(
    () => Object.fromEntries((state?.cars ?? []).map((car) => [car.team, car.color])),
    [state?.cars],
  );

  const [busy, setBusy] = useState(false);
  const [reply, setReply] = useState("");
  const [panel, setPanel] = useState("Track");
  const [driver, setDriver] = useState("RUS");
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
  const control = "rounded-md border border-white/15 bg-neutral-900 px-3 py-2 text-xs font-semibold enabled:hover:bg-neutral-800 disabled:opacity-40";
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
    <div className="flex min-h-screen min-[1100px]:h-screen min-[1100px]:min-h-[730px] flex-col gap-3 bg-neutral-950 p-3 text-white">
      <header className="flex flex-wrap items-center gap-x-6 gap-y-2 rounded-xl border border-white/10 bg-neutral-900/70 px-5 py-3">
        <div className="mr-auto">
          <h1 className="text-xl font-black tracking-tight">F1 Strategy Agents · Silverstone</h1>
          <p className="text-sm text-neutral-400">
            {state && (state.scenario === "incidents" ? "Scripted incidents" : "Standard race")} · Seed {state?.seed} · 20-lap simulation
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
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            onClick={() => run(playCommand)}
            disabled={!ready || state?.over}
            className="mr-3 w-28 rounded-lg bg-red-600 px-4 py-2 text-base font-black text-white transition hover:bg-red-500 disabled:opacity-40"
          >
            {playCommand === "pause" ? "Pause" : state?.over ? "Finished" : state?.started ? "Resume" : "Start race"}
          </button>
          <span className="mr-1 text-xs font-semibold uppercase text-neutral-400">Speed</span>
          {SPEEDS.map((speed) => (
            <button
              key={speed}
              onClick={() => run(`speed ${speed}`)}
              disabled={!ready}
              className={`rounded-lg px-3 py-2 text-sm font-bold transition ${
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
          setSeed(String(state?.seed ?? 42));
          setPreset(state?.scenario ?? "standard");
          setTemperature(String(state?.track_c ?? 32));
          setProfiles(state?.profiles ?? {});
          setConfirm(false);
        }}>New race</button>
        <button className={control} disabled={!active} onClick={() => run("rain start")}>Start rain</button>
        <button className={control} disabled={!active} onClick={() => run("rain damp")}>Drizzle</button>
        <button className={control} disabled={!active} onClick={() => run("rain stop")}>Stop rain</button>
        <button className={control} disabled={!active || state.flag !== "GREEN"} onClick={() => run("vsc")}>Virtual safety car</button>
        <select aria-label="Driver" value={driver} className={control + " xl:ml-auto"} onChange={e => selectDriver(e.target.value)}>
          {state?.cars.map(c => <option key={c.code} value={c.code}>{c.code} · {c.name}</option>)}
        </select>
        <button className={control} disabled={!ready} onClick={() => run("plan " + driver)}>View plan</button>
        <button className={control} disabled={!ready} onClick={() => run("why " + driver)}>Why change?</button>
        {studies.length > 0 && <RaceStudy studies={studies} driver={driver} control={control} />}
        <button className={control} disabled={!active || !state.cars.some(c => c.code === driver && ["RUNNING","PIT"].includes(c.state))}
          onClick={() => confirm ? run("crash " + driver) : setConfirm(true)}>
          {confirm ? "Confirm retirement of " + driver : "Simulate crash"}
        </button>
        {confirm && <button className={control} onClick={() => setConfirm(false)}>Cancel</button>}
      </div>
      {settings && <form className="flex shrink-0 flex-wrap items-center gap-3 rounded-lg border border-white/10 bg-neutral-900 p-3 text-sm" onSubmit={event => {
        event.preventDefault();
        run(`restart ${seed} ${preset} ${temperature} ${TEAMS.map(t => profiles[t] ?? "standard").join(" ")}`);
      }}>
        <label>Scenario <select className={control} value={preset} onChange={e => setPreset(e.target.value)}>
          <option value="standard">Standard · no scripted crashes</option>
          <option value="incidents">Incident demo · two Ferrari retirements</option>
        </select></label>
        <label>Seed <input required inputMode="numeric" pattern="[0-9]{1,9}" maxLength={9} value={seed} onChange={e => setSeed(e.target.value)} className={control + " w-28"} /></label>
        <label>Track °C <input required type="number" min="15" max="55" value={temperature}
          onChange={e => setTemperature(e.target.value)} className={control + " w-20"} /></label>
        <button type="button" className={control} onClick={() => {
          setProfiles({});
          setTemperature("32");
        }}>Restore standard setup</button>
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
      <main className="grid min-h-[420px] flex-1 grid-rows-[28rem] gap-3 min-[1100px]:grid-cols-[340px_minmax(0,1fr)_344px] min-[1100px]:grid-rows-[minmax(420px,1fr)] 2xl:grid-cols-[360px_minmax(0,1fr)_420px]">
        <div className={panelClass("Timing")}>
          <TimingTower cars={state?.cars ?? []} driver={driver} onSelect={selectDriver} />
        </div>
        <div className={panelClass("Track")}>
        {track && state ? (
          <TrackMap track={track} state={state} />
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
