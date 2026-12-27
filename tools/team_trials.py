"""Matched, fixed-clock showers. Change only the Mercedes weather planner."""
from concurrent.futures import ProcessPoolExecutor
import json
from statistics import mean

from sim.circuits import circuits
from sim.model import DATA
from sim.race import Race, RAIN_DRIFT
from sim.search import tyre_rule_met


class ClockRace(Race):
    """Use the same exogenous weather timeline even if a different car leads."""

    def update_rain(self):
        # Absolute seconds, independent of simulated driver positions.
        tick = int(self.clock // self.model.base)
        if tick != self.weather_tick:
            self.weather_tick = tick
            if tick == 3:
                self.start_rain(mixed=True)
            elif 3 < tick < 10:
                drift = self.weather_rng.uniform(-RAIN_DRIFT, RAIN_DRIFT)
                self.rain_target = min(1.0, max(0.15, self.rain_target + drift))
            elif tick == 10:
                self.stop_rain()
            if 3 <= tick <= 10:
                self.trace.append(round(self.rain_target, 6))
        # Suppress regular leader-lap drift while retaining the same water physics.
        self.rain_lap = self.total_laps
        super().update_rain()


def setup(key, seed, adaptive):
    race = ClockRace(seed, circuit=key)
    race.trace = []
    race.weather_tick = -1
    if not adaptive:
        race.strategists["Mercedes"].forecast = race.rain_forecast
    race.start()
    return race


def pair(item):
    seed, key = item
    records = []
    for adaptive in (False, True):
        race = setup(key, seed, adaptive)
        for _ in range(30000):
            race.step()
            if race.over:
                break
        assert race.over and len(race.trace) == 8
        assert all(c.state == "FINISHED" and tyre_rule_met(c.used) and min(c.stock.values()) >= 0
                   and c.finish_time >= race.cars[race.standings()[0]["code"]].finish_time
                   for c in race.cars.values())
        for row in race.standings():
            car = race.cars[row["code"]]
            if car.team != "Mercedes":
                continue
            assert car.laps_done == race.total_laps
            records.append({"code": car.code, "position": row["position"], "time": round(car.finish_time, 3),
                            "stops": [(s["lap"], s["tyre"]) for s in car.pit_log]})
        if adaptive:
            assert race.trace == trace
        else:
            trace = race.trace
    diff = mean(r["time"] for r in records[:2]) - mean(r["time"] for r in records[2:])
    return dict(circuit=key, seed=seed, trace=trace, single=records[:2], adaptive=records[2:],
                saved=round(diff, 4))


def main():
    with ProcessPoolExecutor(max_workers=2) as pool:
        rows = list(pool.map(pair, enumerate(sorted(circuits()), start=501)))
    output = dict(pairs=len(rows), faster=sum(r["saved"] > 0 for r in rows),
                  slower=sum(r["saved"] < 0 for r in rows),
                  mean_saved=round(mean(r["saved"] for r in rows), 3), records=rows)
    print({k: v for k, v in output.items() if k != "records"})
    (DATA / "team_trials.json").write_text(json.dumps(output, indent=2) + "\n")


if __name__ == "__main__":
    main()
