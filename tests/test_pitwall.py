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
