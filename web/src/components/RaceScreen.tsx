"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import RadioFeed from "@/components/RadioFeed";
import TimingTower from "@/components/TimingTower";
import TrackMap from "@/components/TrackMap";
import { sendCommand, useRace } from "@/lib/race";

const SPEEDS = [0.5, 1, 2, 4];
const REVERSE_SPEEDS = [0.5, 1, 2, 4];
const REVERSE_STEP_MS = 100; // how often we step to an earlier frame
const FRAMES_PER_STEP_AT_1X = 1; // frames arrive ~10/s, so 1 frame per 100ms tick matches real time

export default function RaceScreen() {
  const { track, state, feed, connected, history, resetCount } = useRace();
  const [replayIndex, setReplayIndex] = useState<number | null>(null);
  const [reversing, setReversing] = useState(false);
  const [reverseSpeed, setReverseSpeed] = useState(1);

  // A restarted race invalidates any buffered positions: drop back to live.
  const [seenResetCount, setSeenResetCount] = useState(resetCount);
  if (resetCount !== seenResetCount) {
    setSeenResetCount(resetCount);
    setReplayIndex(null);
    setReversing(false);
  }

  // One interval for the whole component lifetime: it reads these refs each tick instead of being torn
  // down and rebuilt whenever reversing/speed change, so toggling or changing speed can never race with it.
  const reversingRef = useRef(reversing);
  const reverseSpeedRef = useRef(reverseSpeed);
  useEffect(() => {
    reversingRef.current = reversing;
    reverseSpeedRef.current = reverseSpeed;
  }, [reversing, reverseSpeed]);

  // Speeds below 1x step less than one buffer frame per tick; bank the fractional part here so
  // replayIndex only ever moves by whole frames (a fractional array index reads back as undefined).
  const pendingFramesRef = useRef(0);

  useEffect(() => {
    const id = setInterval(() => {
      if (!reversingRef.current) return;
      pendingFramesRef.current += FRAMES_PER_STEP_AT_1X * reverseSpeedRef.current;
      const step = Math.floor(pendingFramesRef.current);
      if (step < 1) return;
      pendingFramesRef.current -= step;
      setReplayIndex((i) => {
        const next = Math.max(0, (i ?? history.current.length - 1) - step);
        if (next === 0) setReversing(false); // hit the start of what we've buffered
        return next;
      });
    }, REVERSE_STEP_MS);
    return () => clearInterval(id);
  }, [history]);

  const replaying = replayIndex !== null;
  const atOldestFrame = replayIndex === 0;
  const displayState = replaying ? history.current[replayIndex] : state;

  const toggleReverse = () => {
    if (reversing) {
      setReversing(false); // freeze here so it can be read
    } else if (!atOldestFrame) {
      pendingFramesRef.current = 0;
      setReplayIndex((i) => i ?? history.current.length - 1);
      setReversing(true);
    }
  };

  const goLive = () => {
    setReversing(false);
    setReplayIndex(null);
  };

  const teamColors = useMemo(
    () => Object.fromEntries((state?.cars ?? []).map((car) => [car.team, car.color])),
    [state?.cars],
  );

  let hint = "";
  if (!connected) hint = "Waiting for the race server. Start it with: python run.py";
  else if (state && !state.started) hint = "Type  start  in the terminal to begin the race";
  else if (state?.over) hint = "Race over. Type  restart  in the terminal for a new race";
  else if (state && !state.running) hint = "Paused: read the decisions, then press play";

  // One button: start the race, pause it, or play it again.
  const playCommand = !state?.started ? "start" : state.running ? "pause" : "resume";

  return (
    <div className="flex h-screen flex-col gap-3 bg-neutral-950 p-3 text-white">
      <header className="flex flex-wrap items-center gap-x-6 gap-y-2 rounded-xl border border-white/10 bg-neutral-900/70 px-5 py-3">
        <div className="mr-auto">
          <h1 className="text-xl font-black tracking-tight">F1 Strategy Agents · Silverstone</h1>
          <p className="text-sm text-neutral-400">
            12 AI agents race: in each of 4 teams a strategist plans the tyre stops and 2 drivers report back. Watch
            them change each other&apos;s decisions.
          </p>
          {hint && <p className="mt-1 text-sm font-semibold text-amber-300">{hint}</p>}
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
        <div className="flex items-center gap-1.5">
          <button
            onClick={() => sendCommand(playCommand)}
            disabled={!connected || state?.over || replaying}
            title={replaying ? "Go live first — this controls the live race, not the replay" : undefined}
            className="mr-3 w-28 rounded-lg bg-emerald-600 px-4 py-2 text-base font-black text-white transition hover:bg-emerald-500 disabled:opacity-40"
          >
            {playCommand === "pause" ? "❚❚ Pause" : "▶ Play"}
          </button>
          <span className="mr-1 text-xs font-semibold uppercase text-neutral-400">Speed</span>
          {SPEEDS.map((speed) => (
            <button
              key={speed}
              onClick={() => sendCommand(`speed ${speed}`)}
              disabled={!connected}
              className={`rounded-lg px-4 py-2 text-base font-black transition ${
                state?.speed === speed ? "bg-red-600 text-white" : "bg-white/10 text-neutral-200 hover:bg-white/20"
              } disabled:opacity-40`}
            >
              ×{speed}
            </button>
          ))}
          <span className="ml-3 mr-1 text-xs font-semibold uppercase text-neutral-400">Rewind</span>
          {REVERSE_SPEEDS.map((speed) => (
            <button
              key={speed}
              onClick={() => setReverseSpeed(speed)}
              disabled={!connected}
              className={`rounded-lg px-3 py-2 text-sm font-black transition ${
                reverseSpeed === speed ? "bg-amber-500 text-black" : "bg-white/10 text-neutral-200 hover:bg-white/20"
              } disabled:opacity-40`}
            >
              ×{speed}
            </button>
          ))}
          <button
            onClick={toggleReverse}
            disabled={!connected || history.current.length < 2 || (atOldestFrame && !reversing)}
            title={
              atOldestFrame && !reversing
                ? "Reached the start of what's buffered — can't rewind further"
                : "Rewind the track view to see what just happened"
            }
            className={`rounded-lg px-4 py-2 text-base font-black transition ${
              reversing ? "bg-amber-500 text-black" : "bg-white/10 text-neutral-200 hover:bg-white/20"
            } disabled:opacity-40`}
          >
            {reversing ? "⏸ Hold" : atOldestFrame ? "⏪ Start of buffer" : "⏪ Reverse"}
          </button>
          {replaying && (
            <button
              onClick={goLive}
              className="rounded-lg bg-red-600 px-4 py-2 text-base font-black text-white transition hover:bg-red-500"
            >
              🔴 Go Live
            </button>
          )}
        </div>
      </header>

      <main className="grid min-h-0 flex-1 grid-cols-[360px_1fr_460px] gap-3">
        <TimingTower cars={state?.cars ?? []} />
        {track && displayState ? (
          <TrackMap track={track} state={displayState} replaying={replaying} />
        ) : (
          <section className="flex items-center justify-center rounded-xl border border-white/10 text-neutral-500">
            Loading the track…
          </section>
        )}
        <RadioFeed feed={feed} teamColors={teamColors} />
      </main>
    </div>
  );
}
