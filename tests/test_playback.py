"""Playback records must come from real engine decisions and tyre changes."""
from tools.export_playback import record, encode
from sim.model import DATA
import json


def test_suzuka_playback_is_repeatable_and_matches_the_saved_trial():
    run = record("suzuka", 42, "mixed")
    assert encode(run) == encode(record("suzuka", 42, "mixed"))
    saved = next(row for row in json.loads((DATA / "circuit_trials.json").read_text())
                 if (row["seed"], row["circuit"], row["case"]) == (42, "suzuka", "mixed"))
    assert run["results"] == saved["results"]
    ticks = [f[0] for f in run["frames"]]
    assert ticks == sorted(set(ticks)) and ticks[0] == 0
    assert all(b - a <= 10 for a, b in zip(ticks, ticks[1:]))
    assert all(e["tick"] in ticks for e in run["events"])
    assert all(len(f[4]) == len(run["drivers"]) == 8 for f in run["frames"])
    assert any(e["type"] == "decision" and e["driver"] == "RUS" and e["cause"] == "weather"
               for e in run["events"])
    assert any(c[3] == 1 for f in run["frames"] for c in f[4])
    assert all(c[3] == 2 for c in run["frames"][-1][4])
