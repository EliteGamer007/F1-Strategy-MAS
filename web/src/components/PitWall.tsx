import { Car, RaceState, Stop, TYRE_COLORS } from "@/lib/race";

export const setups: Record<string, string> = {
  standard: "Standard",
  protect: "Tyre saving · 14% less wear",
  attack: "Push pace · 16% more wear",
  cold: "Slow warm-up · 2× out-lap loss",
  slow: "Slow crew · +2 s per stop",
  scrubbed: "No spare hard",
};

function stint([lap, tyre]: Stop) {
  return "L" + lap + " " + tyre[0] + tyre.slice(1).toLowerCase();
}

export default function PitWall({ state, driver }: { state: RaceState; driver: string }) {
  const car = state.cars.find(c => c.code === driver);
  const view = state.pitwall?.[driver];
  if (!car || !view) return null;
  const active = car.state === "RUNNING";
  const changed = stint(view.reference) !== stint(view.grid);
  const { mean, low, high, heavy } = state.outlook;
  const entries = Object.entries(view.stock) as [Car["tyre"], number][];
  const stops = view.stops.map(stint).join(" · ");
  const label = "text-[10px] tracking-wider text-neutral-400 uppercase font-semibold";
  const value = "block text-sm font-bold leading-6 tabular-nums";
  return (
    <section aria-label="Driver strategy" className="shrink-0 text-xs text-neutral-300 rounded-lg border border-white/10 bg-neutral-900">
      <div className="grid grid-cols-2 gap-x-4 gap-y-3 px-4 py-3 sm:grid-cols-3 lg:grid-cols-6">
        <div className="border-l-[3px] pl-3" style={{ borderColor: car.color }}>
          <h2 className={label}>{driver} · {car.team}</h2>
          <div className={value}>{active ? car.plan : car.in_pit ? "In pit lane" : car.state === "OUT" ? "Retired" : "Finished P" + car.position}</div>
          <div>{setups[state.profiles[car.team]].split(" · ")[0]} · {state.track_c}°C</div>
        </div>
        <div>
          <div className={label}>Opening plan</div>
          <span className={value + (changed ? " text-amber-300" : "")}>{stint(view.grid)}</span>
          <span>32°C standard · {stint(view.reference)}</span>
        </div>
        <div>
          <div className={label}>Pit loss now</div>
          <span className={value}>{view.loss === null ? "Window closed" : view.loss.toFixed(1) + " s"}</span>
          <span>{view.service.toFixed(1)} s service · {view.queue.toFixed(1)} s queue</span>
        </div>
        <div>
          <div className={label}>Rejoin estimate</div>
          <span className={value}>{view.loss === null ? "—" : !state.started ? "Awaiting timing" : state.flag !== "GREEN" ? "Under caution" :
            view.traffic ? "Behind " + view.traffic + " · +" + view.penalty + " s" : "No close car projected"}</span>
          <span>{view.warmup === null ? "No planned out-lap" : "+" + view.warmup.toFixed(2) + " s warm-up on plan"}</span>
        </div>
        <div>
          <div className={label}>Estimated wear</div>
          <span className={value}>{view.wear}% · {car.tyre.toLowerCase()}</span>
          <span>{active && view.lap < state.total_laps
            ? view.pace != null ? view.pace.toFixed(2) + " s projected pace" : "Awaiting clean laps"
            : "End of stint"}</span>
        </div>
        <div>
          <div className={label}>Spare sets</div>
          <div className="flex flex-wrap gap-x-2 text-sm font-bold leading-6 tabular-nums">
            {entries.map(([tyre, count]) => (
              <span key={tyre} title={tyre} aria-label={tyre + " " + count} className={count === 0 ? "opacity-50" : ""}>
                <span style={{ color: TYRE_COLORS[tyre] }}>{tyre[0]}</span>{count}
              </span>
            ))}
          </div>
          <span>{stops || "No stops yet"}</span>
        </div>
      </div>
      {(state.rain.level > 0 || high > 0) && state.lap < state.total_laps && (
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-sky-300/20 bg-sky-400/5 px-4 py-2 tabular-nums text-sky-100">
          <b>Lap {state.lap + 1} wetness · {mean}%</b>
          <div className="relative h-1.5 w-32 rounded-full bg-neutral-700" aria-hidden="true">
            <div className="absolute h-full rounded-full bg-sky-400/60" style={{ left: low + "%", width: (high - low) + "%" }} />
            <div className="absolute -top-1 h-3.5 w-0.5 bg-white" style={{ left: mean + "%" }} />
          </div>
          <span>{low === high ? "Single estimate" : "10th–90th percentile · " + low + "–" + high + "%"}</span>
          <span>{heavy}% chance of reaching 55% wetness</span>
          <span className="text-neutral-400">Simulated radar</span>
        </div>
      )}
    </section>
  );
}
