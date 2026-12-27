"""Pit-wall rules and matched inputs. All fixtures use the local sprint."""
import math

import pytest

from server.engine import Engine
from sim.race import Race
from sim.search import tyre_rule_met


def test_shared_timing_point_and_start_grid():
    r = Race()
    a, b = r.cars["RUS"], r.cars["VER"]
    assert r.strategists[a.team].start_state(a).lap == 1
    a.checkpoints = {10: 8.2, 11: 9.0}
    b.checkpoints = {10: 9.7}
    assert r.gap_between(a, b) == pytest.approx(1.5)
    assert r.gap_between(b, a) == pytest.approx(-1.5)


@pytest.mark.parametrize("temp,profile,rain,sc", [(15, "standard", 0, False), (52, "scrubbed", 0, False),
                                                  (35, "protect", 0.75, False), (30, "slow", 0, True)])
def test_planner_matches_uniform_cost_and_can_keep_optimum(temp, profile, rain, sc):
    r = Race(track_c=temp, profiles={"Mercedes": profile})
    c = r.cars["RUS"]
    c.laps_done = c.age = 6
    c.dist = 6 * r.track.length
    r.rain = r.rain_target = rain
    if sc:
        r.deploy_safety_car()
    st = r.strategists[c.team]
    best = st.best_plan(c)
    assert best.cost == pytest.approx(st.best_plan(c, False).cost)
    assert best.cost == pytest.approx(st.cost_keeping(c, best.stops[0]))
    if profile == "scrubbed":
        assert all(t != "HARD" for _, t in best.stops)
        assert math.isinf(st.cost_keeping(c, (7, "HARD")))
    c.used.add("MEDIUM")
    assert math.isfinite(st.cost_keeping(c, None))


def test_team_setup_is_local_and_warmup_is_one_lap():
    cold = Race(track_c=15, profiles={"Mercedes": "slow"})
    normal = Race(track_c=32)
    for code in ["RUS", "LEC"]:
        c = cold.cars[code]
        delta = cold.stop_loss(3, c) - normal.stop_loss(3, normal.cars[code])
        assert delta == (2 if c.team == "Mercedes" else 0)
    model = cold.team_models["Mercedes"]
    assert model.warmup("HARD") > model.warmup("SOFT") > 0
    assert model.lap_time("HARD", 1, 5) > normal.team_models["Mercedes"].lap_time("HARD", 1, 5)
    assert model.lap_time("HARD", 2, 6) < normal.team_models["Mercedes"].lap_time("HARD", 2, 6)


def test_traffic_prices_only_the_rejoin_at_risk():
    r = Race()
    a, b = r.cars["ANT"], r.cars["LEC"]
    a.dist, b.dist = 5000, 3700
    a.checkpoints, b.checkpoints = {37: 40.0}, {37: 60.6}
    st = r.strategists[a.team]
    assert st.rejoin(a, 1).behind == "LEC"
    blocked = st.cost_keeping(a, (1, "HARD"))
    b.checkpoints[37] += 2
    assert st.rejoin(a, 1).behind is None
    assert blocked - st.cost_keeping(a, (1, "HARD")) == pytest.approx(r.model.traffic_penalty)


def test_reverse_acknowledged_wet_call_until_commit_line():
    r = Race()
    car = r.cars["LEC"]
    st = r.strategists[car.team]
    for dist, expected in [(r.pit_entry_m - 10, "WET"), (200, None)]:
        car.dist = dist
        car.pit_tyre = "WET"
        st.plan[car.code] = (1, "WET")
        st.called_in[car.code] = 1
        st.replan(car, "Clear skies", "weather")
        assert car.pit_tyre == expected
    assert not any("inf s" in getattr(row, "detail", "") for row in r.board.feed)


def test_neutralisation_cancels_passes_and_releases_to_green():
    e = Engine()
    e.command("start")
    r = e.race
    c = r.cars["LEC"]
    c.passing = {"rival": "ANT", "corner": 1}
    e.command("vsc")
    assert c.passing is None and r.flag == "VSC"
    assert 10 < r.stop_loss(1) < 21
    assert r.stop_loss(3) == 21
    for _ in range(2000):
        r.step()
        if r.flag == "GREEN":
            break
    assert r.flag == "GREEN"
    # Drivers already in the box should not request another stop.
    c = r.cars["HAM"]
    assert c.state == "RUNNING" and not c.pit_tyre
    e.command("vsc")
    r.step()
    assert r.vsc_count == 2
    assert sum("Virtual safety car" in getattr(i, "text", "") and getattr(i, "sender", "") == c.name
               for i in r.board.feed) == 2
    r.deploy_safety_car()
    assert r.stop_loss(r.lap) == 10


def test_restart_profiles_and_pitwall_readout():
    e = Engine()
    assert e.command("restart 9 standard 47 protect standard slow scrubbed").startswith("New race")
    assert e.state()["track_c"] == 47
    assert e.state()["profiles"]["Mercedes"] == "scrubbed"
    assert e.state()["pitwall"]["RUS"]["stock"]["HARD"] == 0
    assert "Box" in e.command("plan RUS")
    for cmd in ["restart 3 standard 80", "restart 4 standard 20 bogus", "restart 3 standard 20 slow slow slow bad"]:
        assert "Usage" in e.command(cmd)
        assert e.seed == 9
    e.command("restart")
    assert e.state()["track_c"] == 47
    assert e.state()["profiles"]["Mercedes"] == "scrubbed"


def test_rival_belief_changes_the_move_with_our_car_held_fixed():
    r = Race(1)
    a, b = r.cars["RUS"], r.cars["VER"]
    st = r.strategists[a.team]
    for c in (a, b):
        c.laps_done = c.age = 6
        c.dist = 6 * r.track.length + 20
    a.checkpoints, b.checkpoints = {1: 5}, {1: 4}
    assert st.plan["RUS"] == (8, "MEDIUM")
    st.belief["VER"] = {"NORMAL": 1}
    st.duel(a, b, False, "Fixture")
    assert st.plan["RUS"] == (8, "MEDIUM")
    st.belief["VER"] = {"HIGH": 1}
    st.duel(a, b, False, "Fixture")
    assert st.plan["RUS"] == (7, "MEDIUM")
    assert "position risk" in r.board.feed[-1].detail
    st.change_plan(a, (9, "WET"), "Rain", "weather", "Track wet")
    assert "RUS" not in st.moves
    assert any("superseded" in getattr(item, "text", "") for item in r.board.feed)


def test_hot_track_team_specific_stock_changes_opening_plan():
    r = Race(track_c=52, profiles={"Mercedes": "scrubbed"})
    for code in ("RUS", "ANT"):
        assert r.strategists["Mercedes"].plan[code][1] != "HARD"
    assert r.strategists["Red Bull"].plan["VER"] == (5, "HARD")
    assert r.strategists["Red Bull"].reference["VER"] == (8, "MEDIUM")


def test_intermediate_window_and_dry_run_to_finish():
    r = Race()
    a = r.cars["RUS"]
    st = r.strategists[a.team]
    r.rain = r.rain_target = 0.35
    assert st.best_plan(a).stops[0][1] == "INTER"
    assert tyre_rule_met({"INTER"})
    a.stock["INTER"] = 0
    assert all(t != "INTER" for _, t in st.best_plan(a).stops)
    r.rain = r.rain_target = 0
    assert math.isinf(st.cost_keeping(a, (1, "WET")))


def test_actual_crew_service_stock_and_seeded_lap_noise():
    r = Race(42, profiles={"Mercedes": "slow"})
    a = r.cars["RUS"]
    before = dict(a.stock)
    r.start()
    for _ in range(9000):
        r.step()
        if a.stops:
            break
    assert a.pit_log[0]["service"] == 4.5
    assert a.stock[a.tyre] == before[a.tyre] - 1
    assert sum(before.values()) - sum(a.stock.values()) == 1
    other = Race(42)
    assert r.lap_noise == other.lap_noise
    r.start_rain()
    other.start_rain()
    assert r.rain_target == other.rain_target


def test_weather_updates_between_labels_and_forecast_settles():
    r = Race()
    r.start_rain()
    car = r.cars["ANT"]
    car.lap_target += 0.3  # previous defence must not be erased
    r.rain_target = 0.35
    for _ in range(130):
        r.update_rain()
    assert car.lap_target == pytest.approx(r.target_lap_time(car, 1) + 0.3)
    assert r.rain_forecast(20) == pytest.approx(0.35, abs=0.051)
    r.stop_rain()
    assert r.rain_forecast(3) == 0


def test_incomplete_stop_is_not_shown_as_fitted():
    r = Race()
    c = r.cars["ANT"]
    c.pit_log.append({"lap": 1, "tyre": "HARD"})
    assert not r.strategists[c.team].readout(c)["stops"]


def test_plan_reports_no_spares_and_weather_sensitivity():
    engine = Engine()
    c = engine.race.cars["RUS"]
    c.used.add("MEDIUM")
    c.stock = dict.fromkeys(c.stock, 0)
    assert "No available compound" in engine.command("plan RUS")
    engine.race.start_rain()
    assert "Wetness sensitivity" in engine.command("plan RUS")


def test_drizzle_is_a_stable_intermediate_scenario():
    e = Engine()
    e.command("start")
    assert "drizzle" in e.command("rain damp")
    r = e.race
    for _ in range(650):
        r.step()
    assert r.rain == pytest.approx(0.35)
    assert r.strategists["Mercedes"].plan["RUS"][1] == "INTER"
    for _ in range(3500):
        r.step()
        if any(c.tyre == "INTER" for c in r.cars.values()):
            break
    assert any(c.tyre == "INTER" for c in r.cars.values())
    e.command("rain stop")
    assert r.rain_target == 0


def test_recorded_scenarios_are_sent_on_reset_only():
    engine = Engine()
    studies = engine.hello()["studies"]
    assert [item["seed"] for item in studies if item["case"] == "hot"] == [1, 7, 42]
    assert len(studies) == 51
    assert len([item for item in studies if item["case"] == "no_red_bull_duels"]) == 12
    assert len([item for item in studies if item["seed"] in (1, 7, 42)]) == 33
    assert "studies" not in engine.state()
    assert not engine.race.started
    hot = next(x for x in studies if x["case"] == "hot" and x["seed"] == 42)
    assert hot["results"]["RUS"] == {"position": 3, "fitted": [[5, "HARD"]]}
