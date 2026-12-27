"""Publish deterministic, read-only pit-wall replays for the telemetry frontend."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import gzip
import json
from pathlib import Path

from sim.circuits import circuits
from sim.messages import DecisionChange
from sim.model import DATA
from sim.race import DT, Race
from tools.circuit_trials import SEEDS

CASES = ("standard", "mixed", "heat", "vsc", "shower")
VERSION = 1


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def geometry(track):
    # Race progress indexes this distance-sampled line. Keep both lanes in the same space.
    def line(start, length, fn, count):
        return [[round(float(z)) for z in fn(start + i * length / count)] for i in range(count + 1)]
    return {"line": line(0, track.length, track.xy, 480),
            "pit": line(track.pit_entry, track.pit_length, track.pit_xy, 50),
            "entry": track.pit_entry / track.length, "span": track.pit_length / track.length}


def record(key, seed, case):
    if case not in CASES or seed not in SEEDS:
        raise ValueError("Unpublished scenario")
    race = Race(seed, circuit=key, scenario="standard" if case == "heat" else case,
                track_c=52 if case == "heat" else 32)
    drivers = list(race.cars)
    code_by_name = {c.name: c.code for c in race.cars.values()}
    frames, events = [], []
    cursor = 0
    grid = {c.code: race.strategists[c.team].grid_plan[c.code] for c in race.cars.values()}

    def capture(tick):
        nonlocal cursor
        for message in race.board.feed[cursor:]:
            item = dict(id=message.id, tick=tick, lap=message.lap, team=message.team)
            if isinstance(message, DecisionChange):
                item.update(type="decision", driver=code_by_name[message.driver], cause=message.cause,
                            before=message.before, after=message.after, because=message.because, detail=message.detail)
            else:
                subject = (code_by_name.get(message.to) or code_by_name.get(message.sender)
                           or message.data.get("pit_entry"))
                item.update(type="radio", sender=message.sender, to=message.to, kind=message.kind,
                            driver=subject, text=message.text)
            events.append(item)
        cursor = len(race.board.feed)
        cars = []
        for car in race.cars.values():
            progress = round(car.dist / race.track.length * 10000)
            status = 2 if car.state == "FINISHED" else int(car.in_pit)
            cars.append([progress, car.tyre[0], car.age, status])
        frames.append([tick, race.lap, race.flag, round(100 * race.rain), cars])

    race.start()
    capture(0)
    for tick in range(1, 30001):
        race.step()
        if tick % 10 == 0 or len(race.board.feed) > cursor or race.over:
            capture(tick)
        if race.over:
            break
    if not race.over:
        raise RuntimeError("Simulation did not finish")
    results = {}
    for row in race.standings():
        car = race.cars[row["code"]]
        results[car.code] = dict(position=row["position"], laps=car.laps_done,
                                 time=round(car.finish_time, 3),
                                 fitted=[[p["lap"], p["tyre"]] for p in car.pit_log])
    return dict(version=VERSION, circuit=key, case=case, seed=seed, tickSeconds=DT, laps=race.total_laps,
                drivers=drivers, grid=grid, track=geometry(race.track),
                frames=frames, events=events, results=results)


def publish(job):
    directory, entry = job
    key, seed, case = entry["circuit"], entry["seed"], entry["case"]
    target = directory / f"{key}-{seed}-{case}.json.gz"
    run = record(key, seed, case)
    if run["results"] != entry["results"]:
        raise ValueError(f"Race differs from recorded trials: {target.name}")
    compressed = gzip.compress(encode(run), compresslevel=6, mtime=0)
    target.write_bytes(compressed)
    return len(compressed)


def index():
    records = json.loads((DATA / "circuit_trials.json").read_text())
    teams = json.loads((DATA / "teams.json").read_text())
    profiles = {key: {k: p[k] for k in ("name", "event", "layout", "turns", "outline", "pit", "stops", "vsc")}
                for key, p in circuits().items()}
    drivers = {d["code"]: dict(name=d["name"], team=t["name"], color=t["color"], start=d["start_tyre"][0])
               for t in teams for d in t["drivers"]}
    summary = {key: {} for key in profiles}
    jobs = []
    for r in records:
        if r["case"] not in CASES:
            continue
        jobs.append(r)
        summary[r["circuit"]].setdefault(str(r["seed"]), {})[r["case"]] = {
            code: [d["position"], [[n, tyre[0]] for n, tyre in d["fitted"]]]
            for code, d in r["results"].items()}
    assert len(jobs) == len(profiles) * len(CASES) * len(SEEDS)
    numbers = {name: json.loads((DATA / f"{name}.json").read_text())
               for name in ("confirmation", "team_trials", "rejoin_validation")}
    for report in numbers.values():
        report.pop("records", None)
    return dict(version=VERSION, circuits=profiles, drivers=drivers, runs=summary, validation=numbers), jobs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=3)
    parser.add_argument("--index-only", action="store_true", help="Only rebuild summaries from existing trials")
    args = parser.parse_args()
    manifest, jobs = index()
    directory = args.out / "runs"
    directory.mkdir(parents=True, exist_ok=True)
    if not args.index_only:
        jobs.sort(key=lambda e: (e["seed"] != 42, e["circuit"] != "miami", e["circuit"], e["case"]))
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            for n, size in enumerate(pool.map(publish, ((directory, job) for job in jobs)), 1):
                if n % 20 == 0 or n == 1:
                    print(n, "of", len(jobs), "last file bytes", size, flush=True)
    (args.out / "index.json").write_bytes(encode(manifest))


if __name__ == "__main__":
    main()
