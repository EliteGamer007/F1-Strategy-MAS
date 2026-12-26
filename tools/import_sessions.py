"""One-off import from a local offline FastF1 cache and existing track CSVs.

python -m tools.import_sessions --cache PATH --layouts PATH
The finished application needs neither FastF1 nor the original directories.
"""
import argparse
import logging
from pathlib import Path

import numpy as np
import pandas as pd

from sim.model import DATA

SESSIONS = {
    "monaco-2023": (2023, 6, "Monaco Grand Prix"),
    "monza-2023": (2023, 14, "Italian Grand Prix"),
    "yas-2024": (2024, 24, "Abu Dhabi Grand Prix"),
    "melbourne-2025": (2025, 1, "Australian Grand Prix"),
    "silverstone-2025": (2025, 12, "British Grand Prix"),
    "mexico-2025": (2025, 20, "Mexico City Grand Prix"),
    "yas-2025": (2025, 24, "Abu Dhabi Grand Prix"),
    "melbourne-2026": (2026, 1, "Australian Grand Prix"),
    "shanghai-2026": (2026, 2, "Chinese Grand Prix"),
    "miami-2026": (2026, 4, "Miami Grand Prix"),
    "montreal-2026": (2026, 5, "Canadian Grand Prix"),
    "spa-2026": (2026, 10, "Belgian Grand Prix"),
}
LAYOUTS = {
    "monaco": "Monaco_2024", "yas": "Abu Dhabi_2023", "melbourne": "Australian Grand Prix_2025",
    "mexico": "Mexico City Grand Prix_2025", "shanghai": "Chinese Grand Prix_2026",
    "miami": "Miami Grand Prix_2026", "spa": "Belgian Grand Prix_2026",
}


def import_track(directory, circuit, stem):
    path = DATA / "circuits"
    path.mkdir(exist_ok=True)
    points = pd.read_csv(directory / f"{stem}_track_layout.csv")[["x", "y", "distance"]].dropna()
    corners = pd.read_csv(directory / f"{stem}_corners.csv").rename(columns=str.lower)
    if "distance" not in corners:
        # Nearest recorded coordinate on layouts without published corner distances.
        xy = points[["x", "y"]].to_numpy()
        indices = [np.square(xy - p).sum(axis=1).argmin() for p in corners[["x", "y"]].to_numpy()]
        corners["distance"] = points.iloc[indices].distance.to_numpy()
    assert 3000 < points.distance.max() < 7500 and corners.distance.notna().all()
    points.to_csv(path / f"{circuit}_track.csv", index=False, float_format="%.3f")
    corners.to_csv(path / f"{circuit}_corners.csv", index=False, float_format="%.3f")


def timing(session):
    laps = session.laps
    result = pd.DataFrame({
        "driver": laps.Driver, "lap": laps.LapNumber, "time": laps.LapTime.dt.total_seconds(),
        "stint": laps.Stint, "tyre": laps.Compound.replace({"INTERMEDIATE": "INTER"}),
        "age": laps.TyreLife, "inlap": laps.PitInTime.notna(), "outlap": laps.PitOutTime.notna(),
        "green": laps.TrackStatus == "1", "accurate": laps.IsAccurate.eq(True),
    }).dropna(subset=["driver", "lap", "stint", "tyre", "age"])
    result = result[result.tyre.isin(["SOFT", "MEDIUM", "HARD", "INTER", "WET"])].copy()
    for col in ("lap", "age", "stint"):
        result[col] = result[col].astype(int)
    assert len(result) > 400 and not result.duplicated(["driver", "lap"]).any()
    return result.sort_values(["driver", "lap"])


def main():
    import fastf1
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--layouts", type=Path, required=True)
    args = parser.parse_args()
    path = DATA / "history"
    path.mkdir(exist_ok=True)
    for circuit, stem in LAYOUTS.items():
        import_track(args.layouts, circuit, stem)
    fastf1.Cache.enable_cache(str(args.cache.resolve()))
    fastf1.Cache.offline_mode(True)
    logging.disable(logging.WARNING)
    for key, (year, number, expected) in SESSIONS.items():
        session = fastf1.get_session(year, number, "R")
        if session.event.EventName != expected:
            raise ValueError(f"Expected {expected}, got {session.event.EventName}")
        session.load(telemetry=False, weather=False, messages=False)
        frame = timing(session)
        frame.to_csv(path / f"{key}.csv", index=False, float_format="%.3f")
        print(key, len(frame), "timing rows", flush=True)


if __name__ == "__main__":
    main()
