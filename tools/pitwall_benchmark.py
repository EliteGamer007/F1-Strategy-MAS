"""Reproduce the paired experiment from the MAS root with python -m tools.pitwall_benchmark."""
import json
from collections import Counter
from pathlib import Path

from sim.race import Race
from sim.search import tyre_rule_met


SEEDS = (1, 7, 42)
PAIRED_ONLY = (2, 3, 4, 5, 6, 8, 9, 10, 11)
CASES = {
    "standard": {},
    "cool": {"track_c": 15},
    "hot": {"track_c": 52},
    "no_hard_hot": {"track_c": 52, "profiles": {"Mercedes": "scrubbed"}},
    "push": {"profiles": {"Mercedes": "attack"}},
    "shower": {},
    "drizzle": {},
    "vsc": {},
    "safety_car": {},
    "incidents": {"scenario": "incidents"},
    "no_red_bull_duels": {},
}


def run(seed, case):
    race = Race(seed, **CASES[case])
    if case == "no_red_bull_duels":
        # Only change Red Bull's decision policy. All physics, sensors and other teams stay identical.
        race.strategists["Red Bull"].duel = lambda *args, **kwargs: None
    race.start()
    for step in range(20000):
        if step == 1650:  # 330 simulated seconds
            if case == "vsc":
                race.deploy_vsc()
            elif case == "safety_car":
                race.deploy_safety_car()
            elif case == "drizzle":
                race.start_rain(drizzle=True)
            elif case == "shower":
                race.start_rain()
        if step == 5100 and case == "shower":
            race.stop_rain()
        race.step()
        if race.over:
            break
    assert race.over
    calls = Counter(item.cause for item in race.board.feed if hasattr(item, "cause"))
    assert not any("inf s" in getattr(i, "detail", "") for i in race.board.feed)
    rows = {}
    for row in race.standings():
        c = race.cars[row["code"]]
        assert all(n >= 0 for n in c.stock.values())
        assert c.state == "OUT" or (c.state == "FINISHED" and tyre_rule_met(c.used))
        first = race.strategists[c.team].grid_plan[c.code]
        rows[c.code] = {
            "position": row["position"] if c.state == "FINISHED" else None,
            "time": round(c.finish_time, 3) if c.finish_time is not None else None,
            "opening": first,
            "calls": [(item.lap, item.cause, item.after) for item in race.board.feed
                      if getattr(item, "driver", None) == c.name],
            "fitted": [(p["lap"], p["tyre"]) for p in c.pit_log[:c.stops]],
        }
    return {"seed": seed, "case": case, "revisions": dict(calls), "results": rows}


def main():
    output = []
    for seed in SEEDS + PAIRED_ONLY:
        for case in CASES if seed in SEEDS else ("standard", "no_red_bull_duels"):
            result = run(seed, case)
            output.append(result)
            print(seed, case, result["results"]["RUS"]["fitted"], result["revisions"], flush=True)
    target = Path(__file__).resolve().parents[1] / "docs" / "pitwall-results.json"
    target.write_text("[\n" + ",\n".join(json.dumps(row) for row in output) + "\n]\n", encoding="utf-8")
    print("Saved", target)


if __name__ == "__main__":
    main()
