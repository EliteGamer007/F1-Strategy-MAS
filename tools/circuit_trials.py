"""Run a fixed, paired sprint programme on every track. No internet calls."""
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from time import perf_counter

from sim.circuits import circuits
from sim.model import DATA
from sim.race import Race
from sim.search import tyre_rule_met


CASES = ("standard", "heat", "vsc", "shower", "single", "mixed", "point")
SEEDS = (1, 7, 42)


def trial(key, scenario, seed=42):
    race = Race(seed, circuit=key, track_c=52 if scenario == "heat" else 32)
    if scenario in ("point", "single"):
        # Same seed and lap triggers. The simulated clock can diverge as strategy changes.
        race.planning_weather = race.rain_forecast
    race.start()
    events = set()
    for _ in range(30000):
        lap = race.lap
        if lap not in events:
            events.add(lap)
            if scenario == "vsc" and lap == 4:
                race.deploy_vsc()
            if scenario in ("shower", "single", "mixed", "point"):
                if lap == 4:
                    race.start_rain(mixed=scenario in ("mixed", "point"))
                elif lap == 11:
                    race.stop_rain()
        race.step()
        if race.over:
            break
    assert race.over, (key, scenario)
    output = {}
    winner = race.cars[race.standings()[0]["code"]]
    assert winner.laps_done == race.total_laps and winner.name + " wins!" in race.summary()
    for row in race.standings():
        car = race.cars[row["code"]]
        assert car.state == "FINISHED" and tyre_rule_met(car.used)
        assert car.stops == len(car.pit_log) and min(car.stock.values()) >= 0
        assert not car.in_pit
        assert car.finish_time >= winner.finish_time
        assert car.laps_done == int(car.dist / race.track.length)
        assert min(x["time"] for x in car.history) > race.model.base * 0.65
        output[car.code] = {"position": row["position"], "time": round(car.finish_time, 3),
                            "laps": car.laps_done, "fitted": [(s["lap"], s["tyre"]) for s in car.pit_log]}
    assert len(output) == 8
    causes = Counter(item.cause for item in race.board.feed if hasattr(item, "cause"))
    return {"circuit": key, "case": scenario, "seed": seed, "changes": dict(causes), "results": output}


def run_circuit(key):
    return [trial(key, case, seed) for seed in SEEDS for case in CASES]


def main():
    start = perf_counter()
    records = []
    # Deliberately small offline worker pool, never started by the API.
    with ProcessPoolExecutor(max_workers=4) as pool:
        for batch in pool.map(run_circuit, circuits()):
            records.extend(batch)
            print(batch[0]["circuit"], len(records), "complete", flush=True)
    (DATA / "circuit_trials.json").write_text(json.dumps(records, separators=(",", ":")) + "\n")
    print(len(records), "simulations in", round(perf_counter() - start, 1), "seconds")


if __name__ == "__main__":
    main()
