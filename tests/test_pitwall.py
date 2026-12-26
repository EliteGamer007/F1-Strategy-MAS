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
