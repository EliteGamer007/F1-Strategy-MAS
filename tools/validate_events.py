"""Reproducible, out-of-event pace validation on locally imported race timing."""
import json
from statistics import mean, median

import pandas as pd

from sim.model import DATA, TYRES
from sim.pace import project, smooth

TRAIN = ("monza-2023", "monaco-2023", "yas-2024")
TEST = ("melbourne-2025", "silverstone-2025", "mexico-2025", "yas-2025",
        "melbourne-2026", "shanghai-2026", "miami-2026", "spa-2026")


def load(name):
    return pd.read_csv(DATA / "history" / f"{name}.csv").sort_values(["driver", "lap"])


def clean(frame):
    return frame[frame.green & frame.accurate & ~frame.inlap & ~frame.outlap & frame.time.notna() & (frame.lap > 1)]


def runs(frame):
    """Contiguous clean segments only. Never bridge a flagged lap or stop."""
    for (_, _, tyre), group in clean(frame).groupby(["driver", "stint", "tyre"]):
        points = []
        for row in group.itertuples():
            if points and row.lap != points[-1][0] + 1:
                if len(points) >= 4:
                    yield tyre, points
                points = []
            points.append((row.lap, row.time))
        if len(points) >= 4:
            yield tyre, points


def stint_trend(points):
    """Median time change per lap over separated pairs, robust to a slow lap."""
    return median((b - a) / (j - i) for i, a in points for j, b in points if 3 <= j - i <= 12)


def priors():
    slopes = {}
    for event in TRAIN:
        for tyre, points in runs(load(event)):
            if len(points) >= 6:
                slopes.setdefault(tyre, []).append(stint_trend(points))
    # Fuel and wear cannot be identified separately within a stint.
    # Rare compounds shrink toward zero net drift.
    return {tyre: max(-0.12, min(0.12, median(values))) * len(values) / (len(values) + 8)
            for tyre, values in slopes.items()}


def errors(event, prior):
    for tyre, points in runs(load(event)):
        slope = prior.get(tyre, 0)
        flat = mean(t for _, t in points[:3])
        for index in range(3, len(points)):
            lap, actual = points[index]
            before = points[:index]
            recent = mean(t for _, t in before[-3:])
            yield {
                "surface": "dry" if tyre in TYRES else "wet", "compound": tyre,
                "flat": abs(actual - flat), "last": abs(actual - before[-1][1]),
                "rolling3": abs(actual - recent), "anchored": abs(actual - flat - slope * (index - 1)),
                "first_model": abs(actual - smooth(before, slope, lap)),
                "forecast": abs(actual - project(before, slope, lap)),
            }


def score(rows):
    return {"laps": len(rows), **{method: round(mean(r[method] for r in rows), 4)
                                for method in ("flat", "last", "rolling3", "anchored", "first_model", "forecast")}}


def evaluate_pace():
    prior = priors()
    groups = {event: list(errors(event, prior)) for event in TEST}
    rows = [r for group in groups.values() for r in group]
    return {
        "training": TRAIN, "trend": {k: round(v, 5) for k, v in prior.items()},
        "events": {event: score(group) for event, group in groups.items()},
        "all": score(rows), "dry": score([r for r in rows if r["surface"] == "dry"]),
        "wet": score([r for r in rows if r["surface"] == "wet"]),
        "compounds": {t: score([r for r in rows if r["compound"] == t])
                      for t in sorted({r["compound"] for r in rows})},
    }


if __name__ == "__main__":
    report = evaluate_pace()
    (DATA / "pace_validation.json").write_text(json.dumps(report, indent=2) + "\n")
    for name, metrics in report["events"].items():
        print(name, metrics)
    print("All laps", report["all"])
    print("Dry", report["dry"], "Wet", report["wet"])
