"""Cross-circuit regressions. No FastF1 or network required."""
import math

import pytest

from server.engine import Engine
from sim.race import Race
from sim.circuits import circuits
from sim.forecast import outlook
from sim.search import tyre_rule_met
from tools.validate_events import evaluate_pace


@pytest.mark.parametrize("key", list(circuits()))
def test_circuit_geometry_and_planner(key):
    r = Race(42, circuit=key)
    t = r.track
    assert 3000 < t.length < 7500
    assert 0 < t.pit_box < t.pit_exit < t.pit_entry < t.length
    assert t.in_pit_zone(t.pit_box) and t.in_pit_zone(t.pit_entry + 10)
    assert not t.in_pit_zone(t.length / 2)
    assert len(t.to_json()["corners"]) >= 10
    assert all(math.isfinite(x) for point in t.to_json()["pit_lane"] for x in point)
    assert 12 < r.stop_loss(3) < 35
    info = circuits()[key]
    assert 0 < info["sc"] < info["pit"] and 0 < info["vsc"] < info["pit"]
    assert info["turns"] >= 10 and len(info["outline"].split()) > 60
    assert abs(info["length"] - t.length) < 1
    assert r.model.base == circuits()[key]["pace"]
    c = r.cars["RUS"]
    st = r.strategists[c.team]
    assert st.best_plan(c).cost == pytest.approx(st.best_plan(c, False).cost)
    r.start()
    r.deploy_vsc()
    assert r.stop_loss(r.lap, c) == info["vsc"]
    r.deploy_safety_car()
    assert r.stop_loss(r.lap, c) == info["sc"]


def test_monaco_finish_with_real_box_traversal():
    r = Race(7, circuit="monaco")
    r.start()
    for _ in range(15000):
        r.step()
        if r.over:
            break
    assert r.over
    for c in r.cars.values():
        assert c.stops >= 1 and len(c.pit_log) == c.stops
        assert c.state == "FINISHED" and tyre_rule_met(c.used)


def test_ensemble_prices_crossover_and_is_normalised():
    r = Race()
    cloud = outlook(0.35, 3)
    assert sum(p for _, p in cloud.samples) == pytest.approx(1)
    assert 0 <= cloud.low < cloud.mean < cloud.high <= 1
    assert r.model.rain_penalty("INTER", cloud) > r.model.rain_penalty("INTER", cloud.mean)
    assert r.model.rain_penalty("MEDIUM", cloud) == pytest.approx(12 * cloud.mean)
    assert outlook(0.95, 15).high <= 1
    r.start_rain()
    r.rain = r.rain_target = 0.4
    st = r.strategists["Mercedes"]
    car = r.cars["RUS"]
    assert st.best_plan(car).cost == pytest.approx(st.best_plan(car, False).cost)
    assert st.best_plan(car).cost != pytest.approx(st.best_plan(car, forecast=r.rain_forecast).cost)


def test_restart_circuit_is_validated_and_resets_maps():
    e = Engine()
    old = e.hello()["track"]
    assert "New race" in e.command("restart 7 standard 42 standard attack standard slow spa")
    assert e.state()["circuit"] == "spa"
    assert e.hello()["track"] != old
    assert "Usage" in e.command("restart 7 standard 42 standard attack standard slow unknown")
    assert e.state()["circuit"] == "spa"
    e.command("restart")
    assert e.state()["circuit"] == "spa"
    assert e.hello()["circuit_info"]["spa"]["name"] == "Spa-Francorchamps"
    e.command("start")
    e.command("rain start")
    assert e.state()["outlook"]["high"] > e.state()["outlook"]["low"]
    assert "forecast" in e.command("plan HAM").lower()


def test_strict_race_holdout_and_identical_scoring_samples():
    report = evaluate_pace()
    assert not set(report["training"]) & set(report["events"])
    assert {"silverstone-2025", "melbourne-2025", "yas-2025", "mexico-2025"} <= set(report["events"])
    assert report["all"]["laps"] == sum(x["laps"] for x in report["events"].values())
    assert report["all"]["laps"] > 2000
    assert report["all"]["forecast"] < report["all"]["flat"]
    assert report["wet"]["laps"] > 100


def test_changing_shower_can_flip_the_stop_compared_with_single_path():
    e = Engine(42)
    e.command("start")
    assert "changing" in e.command("rain mixed").lower()
    r = e.race
    r.rain = r.rain_target
    for car in r.cars.values():
        car.laps_done = car.age = 5
        car.dist = 5 * r.track.length + 10
    st = r.strategists["Mercedes"]
    car = r.cars["RUS"]
    assert st.best_plan(car).stops[0] == (6, "WET")
    assert st.best_plan(car, forecast=r.rain_forecast).stops[0] == (6, "INTER")
    assert "Single path" in e.command("plan RUS")
    assert "studies" not in e.state() and "lab" not in e.state()


def test_public_pace_rejects_the_lap_it_is_forecasting():
    from sim.pace import project
    with pytest.raises(ValueError):
        project([(1, 82), (2, 83)], 0.1, 2)


def test_fresh_confirmation_is_separate_from_development():
    import json
    from sim.model import DATA
    from tools.confirm_pace import EVENTS
    from tools.validate_events import TEST, TRAIN
    report = json.loads((DATA / "confirmation.json").read_text())
    assert not set(EVENTS) & set(TRAIN + TEST)
    assert report["all"]["laps"] == sum(record["laps"] for record in report["events"].values())
    assert report["all"]["laps"] > 1500


def test_rejoin_prediction_is_blind_to_future_laps():
    from tools.replay_windows import predict
    us = [(2, 80.1), (3, 80.1), (4, 80.1)]
    them = [(2, 81.1), (3, 81.1), (4, 81.1)]
    assert predict(us, them, 20.0, 21.0, 0, 0) == pytest.approx(1.0)
    assert predict(us, us, 19.0, 21.0, 0, 0) == pytest.approx(-2.0)
    with pytest.raises(ValueError):
        predict(us, them + [(5, 79)], 20.0, 21.0, 0, 0)


def test_pit_cycle_checks_use_distinct_races_and_real_stops():
    from tools.replay_windows import evaluate
    result = evaluate()
    assert result["all"]["stops"] >= 10
    assert result["all"]["pairs"] >= result["all"]["stops"]
    assert result["all"]["pairs"] == sum(row["pairs"] for row in result["events"].values())
    assert 0 <= result["all"]["correct"] <= result["all"]["pairs"]


def test_online_estimate_requires_ordered_timing():
    from sim.pace import project
    with pytest.raises(ValueError):
        project([(3, 79), (2, 80)], 0.1, 3)


def test_crossing_waits_for_follow_gap_and_never_counts_twice():
    race = Race(1, circuit="melbourne", track_c=52)
    race.start()
    for _ in range(13000):
        race.step()
        for car in race.cars.values():
            assert car.laps_done == max(0, math.floor(car.dist / race.track.length))
        if race.over:
            break
    assert race.over
    assert all(c.laps_done == 20 for c in race.cars.values())
    assert race.cars[race.standings()[0]["code"]].name + " wins!" in race.summary()


@pytest.mark.parametrize("preset", ["mixed", "shower", "vsc"])
def test_scheduled_grid_runs_the_same_controls_as_manual(preset):
    engine = Engine()
    assert "New race" in engine.command(f"restart 42 {preset} 32 standard standard standard standard suzuka")
    race = engine.race
    race.start()
    for _ in range(3000):
        race.step()
        if race.lap == 4:
            break
    assert not race.raining and race.flag == "GREEN"
    race.step()
    if preset == "vsc":
        assert race.flag == "VSC"
    else:
        assert race.rain_target == 0.4 if preset == "mixed" else race.rain_target >= 0.6


def test_fixed_weather_experiment_changes_only_one_team():
    from tools.team_trials import setup
    a, b = (setup("silverstone", 503, adaptive) for adaptive in (True, False))
    for race in (a, b):
        race.start_rain(mixed=True)
        race.update_rain()
        assert race.strategists["McLaren"].forecast(4) == race.planning_weather(4)
    assert a.strategists["Mercedes"].forecast(4) != b.strategists["Mercedes"].forecast(4)
    assert a.rain == b.rain


def test_grid_and_starting_tyre_experiments_are_repeatable_and_independent():
    engine = Engine()
    normal = [row["code"] for row in engine.race.standings()]
    base = "restart 32 standard 32 standard standard standard standard monza "
    for order in ("reverse", "shuffle"):
        assert "New race" in engine.command(base + order + " SSHHMMMS")
        grid = [row["code"] for row in engine.race.standings()]
        if order == "reverse":
            assert grid == normal[::-1]
        assert grid != normal
        assert engine.state()["grid"] == order
        assert engine.state()["starters"]["ANT"] == "SOFT"
        assert engine.race.cars["ANT"].used == {"SOFT"}
        assert engine.race.cars["HAM"].tyre == "HARD"
        engine.command("restart")
        assert grid == [row["code"] for row in engine.race.standings()]
        assert engine.race.cars["HAM"].tyre == "HARD"
    prior = engine.race
    for bad in ("random default", "normal WS", "normal HHXXHHHH"):
        assert "Usage" in engine.command(base + bad)
        assert engine.race is prior
    assert "New race" in engine.command(base + "normal default")
    assert normal == [row["code"] for row in engine.race.standings()]
    assert engine.race.cars["NOR"].tyre == "HARD"


def test_complete_recorded_matrix_and_lean_live_updates():
    import json
    from sim.model import DATA
    from tools.circuit_trials import CASES, SEEDS
    raw = json.loads((DATA / "circuit_trials.json").read_text())
    expected = {(key, seed, case) for key in circuits() for seed in SEEDS for case in CASES}
    assert len(circuits()) == 24
    assert len(expected) == len(raw)
    assert {(r["circuit"], r["seed"], r["case"]) for r in raw} == expected
    for run in raw:
        finish = sorted(run["results"].values(), key=lambda x: x["position"])
        assert [c["position"] for c in finish] == list(range(1, 9))
        assert all(c["time"] >= finish[0]["time"] for c in finish)
        assert finish == sorted(finish, key=lambda c: (-c["laps"], c["time"]))
    engine = Engine()
    payload = engine.hello()
    assert len(payload["lab"]["circuit_trials"]) == len(raw)
    assert "records" not in payload["lab"]["rejoin_validation"]
    assert "records" not in payload["lab"]["team_trials"]
    assert "lab" not in engine.state() and "circuit_info" not in engine.state()
    assert len(json.dumps(engine.state())) < 15000


def test_saved_weather_pairs_keep_identical_external_conditions():
    import json
    from sim.model import DATA
    report = json.loads((DATA / "team_trials.json").read_text())
    rows = report["records"]
    assert {item["circuit"] for item in rows} == set(circuits())
    assert len({item["seed"] for item in rows}) == len(rows)
    assert len({tuple(r["trace"]) for r in rows}) == len(rows)
    for item in rows:
        assert item["trace"][0] == 0.4 and item["trace"][-1] == 0
        for field in ("single", "adaptive"):
            assert {d["code"] for d in item[field]} == {"RUS", "ANT"}
        assert item["saved"] == pytest.approx(
            sum(c["time"] for c in item["single"]) / 2 - sum(c["time"] for c in item["adaptive"]) / 2,
            abs=0.0001)


def test_live_scheduled_shower_matches_saved_suzuka_run():
    import json
    from sim.model import DATA
    trials = json.loads((DATA / "circuit_trials.json").read_text())
    record = next(t for t in trials if t["circuit"] == "suzuka" and t["case"] == "mixed" and t["seed"] == 42)
    r = Race(42, circuit="suzuka", scenario="mixed")
    r.start()
    for _ in range(30000):
        r.step()
        if r.over:
            break
    assert r.over
    for code, car in r.cars.items():
        assert record["results"][code]["time"] == round(car.finish_time, 3)
        assert record["results"][code]["fitted"] == [[s["lap"], s["tyre"]] for s in car.pit_log]
